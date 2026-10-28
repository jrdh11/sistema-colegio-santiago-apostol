"""Separación de solicitud, aprobación y reversión contable transaccional."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.utils import timezone

from apps.inscripciones.models import Inscripcion

from .anulacion_models import ReversionPago, SolicitudAnulacionPago
from .anulacion_policy import puede_autorizar_anulacion, puede_ejecutar_anulacion, puede_solicitar_anulacion
from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import _cerrar_inutilizables, _id_registro, _texto, _transaccion, resumen_mensualidad
from .models import PagoInscripcion
from .services import CERO, _token_validado, resumen_inscripcion


def _identificar_pago(pago):
    if isinstance(pago, PagoInscripcion):
        modelo = PagoInscripcion
    elif isinstance(pago, PagoMensualidad):
        modelo = PagoMensualidad
    else:
        raise ValidationError("Selecciona un pago confirmado de inscripción o mensualidad.")
    pago_id = _id_registro(pago, "El pago seleccionado no es válido.")
    inscripcion_id = modelo.objects.filter(pk=pago_id).values_list("inscripcion_id", flat=True).first()
    if inscripcion_id is None:
        raise ValidationError("El pago original no existe.")
    return modelo, pago_id, inscripcion_id


def _datos_solicitud(solicitud):
    solicitud_id = _id_registro(solicitud, "Selecciona una solicitud válida.")
    datos = SolicitudAnulacionPago.objects.filter(pk=solicitud_id).values("inscripcion_id", "pago_inscripcion_id", "pago_mensualidad_id").first()
    if datos is None:
        raise ValidationError("La solicitud seleccionada no existe.")
    modelo = PagoInscripcion if datos["pago_inscripcion_id"] else PagoMensualidad
    pago_id = datos["pago_inscripcion_id"] or datos["pago_mensualidad_id"]
    return solicitud_id, modelo, pago_id, datos["inscripcion_id"]


def _actor_bloqueado(actor):
    actual = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
    if actual is None:
        raise PermissionDenied
    return actual


def _inscripcion_bloqueada(inscripcion_id):
    actual = Inscripcion.objects.select_for_update().select_related("tarifa", "ciclo_escolar").filter(pk=inscripcion_id).first()
    if actual is None:
        raise ValidationError("La inscripción relacionada no existe.")
    return actual


def _pago_bloqueado(modelo, pago_id, inscripcion):
    # Toda escritura sobre el mismo expediente se serializa por la inscripción.
    if modelo is PagoMensualidad:
        cuenta_id = modelo.objects.filter(pk=pago_id, inscripcion=inscripcion).values_list("mensualidad_id", flat=True).first()
        if cuenta_id is None:
            raise ValidationError("El pago original ya no corresponde a esta inscripción.")
        Mensualidad.objects.select_for_update().get(pk=cuenta_id)
    pago = modelo.objects.select_for_update().filter(pk=pago_id, inscripcion=inscripcion).first()
    if pago is None:
        raise ValidationError("El pago original ya no corresponde a esta inscripción.")
    return pago


def _reversion_original(pago):
    campo = "pago_inscripcion_id" if isinstance(pago, PagoInscripcion) else "pago_mensualidad_id"
    return ReversionPago.objects.filter(**{campo: pago.pk})


def _resumen_original(pago):
    if isinstance(pago, PagoInscripcion):
        return resumen_inscripcion(pago.inscripcion_id)
    resumen = resumen_mensualidad(pago.mensualidad_id)
    # La reversión compensa todo el efectivo; el desglose original conserva principal/mora.
    return {**resumen,"importe":resumen["importe"]+resumen["mora_registrada"],
        "total_pagado":resumen["total_pagado"]+resumen["mora_pagada"],"saldo":resumen["total_pendiente"]}


def _condicion_invalida(pago, inscripcion):
    if pago.estado != "CONFIRMADO" or pago.moneda != "GTQ" or pago.monto <= CERO:
        return "El movimiento original no es un pago confirmado válido."
    if _reversion_original(pago).exists():
        return "El pago ya tiene una reversión confirmada."
    if inscripcion.estado != Inscripcion.Estado.INSCRITO:
        return "La inscripción requiere revisión antes de anular este pago."
    resumen = _resumen_original(pago)
    if resumen["total_pagado"] < pago.monto:
        return "El movimiento no coincide con el saldo financiero actual."
    if isinstance(pago, PagoInscripcion) and resumen["total_pagado"] == pago.monto:
        if PagoMensualidad.objects.filter(inscripcion=inscripcion, estado="CONFIRMADO", reversion__isnull=True).exists():
            return "No puede revertirse el último pago de inscripción mientras existan pagos válidos de mensualidades."
    return ""


def _notificar(solicitud, *, resolucion=False):
    from .anulacion_notifications import crear_notificaciones_resolucion, crear_notificaciones_solicitud
    callback = crear_notificaciones_resolucion if resolucion else crear_notificaciones_solicitud
    transaction.on_commit(lambda: callback(solicitud))


def _invalidar(solicitud, motivo, *, autoridad=None):
    fecha = timezone.now()
    cambios = {"estado": solicitud.Estado.INVALIDADA, "resultado_cierre": motivo, "fecha_cierre": fecha}
    if autoridad is not None:
        cambios.update(resuelto_por_id=autoridad.pk, fecha_resolucion=fecha)
    cantidad = models.QuerySet(model=SolicitudAnulacionPago).filter(pk=solicitud.pk, estado=solicitud.estado).update(**cambios)
    if cantidad != 1:
        raise ValidationError("La solicitud cambió durante la operación.")
    solicitud.refresh_from_db()
    _notificar(solicitud, resolucion=True)


def crear_solicitud_anulacion(*, actor, pago, motivo, token_operacion):
    modelo, pago_id, inscripcion_id = _identificar_pago(pago)
    token = _token_validado(token_operacion)
    motivo = _texto(motivo, 2000, "Justifica la anulación en un máximo de 2000 caracteres.", obligatorio=True)
    with _transaccion(inscripcion_id):
        actor = _actor_bloqueado(actor)
        inscripcion = _inscripcion_bloqueada(inscripcion_id)
        pago = _pago_bloqueado(modelo, pago_id, inscripcion)
        if not puede_solicitar_anulacion(actor, pago):
            raise PermissionDenied
        anterior = SolicitudAnulacionPago.objects.filter(token_operacion=token).first()
        datos_pago = {"pago_inscripcion_id": pago_id} if modelo is PagoInscripcion else {"pago_mensualidad_id": pago_id}
        if anterior is not None:
            if anterior.solicitante_id != actor.pk:
                raise PermissionDenied
            if anterior.pago_original.pk != pago_id or anterior.tipo_pago != ("INSCRIPCION" if modelo is PagoInscripcion else "MENSUALIDAD") or anterior.motivo != motivo:
                raise ValidationError("La operación de solicitud ya se utilizó con datos distintos.")
            return anterior, False
        condicion = _condicion_invalida(pago, inscripcion)
        if condicion:
            raise ValidationError(condicion)
        if SolicitudAnulacionPago.objects.filter(**datos_pago, estado__in=("PENDIENTE", "APROBADA")).exists():
            raise ValidationError("Este pago ya tiene una solicitud pendiente o aprobada.")
        solicitud = SolicitudAnulacionPago.objects.create(
            inscripcion=inscripcion, **datos_pago, monto=pago.monto, moneda=pago.moneda,
            solicitante=actor, token_operacion=token, motivo=motivo,
        )
        _notificar(solicitud)
        return solicitud, True


def _solicitud_pendiente(solicitud_id, actor):
    solicitud = SolicitudAnulacionPago.objects.select_for_update().get(pk=solicitud_id)
    if solicitud.solicitante_id == actor.pk:
        raise PermissionDenied("No puedes resolver tu propia solicitud.")
    if solicitud.estado != solicitud.Estado.PENDIENTE:
        raise ValidationError("La solicitud ya fue resuelta y no puede resolverse de nuevo.")
    return solicitud


def aprobar_anulacion(*, actor, solicitud, observaciones=""):
    observaciones = _texto(observaciones, 2000, "Las observaciones admiten hasta 2000 caracteres.")
    solicitud_id, modelo, pago_id, inscripcion_id = _datos_solicitud(solicitud)
    with _transaccion(inscripcion_id):
        actor = _actor_bloqueado(actor)
        if not puede_autorizar_anulacion(actor):
            raise PermissionDenied
        inscripcion = _inscripcion_bloqueada(inscripcion_id)
        pago = _pago_bloqueado(modelo, pago_id, inscripcion)
        actual = _solicitud_pendiente(solicitud_id, actor)
        condicion = _condicion_invalida(pago, inscripcion)
        if condicion:
            _invalidar(actual, condicion, autoridad=actor)
            return actual
        cantidad = models.QuerySet(model=SolicitudAnulacionPago).filter(pk=actual.pk, estado="PENDIENTE").update(
            estado=actual.Estado.APROBADA, resuelto_por_id=actor.pk,
            fecha_resolucion=timezone.now(), observaciones_resolucion=observaciones,
        )
        if cantidad != 1:
            raise ValidationError("La solicitud cambió durante la resolución.")
        actual.refresh_from_db()
        _notificar(actual, resolucion=True)
        return actual


def rechazar_anulacion(*, actor, solicitud, observaciones):
    observaciones = _texto(observaciones, 2000, "Indica el motivo del rechazo, con un máximo de 2000 caracteres.", obligatorio=True)
    solicitud_id, modelo, pago_id, inscripcion_id = _datos_solicitud(solicitud)
    with _transaccion(inscripcion_id):
        actor = _actor_bloqueado(actor)
        if not puede_autorizar_anulacion(actor):
            raise PermissionDenied
        inscripcion = _inscripcion_bloqueada(inscripcion_id)
        _pago_bloqueado(modelo, pago_id, inscripcion)
        actual = _solicitud_pendiente(solicitud_id, actor)
        fecha = timezone.now()
        cantidad = models.QuerySet(model=SolicitudAnulacionPago).filter(pk=actual.pk, estado="PENDIENTE").update(
            estado=actual.Estado.RECHAZADA, resuelto_por_id=actor.pk,
            fecha_resolucion=fecha, fecha_cierre=fecha, observaciones_resolucion=observaciones,
        )
        if cantidad != 1:
            raise ValidationError("La solicitud cambió durante la resolución.")
        actual.refresh_from_db()
        _notificar(actual, resolucion=True)
        return actual


def ejecutar_anulacion(*, actor, solicitud, token_operacion, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma la ejecución de la anulación autorizada.")
    token = _token_validado(token_operacion)
    solicitud_id, modelo, pago_id, inscripcion_id = _datos_solicitud(solicitud)
    error_condicion = None
    with _transaccion(inscripcion_id):
        actor = _actor_bloqueado(actor)
        inscripcion = _inscripcion_bloqueada(inscripcion_id)
        pago = _pago_bloqueado(modelo, pago_id, inscripcion)
        actual = SolicitudAnulacionPago.objects.select_for_update().get(pk=solicitud_id)
        if not puede_ejecutar_anulacion(actor, actual):
            raise PermissionDenied
        anterior = ReversionPago.objects.filter(token_operacion=token).first()
        if anterior is not None:
            if anterior.ejecutado_por_id != actor.pk:
                raise PermissionDenied
            if anterior.solicitud_id != actual.pk:
                raise ValidationError("La operación ya se utilizó para otra anulación.")
            return anterior, False
        if actual.estado != actual.Estado.APROBADA:
            raise ValidationError("La anulación ya fue ejecutada o no tiene autorización vigente.")
        autoridad = get_user_model().objects.filter(pk=actual.resuelto_por_id).first()
        if autoridad is None or autoridad.pk == actor.pk or not puede_autorizar_anulacion(autoridad):
            raise PermissionDenied("La autoridad de Dirección ya no tiene autorización vigente.")
        condicion = _condicion_invalida(pago, inscripcion)
        if condicion:
            _invalidar(actual, condicion)
            error_condicion = ValidationError(condicion)
        else:
            resumen = _resumen_original(pago)
            total_posterior = resumen["total_pagado"] - pago.monto
            desformalizar = modelo is PagoInscripcion and total_posterior == CERO
            fecha = timezone.now()
            originales = {"pago_inscripcion": pago} if modelo is PagoInscripcion else {"pago_mensualidad": pago}
            reversion = ReversionPago.objects.create(
                solicitud=actual, inscripcion=inscripcion, **originales,
                monto=pago.monto, moneda=pago.moneda, fecha_confirmacion=fecha,
                ejecutado_por=actor, autorizado_por=autoridad, token_operacion=token,
                importe_obligacion=resumen["costo"] if modelo is PagoInscripcion else resumen["importe"],
                total_pagado_anterior=resumen["total_pagado"], total_pagado_posterior=total_posterior,
                saldo_anterior=resumen["saldo"], saldo_posterior=resumen["saldo"] + pago.monto,
                estado_inscripcion_anterior=inscripcion.estado,
                estado_inscripcion_posterior=Inscripcion.Estado.PREINSCRITO if desformalizar else inscripcion.estado,
                fecha_formalizacion_anterior=inscripcion.fecha_formalizacion,
                formalizado_por_anterior_id=inscripcion.formalizado_por_id,
            )
            if desformalizar:
                inscripcion._revertir_formalizacion_por_anulacion(reversion=reversion, autoridad=autoridad)
            if modelo is PagoMensualidad:
                cuenta = Mensualidad.objects.get(pk=pago.mensualidad_id)
                _cerrar_inutilizables(cuenta, resumen_mensualidad(cuenta)["saldo"], forzar=True)
            elif desformalizar:
                for cuenta in Mensualidad.objects.filter(inscripcion=inscripcion).order_by("pk"):
                    _cerrar_inutilizables(cuenta, resumen_mensualidad(cuenta)["saldo"], forzar=True)
            cantidad = models.QuerySet(model=SolicitudAnulacionPago).filter(pk=actual.pk, estado="APROBADA").update(
                estado=actual.Estado.EJECUTADA, fecha_ejecucion=fecha, fecha_cierre=fecha,
                resultado_cierre="Movimiento compensatorio confirmado; el pago original se conserva.",
            )
            if cantidad != 1:
                raise ValidationError("La autorización cambió durante la ejecución.")
            actual.refresh_from_db()
            _notificar(actual, resolucion=True)
    if error_condicion is not None:
        raise error_condicion
    return reversion, True
