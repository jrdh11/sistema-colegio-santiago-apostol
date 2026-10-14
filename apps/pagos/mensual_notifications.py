"""Avisos privados sin datos estudiantiles, emitidos después de confirmar SQL."""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.core.role_catalog import DIRECTION

from .mensual_models import NotificacionMensualidad, SolicitudParcialMensualidad
from .mensual_policy import puede_autorizar_parcialidad


logger = logging.getLogger(__name__)


def _entregar(solicitud, *, resolucion):
    try:
        registro = SolicitudParcialMensualidad.objects.filter(pk=solicitud.pk).first()
        if registro is None:
            return False
        if resolucion:
            if registro.estado == registro.Estado.PENDIENTE:
                return False
            destinatarios = (registro.solicitante_id,)
            tipo = NotificacionMensualidad.Tipo.RESOLUCION
            mensaje = "Tu solicitud de pago parcial tiene una resolución disponible."
        else:
            autoridades = get_user_model().objects.filter(is_active=True, groups__name=DIRECTION).distinct()
            destinatarios = tuple(actor.pk for actor in autoridades if puede_autorizar_parcialidad(actor))
            tipo = NotificacionMensualidad.Tipo.SOLICITUD
            mensaje = "Hay una solicitud de pago parcial pendiente de autorización."
        with transaction.atomic():
            for destinatario_id in destinatarios:
                NotificacionMensualidad.objects.get_or_create(
                    destinatario_id=destinatario_id, solicitud=registro, tipo=tipo,
                    defaults={"mensaje": mensaje},
                )
        return True
    except Exception:
        # No se registran excepciones, identificadores, importes ni argumentos.
        logger.warning("No se pudo entregar un aviso interno. La operación confirmada permanece válida y admite reintento técnico del aviso.")
        return False


def crear_notificaciones_solicitud(solicitud):
    return _entregar(solicitud, resolucion=False)


def crear_notificaciones_resolucion(solicitud):
    return _entregar(solicitud, resolucion=True)
