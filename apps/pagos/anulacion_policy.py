"""Dirección autoriza; caja expresamente habilitada solicita y ejecuta."""

from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.usuarios.caja import tiene_habilitacion_anulacion


def puede_consultar_anulaciones(actor):
    return bool(
        has_institutional_permission(actor, "usuarios.consultar_pagos")
        and has_institutional_permission(actor, "usuarios.consultar_inscripciones")
    )


def puede_autorizar_anulacion(actor):
    return bool(
        puede_consultar_anulaciones(actor)
        and has_institutional_permission(actor, "usuarios.autorizar_anulacion_pago")
    )


def puede_solicitar_anulacion(actor, pago=None):
    if not is_active_authenticated(actor) or not puede_consultar_anulaciones(actor):
        return False
    if pago is None:
        return bool(tiene_habilitacion_anulacion(actor, "INSCRIPCION") or tiene_habilitacion_anulacion(actor, "MENSUALIDAD"))
    from .models import PagoInscripcion
    from .mensual_models import PagoMensualidad
    if isinstance(pago, PagoInscripcion):
        tipo = "INSCRIPCION"
    elif isinstance(pago, PagoMensualidad):
        tipo = "MENSUALIDAD"
    else:
        return False
    return tiene_habilitacion_anulacion(actor, tipo)


def puede_ver_solicitud(actor, solicitud):
    return bool(
        puede_consultar_anulaciones(actor)
        and (puede_autorizar_anulacion(actor) or solicitud.solicitante_id == actor.pk)
    )


def puede_ejecutar_anulacion(actor, solicitud):
    return bool(
        solicitud.solicitante_id == getattr(actor, "pk", None)
        and solicitud.estado in (solicitud.Estado.APROBADA, solicitud.Estado.EJECUTADA)
        and puede_solicitar_anulacion(actor, solicitud.pago_original)
    )
