"""Avisos privados de anulaciones, posteriores a la confirmación SQL."""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.core.role_catalog import DIRECTION

from .anulacion_models import NotificacionAnulacion, SolicitudAnulacionPago
from .anulacion_policy import puede_autorizar_anulacion


logger = logging.getLogger(__name__)


def _entregar(solicitud, *, resolucion):
    try:
        actual = SolicitudAnulacionPago.objects.filter(pk=solicitud.pk).first()
        if actual is None:
            return False
        if resolucion:
            if actual.estado == actual.Estado.PENDIENTE:
                return False
            destinatarios = (actual.solicitante_id,)
            tipo = NotificacionAnulacion.Tipo.RESOLUCION
            mensaje = "Tu solicitud de anulación tiene una resolución disponible."
        else:
            autoridades = get_user_model().objects.filter(is_active=True, groups__name=DIRECTION).distinct()
            destinatarios = tuple(actor.pk for actor in autoridades if puede_autorizar_anulacion(actor))
            tipo = NotificacionAnulacion.Tipo.SOLICITUD
            mensaje = "Hay una solicitud de anulación pendiente de autorización."
        with transaction.atomic():
            for destinatario_id in destinatarios:
                NotificacionAnulacion.objects.get_or_create(
                    destinatario_id=destinatario_id, solicitud=actual, tipo=tipo,
                    defaults={"mensaje": mensaje},
                )
        return True
    except Exception:
        logger.warning("No se pudo entregar un aviso interno. La operación confirmada permanece válida y admite reintento técnico del aviso.")
        return False


def crear_notificaciones_solicitud(solicitud):
    return _entregar(solicitud, resolucion=False)


def crear_notificaciones_resolucion(solicitud):
    return _entregar(solicitud, resolucion=True)
