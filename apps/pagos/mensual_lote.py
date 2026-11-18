"""Cobro conjunto: reutiliza cada pago mensual y su movimiento, sin duplicar caja."""

import uuid
from decimal import Decimal

from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError

from apps.inscripciones.models import Inscripcion

from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import (
    _actor_actual, _inscripcion_formalizada, _transaccion,
    confirmar_pago_mensualidad, resumen_mensualidad,
)
from .policy import puede_registrar_mensualidad
from .recepcion_presentacion import conceptos_mensuales


SAL = "csa-cobro-mensualidades"


def filas_cobrables(inscripcion, ids=None):
    """Importes de lectura; el servicio vuelve a calcularlos bajo bloqueo."""
    if inscripcion.estado != Inscripcion.Estado.INSCRITO:
        raise ValidationError("Solo se cobran mensualidades de inscripciones vigentes.")
    _inscripcion_formalizada(inscripcion.pk, bloquear=False)
    cuentas = list(Mensualidad.objects.filter(inscripcion=inscripcion).order_by("mes", "pk"))
    seleccion = None if ids is None else set(ids)
    if seleccion is not None and (not seleccion or len(seleccion) != len(ids)
                                  or not seleccion.issubset({cuenta.pk for cuenta in cuentas})):
        raise ValidationError("Selecciona mensualidades válidas de este expediente.")
    filas = []
    for cuenta in cuentas:
        resumen = resumen_mensualidad(cuenta)
        if not resumen["habilitada"] or resumen["suspendida"] or resumen["saldo"] + resumen["mora_pendiente"] + resumen["mora_estimada"] <= 0:
            continue
        if seleccion is None or cuenta.pk in seleccion:
            filas.append({"cuenta": cuenta, "resumen": resumen,
                          "mora": resumen["mora_pendiente"] + resumen["mora_estimada"],
                          "total": resumen["saldo"] + resumen["mora_pendiente"] + resumen["mora_estimada"]})
    if seleccion is not None and {fila["cuenta"].pk for fila in filas} != seleccion:
        raise ValidationError("Una mensualidad seleccionada ya no está disponible para cobrar.")
    return filas


def preparar_lote(*, actor, inscripcion, ids):
    if not puede_registrar_mensualidad(actor):
        raise PermissionDenied
    filas = filas_cobrables(inscripcion, ids)
    token = uuid.uuid4()
    revision = signing.dumps({
        "actor": actor.pk, "inscripcion": inscripcion.pk, "token": str(token),
        "filas": [[fila["cuenta"].pk, str(fila["resumen"]["saldo"]), str(fila["mora"])] for fila in filas],
    }, salt=SAL)
    return revision, filas


def leer_revision(revision, *, actor, inscripcion):
    try:
        datos = signing.loads(revision, salt=SAL, max_age=7200)
        token = uuid.UUID(datos["token"])
        filas = datos["filas"]
        ids = [fila[0] for fila in filas]
        if (datos["actor"] != actor.pk or datos["inscripcion"] != inscripcion.pk
                or not 1 <= len(ids) <= 10 or len(ids) != len(set(ids))
                or any(type(i) is not int or i <= 0 or len(fila) != 3 for i, fila in zip(ids, filas))):
            raise ValueError
    except (signing.BadSignature, KeyError, TypeError, ValueError, IndexError) as error:
        raise ValidationError("La revisión expiró o no es válida. Selecciona las mensualidades nuevamente.") from error
    return token, filas


def pagos_del_lote(inscripcion, token):
    """El UUID del lote deriva tokens únicos por cuota; no exige otra tabla."""
    ids = list(Mensualidad.objects.filter(inscripcion=inscripcion).values_list("pk", flat=True))
    tokens = [uuid.uuid5(token, str(pk)) for pk in ids]
    return list(PagoMensualidad.objects.filter(
        inscripcion=inscripcion, token_operacion__in=tokens,
    ).select_related("mensualidad", "recibido_por", "reversion").order_by("mensualidad__mes", "pk"))


def presentacion_comprobante(pagos):
    """Agrupa solo cuotas de importes compatibles, sin cambiar pagos históricos."""
    grupos = conceptos_mensuales({"mensualidades": [{
        "mes": pago.mensualidad.mes,
        "nombre": pago.mensualidad.get_mes_display(),
        "tarifa": pago.mensualidad.importe_historico,
        "descuento": pago.mensualidad.descuento_beca,
        "principal": pago.monto_principal,
        "mora": pago.monto_mora,
        "recibido": pago.monto,
    } for pago in pagos]})
    hay_aportes = any(pago.aporte_familia is not None for pago in pagos)
    return {
        "conceptos": grupos,
        "aportes": hay_aportes,
        "aporte_familia_total": sum((pago.aporte_familia or Decimal("0.00") for pago in pagos), Decimal("0.00")),
        "aporte_tercero_total": sum((pago.aporte_tercero or Decimal("0.00") for pago in pagos), Decimal("0.00")),
        "hay_reversion": any(getattr(pago, "reversion", None) is not None for pago in pagos),
    }


def confirmar_lote(*, actor, inscripcion, revision, confirmado, confirmar_mora=False,
                   origen_pago="FAMILIA", tercero_financiador="", observaciones=""):
    if confirmado is not True:
        raise ValidationError("Confirma que recibiste el efectivo antes de registrar el cobro.")
    token, esperadas = leer_revision(revision, actor=actor, inscripcion=inscripcion)
    ids = [fila[0] for fila in esperadas]
    with _transaccion(inscripcion.pk):
        actor = _actor_actual(actor, puede_registrar_mensualidad)
        actual = _inscripcion_formalizada(inscripcion.pk)
        if actual.estado != Inscripcion.Estado.INSCRITO:
            raise ValidationError("La inscripción ya no está vigente.")
        anteriores = pagos_del_lote(actual, token)
        if anteriores:
            if ({p.mensualidad_id for p in anteriores} != set(ids)
                    or any(p.recibido_por_id != actor.pk for p in anteriores)):
                raise ValidationError("El identificador del cobro ya se utilizó para otra operación.")
            return token, anteriores, False
        filas = filas_cobrables(actual, ids)
        actualizadas = [[fila["cuenta"].pk, str(fila["resumen"]["saldo"]), str(fila["mora"])] for fila in filas]
        if actualizadas != esperadas:
            raise ValidationError("Los importes cambiaron. Revisa nuevamente el total antes de cobrar.")
        pagos = []
        for fila in filas:
            pago, creado = confirmar_pago_mensualidad(
                actor=actor, mensualidad=fila["cuenta"], monto=fila["resumen"]["saldo"],
                monto_mora=fila["mora"], token_operacion=uuid.uuid5(token, str(fila["cuenta"].pk)),
                confirmado=True, confirmar_mora=confirmar_mora,
                origen_pago=origen_pago, tercero_financiador=tercero_financiador,
                observaciones=observaciones,
            )
            if not creado:
                raise ValidationError("El identificador del cobro ya fue utilizado.")
            pagos.append(pago)
    return token, pagos, True
