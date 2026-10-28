"""Becas autorizadas: ajustes separados de efectivo y tarifas oficiales."""
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from django.core.exceptions import PermissionDenied, ValidationError
from django.core import signing
from django.db import models
from django.utils import timezone
from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.models import Inscripcion
from .beca_models import BecaEstudiante, HistorialBeca
from .mensual_models import Mensualidad, PagoMensualidad, SolicitudParcialMensualidad
from .mensual_policy import puede_autorizar_parcialidad
from .mensual_services import _transaccion, _actor_actual, _texto
from .services import _token_validado, _comprobar_correccion_academica

CERO = Decimal("0.00")
CENTAVO = Decimal("0.01")
CAMPOS = ("tipo", "porcentaje", "monto_fijo", "mes_inicial", "mes_final", "tercero_financiador", "motivo")

def puede_consultar_becas(actor):
    return bool(is_active_authenticated(actor) and not actor.is_staff and not actor.is_superuser
        and actor.groups.filter(name__in=(DIRECTION, SECRETARIAT)).exists()
        and has_institutional_permission(actor, "usuarios.consultar_inscripciones")
        and has_institutional_permission(actor, "usuarios.consultar_pagos"))

def puede_solicitar_beca(actor):
    return puede_consultar_becas(actor) and has_institutional_permission(actor, "usuarios.registrar_preinscripciones")

def puede_resolver_beca(actor):
    return puede_consultar_becas(actor) and puede_autorizar_parcialidad(actor)

def hoy():
    return timezone.localtime(timezone.now(), ZoneInfo("America/Guatemala")).date()

def futuro(inscripcion, mes):
    return (inscripcion.ciclo_escolar.anio, mes) >= (hoy().year, hoy().month)

def _solapamiento(beca):
    if BecaEstudiante.objects.filter(inscripcion=beca.inscripcion, estado__in=("SOLICITADA", "APROBADA"),
        mes_inicial__lte=beca.mes_final, mes_final__gte=beca.mes_inicial).exclude(pk=beca.pk).exists():
        raise ValidationError("Ya existe una beca solicitada o aprobada para estos meses. No se combinan coberturas.")
    if Mensualidad.objects.filter(inscripcion=beca.inscripcion, mes__gte=beca.mes_inicial,
        mes__lte=beca.mes_final, beca__isnull=False).exclude(beca_id=beca.pk).exists():
        raise ValidationError("Estos meses conservan una beca histórica; requieren revisión financiera.")

def solicitar_beca(*, actor, inscripcion, datos, token_operacion):
    token = _token_validado(token_operacion)
    with _transaccion(inscripcion.pk):
        actor = _actor_actual(actor, puede_solicitar_beca)
        actual = Inscripcion.objects.select_for_update().select_related("ciclo_escolar").get(pk=inscripcion.pk)
        if actual.estado == "ANULADO":
            raise ValidationError("La inscripción está anulada.")
        _comprobar_correccion_academica(actual)
        valores = {campo: datos.get(campo) for campo in CAMPOS}
        for campo in ("tercero_financiador", "motivo"):
            valores[campo] = (valores[campo] or "").strip()
        beca = BecaEstudiante(inscripcion=actual, registrado_por=actor, token_operacion=token, **valores)
        # Normaliza tipos y precisión con las validaciones del modelo.
        beca.full_clean(validate_unique=False)
        previa = BecaEstudiante.objects.filter(token_operacion=token).first()
        if previa:
            if previa.registrado_por_id != actor.pk:
                raise PermissionDenied
            if previa.inscripcion_id != actual.pk or any(getattr(previa, c) != getattr(beca, c) for c in CAMPOS):
                raise ValidationError("La solicitud ya fue utilizada con datos distintos.")
            return previa
        if not futuro(actual, beca.mes_inicial):
            raise ValidationError("No se aplican becas retroactivamente. Selecciona meses actuales o futuros.")
        _solapamiento(beca)
        beca.save()
        HistorialBeca.objects.create(beca=beca, actor=actor, accion="SOLICITADA", motivo=beca.motivo)
        return beca

def resolver_beca(*, actor, beca, accion, motivo):
    motivo = _texto(motivo, 2000, "Indica el motivo de la resolución.", obligatorio=True)
    with _transaccion(beca.inscripcion_id):
        actor = _actor_actual(actor, puede_resolver_beca)
        inscripcion = Inscripcion.objects.select_for_update().select_related("ciclo_escolar").get(pk=beca.inscripcion_id)
        _comprobar_correccion_academica(inscripcion)
        actual = BecaEstudiante.objects.select_for_update().get(pk=beca.pk)
        if inscripcion.estado == "ANULADO" and accion == "APROBADA":
            raise ValidationError("No se aprueban becas de una inscripción anulada.")
        if actor.pk == actual.registrado_por_id:
            raise PermissionDenied("La resolución requiere una autoridad distinta del solicitante.")
        permitidas = {"APROBADA": "SOLICITADA", "RECHAZADA": "SOLICITADA", "FINALIZADA": "APROBADA"}
        if accion not in permitidas or actual.estado != permitidas[accion]:
            raise ValidationError("La beca ya cambió de estado; actualiza la ficha.")
        cambios = {"estado": accion}
        if accion == "APROBADA":
            actual.full_clean()
            if not futuro(inscripcion, actual.mes_inicial):
                raise ValidationError("La vigencia solicitada ya incluye meses anteriores; registra una solicitud actualizada.")
            _solapamiento(actual)
            cambios.update(aprobado_por=actor, fecha_aprobacion=timezone.now())
        if accion == "FINALIZADA":
            cambios["fecha_finalizacion"] = timezone.now()
        models.QuerySet(model=BecaEstudiante).filter(pk=actual.pk).update(**cambios)
        HistorialBeca.objects.create(beca=actual, actor=actor, accion=accion, motivo=motivo,
            evidencia={"estado_anterior": actual.estado, "cuotas_existentes": list(inscripcion.mensualidades.values_list("mes", flat=True))})
        actual.refresh_from_db()
        return actual

def valores_beca(beca, importe):
    cobertura = (beca.monto_fijo if beca.monto_fijo is not None else importe * beca.porcentaje / 100).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    if not CERO < cobertura <= importe:
        raise ValidationError("La cobertura redondeada debe ser positiva y no superar la mensualidad.")
    return {
        "beca_id": beca.pk, "descuento_beca": cobertura if beca.tipo == "INTERNA" else CERO,
        "cobertura_externa": cobertura if beca.tipo == "EXTERNA" else CERO,
        "beca_snapshot": {"tipo": beca.tipo, "porcentaje": str(beca.porcentaje) if beca.porcentaje is not None else None,
            "monto_fijo": str(beca.monto_fijo) if beca.monto_fijo is not None else None,
            "tercero": beca.tercero_financiador, "mes_inicial": beca.mes_inicial, "mes_final": beca.mes_final,
            "tarifa_oficial": str(importe), "autoridad_id": beca.aprobado_por_id, "aprobada": beca.fecha_aprobacion.isoformat()},
    }

def beca_para_cuota(inscripcion, mes, importe):
    if not futuro(inscripcion, mes):
        return {}
    becas = list(BecaEstudiante.objects.filter(inscripcion=inscripcion, estado="APROBADA", mes_inicial__lte=mes, mes_final__gte=mes))
    if len(becas) > 1:
        raise ValidationError("Existen coberturas incompatibles para esta cuota.")
    return valores_beca(becas[0], importe) if becas else {}

def _revision(beca, cuenta):
    if cuenta.inscripcion.estado != "INSCRITO":
        raise ValidationError("La revisión requiere una inscripción formalizada vigente.")
    if beca.estado != "APROBADA" or cuenta.inscripcion_id != beca.inscripcion_id:
        raise ValidationError("Selecciona una beca aprobada de la misma inscripción.")
    if hasattr(cuenta,"cargo_mora") or cuenta.beca_id or not cuenta.habilitada or not futuro(cuenta.inscripcion, cuenta.mes):
        raise ValidationError("Solo pueden revisarse cuotas habilitadas actuales/futuras sin beca aplicada.")
    if not beca.mes_inicial <= cuenta.mes <= beca.mes_final:
        raise ValidationError("El mes está fuera de la vigencia aprobada.")
    if cuenta.pagos.exists() or cuenta.solicitudes_parciales.filter(estado__in=("PENDIENTE", "APROBADA")).exists():
        raise ValidationError("La cuota tiene pagos históricos o parcialidades activas; no se puede alterar.")
    return valores_beca(beca, cuenta.importe_historico)

def preview_aplicacion(*, actor, beca, cuenta):
    if not puede_resolver_beca(actor) or actor.pk == beca.registrado_por_id:
        raise PermissionDenied
    valores = _revision(beca, cuenta)
    token = signing.dumps({"actor": actor.pk, "beca": beca.pk, "cuota": cuenta.pk, "importe": str(cuenta.importe_historico)}, salt="beca-cuota")
    return valores, token

def aplicar_beca_existente(*, actor, beca, cuenta, token, motivo, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma la revisión financiera.")
    motivo = _texto(motivo, 2000, "Indica el motivo de la revisión financiera.", obligatorio=True)
    try:
        intencion = signing.loads(token, salt="beca-cuota", max_age=1800)
    except signing.BadSignature as error:
        raise ValidationError("La revisión expiró; vuelve a consultar las diferencias.") from error
    with _transaccion(cuenta.inscripcion_id):
        actor = _actor_actual(actor, puede_resolver_beca)
        from .mensual_services import _inscripcion_formalizada
        inscripcion = _inscripcion_formalizada(cuenta.inscripcion_id)
        _comprobar_correccion_academica(inscripcion)
        actual = Mensualidad.objects.select_for_update().get(pk=cuenta.pk)
        beca = BecaEstudiante.objects.select_for_update().get(pk=beca.pk)
        if actor.pk == beca.registrado_por_id:
            raise PermissionDenied
        if intencion != {"actor": actor.pk, "beca": beca.pk, "cuota": actual.pk, "importe": str(actual.importe_historico)}:
            raise ValidationError("La revisión no corresponde a esta cuota.")
        valores = _revision(beca, actual)
        HistorialBeca.objects.create(beca=beca, actor=actor, accion="APLICACION_EXPLICITA", motivo=motivo,
            mensualidad=actual, evidencia={"tarifa_oficial": str(actual.importe_historico),
                "neto_anterior": str(actual.importe_neto), "neto_nuevo": str(actual.importe_historico-valores["descuento_beca"]),
                "cobertura_externa": str(valores["cobertura_externa"]), "beca": valores["beca_snapshot"]})
        models.QuerySet(model=Mensualidad).filter(pk=actual.pk, beca__isnull=True).update(**valores)
        actual.refresh_from_db()
        return actual

def fuente_cobro(cuenta, origen, monto):
    if origen not in ("FAMILIA", "TERCERO"):
        raise ValidationError("Selecciona el origen real del efectivo.")
    if origen == "FAMILIA":
        return ""
    if not cuenta.beca_id or cuenta.beca_snapshot.get("tipo") != "EXTERNA":
        raise ValidationError("La cuota no tiene cobertura externa autorizada.")
    recibido = sum((p.monto_principal for p in cuenta.pagos.filter(reversion__isnull=True, origen_pago="TERCERO")), CERO)
    if monto > cuenta.cobertura_externa - recibido:
        raise ValidationError("El abono supera la cobertura pendiente del tercero.")
    return cuenta.beca_snapshot["tercero"]
