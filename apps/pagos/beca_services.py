"""Becas autorizadas: clasificación externa y descuentos internos separados del efectivo."""
import uuid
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
    otras = BecaEstudiante.objects.filter(inscripcion=beca.inscripcion, tipo=beca.tipo,
        estado__in=("SOLICITADA", "APROBADA", "REGISTRADA"),
        mes_inicial__lte=beca.mes_final, mes_final__gte=beca.mes_inicial).exclude(pk=beca.pk)
    if otras.exists():
        raise ValidationError("Ya existe una beca del mismo tipo para estos meses.")
    if beca.tipo == "INTERNA" and BecaEstudiante.objects.filter(inscripcion=beca.inscripcion,
            tipo="EXTERNA", estado__in=("SOLICITADA", "APROBADA", "REGISTRADA"),
            mes_inicial__lte=beca.mes_final, mes_final__gte=beca.mes_inicial
            ).exclude(porcentaje__isnull=True, monto_fijo__isnull=True).exists():
        raise ValidationError("Estos meses tienen un financiamiento externo histórico; requiere revisión antes de conceder otro beneficio.")
    if beca.tipo == "INTERNA" and Mensualidad.objects.filter(inscripcion=beca.inscripcion, mes__gte=beca.mes_inicial,
        mes__lte=beca.mes_final, beca__isnull=False).exclude(beca_id=beca.pk).exists():
        raise ValidationError("Estos meses conservan una beca histórica; requieren revisión financiera.")

def _entero_solicitado(valor, nombre):
    if valor is None:
        return
    try:
        numero = Decimal(str(valor))
    except (ArithmeticError, ValueError) as error:
        raise ValidationError(f"{nombre} debe ser un número entero.") from error
    if not numero.is_finite() or numero != numero.to_integral_value():
        raise ValidationError(f"{nombre} debe ser un número entero.")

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
        if valores["tipo"] == "INTERNA":
            _entero_solicitado(valores["porcentaje"], "El porcentaje")
            _entero_solicitado(valores["monto_fijo"], "El monto fijo mensual")
        elif valores["tipo"] == "EXTERNA":
            if (valores["porcentaje"] is not None or valores["monto_fijo"] is not None
                    or valores["tercero_financiador"]):
                raise ValidationError("La beca externa nueva es solo una clasificación; no admite cobertura ni financiador.")
            valores.update(mes_inicial=1, mes_final=10, tercero_financiador="",
                motivo="Clasificación de beca externa")
        beca = BecaEstudiante(inscripcion=actual, registrado_por=actor, token_operacion=token, **valores)
        if beca.tipo == "EXTERNA":
            beca.estado = "REGISTRADA"
        # Normaliza tipos y precisión con las validaciones del modelo.
        beca.full_clean(validate_unique=False)
        previa = BecaEstudiante.objects.filter(token_operacion=token).first()
        if previa:
            if previa.registrado_por_id != actor.pk:
                raise PermissionDenied
            if previa.inscripcion_id != actual.pk or any(getattr(previa, c) != getattr(beca, c) for c in CAMPOS):
                raise ValidationError("La solicitud ya fue utilizada con datos distintos.")
            return previa
        if beca.tipo == "INTERNA" and not futuro(actual, beca.mes_inicial):
            raise ValidationError("No se aplican becas retroactivamente. Selecciona meses actuales o futuros.")
        _solapamiento(beca)
        beca.save()
        HistorialBeca.objects.create(beca=beca, actor=actor, accion=beca.estado, motivo=beca.motivo, evidencia={"datos": datos_evidencia(beca)})
        return beca

def resolver_beca(*, actor, beca, accion, motivo):
    motivo = _texto(motivo, 2000, "Indica el motivo de la resolución.", obligatorio=True)
    with _transaccion(beca.inscripcion_id):
        actor = _actor_actual(actor, puede_resolver_beca)
        inscripcion = Inscripcion.objects.select_for_update().select_related("ciclo_escolar").get(pk=beca.inscripcion_id)
        _comprobar_correccion_academica(inscripcion)
        actual = BecaEstudiante.objects.select_for_update().get(pk=beca.pk)
        if actual.tipo == "EXTERNA":
            raise ValidationError("El financiamiento externo se registra o modifica sin resolución de Dirección.")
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
    clasificacion = beca.tipo == "EXTERNA" and beca.porcentaje is None and beca.monto_fijo is None
    cobertura = (CERO if clasificacion else
        (beca.monto_fijo if beca.monto_fijo is not None else importe * beca.porcentaje / 100).quantize(CENTAVO, rounding=ROUND_HALF_UP))
    if not clasificacion and not CERO < cobertura <= importe:
        raise ValidationError("La cobertura redondeada debe ser positiva y no superar la mensualidad.")
    return {
        "beca_id": beca.pk, "descuento_beca": cobertura if beca.tipo == "INTERNA" else CERO,
        "cobertura_externa": cobertura if beca.tipo == "EXTERNA" else CERO,
        "beca_snapshot": {"tipo": beca.tipo, "porcentaje": str(beca.porcentaje) if beca.porcentaje is not None else None,
            "monto_fijo": str(beca.monto_fijo) if beca.monto_fijo is not None else None,
            "tercero": beca.tercero_financiador, "mes_inicial": beca.mes_inicial, "mes_final": beca.mes_final,
            "tarifa_oficial": str(importe), "autoridad_id": beca.aprobado_por_id, "aprobada": beca.fecha_aprobacion.isoformat() if beca.fecha_aprobacion else None, "estado": beca.estado, "registrado_por": beca.registrado_por_id},
    }

def beca_para_cuota(inscripcion, mes, importe):
    if not futuro(inscripcion, mes):
        return {}
    becas = list(BecaEstudiante.objects.filter(inscripcion=inscripcion, estado__in=("APROBADA", "REGISTRADA"),
        mes_inicial__lte=mes, mes_final__gte=mes).exclude(tipo="EXTERNA", porcentaje__isnull=True, monto_fijo__isnull=True))
    if len(becas) > 1:
        raise ValidationError("Existen coberturas incompatibles para esta cuota.")
    return valores_beca(becas[0], importe) if becas else {}

def _revision(beca, cuenta):
    if cuenta.inscripcion.estado != "INSCRITO":
        raise ValidationError("La revisión requiere una inscripción formalizada vigente.")
    if beca.tipo != "INTERNA" or beca.estado != "APROBADA" or cuenta.inscripcion_id != beca.inscripcion_id:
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

def datos_evidencia(beca):
    return {c: str(getattr(beca, c)) if getattr(beca, c) is not None else None for c in (*CAMPOS, "estado")}

def revision_externa(beca):
    return signing.dumps({"beca": beca.pk, "datos": datos_evidencia(beca),
        "evento": beca.historial.order_by("-pk").values_list("pk", flat=True).first()}, salt="financiamiento")

def modificar_externa(*, actor, beca, datos, revision, confirmado, finalizar=False):
    if confirmado is not True:
        raise ValidationError("Confirma la modificación informativa.")
    try:
        previa = signing.loads(revision, salt="financiamiento", max_age=1800)
    except signing.BadSignature as error:
        raise ValidationError("La revisión expiró; abre el financiamiento de nuevo.") from error
    with _transaccion(beca.inscripcion_id):
        actor = _actor_actual(actor, puede_solicitar_beca)
        actual = BecaEstudiante.objects.select_for_update().get(pk=beca.pk)
        if actual.tipo != "EXTERNA" or actual.estado not in ("REGISTRADA", "APROBADA", "SOLICITADA"):
            raise ValidationError("Selecciona un financiamiento externo vigente.")
        if actual.porcentaje is None and actual.monto_fijo is None:
            raise ValidationError("La clasificación externa se activa o desactiva desde la ficha.")
        if actual.inscripcion.estado == "ANULADO":
            raise ValidationError("La inscripción está anulada.")
        _comprobar_correccion_academica(actual.inscripcion)
        if previa != signing.loads(revision_externa(actual), salt="financiamiento"):
            raise ValidationError("El financiamiento cambió; revisa la información actual.")
        antes = datos_evidencia(actual)
        valores = {c: datos.get(c) for c in CAMPOS if c != "tipo"}
        for c in ("motivo", "tercero_financiador"):
            valores[c] = (valores[c] or "").strip()
        # Validar una propuesta sin sobrescribir identidad, ciclo, autoridad ni evidencia.
        propuesta = BecaEstudiante(inscripcion=actual.inscripcion, registrado_por=actual.registrado_por,
            tipo="EXTERNA", estado="REGISTRADA", **valores)
        propuesta.full_clean(validate_unique=False)
        propuesta.pk = actual.pk
        if not finalizar:
            _solapamiento(propuesta)
        valores.update(estado="FINALIZADA" if finalizar else "REGISTRADA")
        if finalizar:
            valores["fecha_finalizacion"] = timezone.now()
        models.QuerySet(model=BecaEstudiante).filter(pk=actual.pk).update(**valores)
        actual.refresh_from_db()
        HistorialBeca.objects.create(beca=actual, actor=actor, accion="FIN_EXTERNA" if finalizar else "EDICION_EXTERNA",
            motivo=actual.motivo, evidencia={"antes": antes, "despues": datos_evidencia(actual)})
        return actual

def financiamiento_cuota(cuenta):
    if cuenta.descuento_beca:
        return None
    return BecaEstudiante.objects.filter(inscripcion_id=cuenta.inscripcion_id, tipo="EXTERNA",
        estado__in=("REGISTRADA", "APROBADA"), mes_inicial__lte=cuenta.mes, mes_final__gte=cuenta.mes
        ).exclude(porcentaje__isnull=True, monto_fijo__isnull=True).first()

def fuente_cobro(cuenta, origen, monto, identificacion=""):
    if origen not in ("FAMILIA", "TERCERO", "MIXTO"):
        raise ValidationError("Selecciona el origen real del efectivo.")
    if origen == "FAMILIA":
        if identificacion:
            raise ValidationError("El origen familiar no requiere tercero financiador.")
        return ""
    beca = financiamiento_cuota(cuenta)
    if beca and beca.tercero_financiador:
        if identificacion and identificacion != beca.tercero_financiador:
            raise ValidationError("El tercero no coincide con el financiamiento registrado. Revisa sus datos informativos.")
        return beca.tercero_financiador
    return _texto(identificacion,180,"Identifica al tercero que entrega el efectivo.",obligatorio=True)

def externa_activa(inscripcion):
    return BecaEstudiante.objects.filter(inscripcion=inscripcion, tipo="EXTERNA",
        estado__in=("REGISTRADA", "APROBADA", "SOLICITADA"),
        porcentaje__isnull=True, monto_fijo__isnull=True).order_by("pk").first()

def revision_clasificacion_externa(*, actor, inscripcion):
    actual = externa_activa(inscripcion)
    return signing.dumps({"actor": actor.pk, "inscripcion": inscripcion.pk,
        "beca": actual.pk if actual else None,
        "evento": actual.historial.order_by("-pk").values_list("pk", flat=True).first() if actual else None},
        salt="beca-externa-clasificacion")

def clasificar_externa(*, actor, inscripcion, activa, revision):
    if type(activa) is not bool:
        raise ValidationError("Selecciona la acción sobre la beca externa.")
    try:
        firmada = signing.loads(revision, salt="beca-externa-clasificacion", max_age=1800)
    except signing.BadSignature as error:
        raise ValidationError("La ficha cambió; vuelve a consultarla.") from error
    with _transaccion(inscripcion.pk):
        actor = _actor_actual(actor, puede_solicitar_beca)
        actual_inscripcion = Inscripcion.objects.select_for_update().get(pk=inscripcion.pk)
        if actual_inscripcion.estado == "ANULADO":
            raise ValidationError("La inscripción está anulada.")
        _comprobar_correccion_academica(actual_inscripcion)
        actual = externa_activa(actual_inscripcion)
        if bool(actual) == activa:
            return actual
        if activa and BecaEstudiante.objects.filter(inscripcion=actual_inscripcion, tipo="EXTERNA",
                estado__in=("REGISTRADA", "APROBADA", "SOLICITADA")
                ).exclude(porcentaje__isnull=True, monto_fijo__isnull=True).exists():
            raise ValidationError("Existe un financiamiento externo histórico activo; revísalo en el historial.")
        esperada = signing.loads(revision_clasificacion_externa(actor=actor, inscripcion=actual_inscripcion),
            salt="beca-externa-clasificacion")
        if firmada != esperada:
            raise ValidationError("La beca externa cambió; vuelve a consultar la ficha.")
        if activa:
            nueva = BecaEstudiante(inscripcion=actual_inscripcion, tipo="EXTERNA", porcentaje=None,
                monto_fijo=None, mes_inicial=1, mes_final=10, tercero_financiador="",
                motivo="Clasificación de beca externa", estado="REGISTRADA", registrado_por=actor,
                token_operacion=uuid.uuid4())
            _solapamiento(nueva)
            nueva.save()
            HistorialBeca.objects.create(beca=nueva, actor=actor, accion="REGISTRADA",
                motivo="Clasificación de beca externa", evidencia={"tipo": "EXTERNA", "activa": True})
            return nueva
        models.QuerySet(model=BecaEstudiante).filter(pk=actual.pk, estado=actual.estado).update(
            estado="FINALIZADA", fecha_finalizacion=timezone.now())
        HistorialBeca.objects.create(beca=actual, actor=actor, accion="FIN_EXTERNA",
            motivo="Beca externa desactivada", evidencia={"tipo": "EXTERNA", "activa": False,
                "estado_anterior": actual.estado})
        actual.refresh_from_db()
        return actual

def aportes_pago(origen, total, familia=None, tercero=None):
    from .services import importe_validado
    if origen == "MIXTO":
        familia, tercero = importe_validado(familia), importe_validado(tercero)
    elif origen == "FAMILIA":
        if familia is not None or tercero is not None:
            raise ValidationError("Introduce aportaciones separadas solamente para un origen mixto.")
        familia, tercero = total, CERO
    elif origen == "TERCERO":
        if familia is not None or tercero is not None:
            raise ValidationError("Introduce aportaciones separadas solamente para un origen mixto.")
        familia, tercero = CERO, total
    else:
        raise ValidationError("Selecciona el origen del efectivo.")
    if familia + tercero != total:
        raise ValidationError("Los aportes de familia y tercero deben sumar exactamente el total recibido.")
    return familia, tercero

def desglose_pago(pago):
    if pago.aporte_familia is not None:
        return pago.aporte_familia, pago.aporte_tercero, CERO
    return (pago.monto if pago.origen_pago == "FAMILIA" else CERO,
        pago.monto if pago.origen_pago == "TERCERO" else CERO,
        pago.monto if pago.origen_pago == "NO_CLASIFICADO" else CERO)
