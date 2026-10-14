"""Avisos internos persistentes generados después de confirmar cada operación."""

from functools import wraps
import logging

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION

from .models import Notificacion, SolicitudCorreccion


logger = logging.getLogger(__name__)


def _entrega_aislada(callback):
    """Un fallo de aviso nunca presenta como revertida una operación confirmada.

    La entrega puede reintentarse invocando el mismo callback: su clave única
    conserva los avisos existentes. No hay reintento automático en esta etapa.
    """
    @wraps(callback)
    def entregar(*args, **kwargs):
        try:
            return callback(*args, **kwargs)
        except Exception:
            # Omite excepción, referencias y argumentos, que pueden ser privados.
            logger.warning(
                "No se pudo completar una notificación interna. "
                "La operación principal permanece confirmada; la entrega admite reintento técnico."
            )
            return False

    return entregar


@_entrega_aislada
def crear_notificaciones_solicitud(solicitud):
    """Callback de on_commit: la referencia siempre procede de la base confirmada."""
    registro = SolicitudCorreccion.objects.filter(pk=solicitud.pk).first()
    if registro is None:
        return False
    destinatarios = get_user_model().objects.filter(
        is_active=True, groups__name__in=(DIRECTION, ACADEMIC_COORDINATION),
    ).values_list("pk", flat=True).distinct()
    with transaction.atomic():
        for destinatario_id in destinatarios:
            Notificacion.objects.get_or_create(
                destinatario_id=destinatario_id, tipo=Notificacion.Tipo.SOLICITUD,
                solicitud=registro,
                defaults={"mensaje": "Hay una solicitud de corrección pendiente de revisión."},
            )
    return True


@_entrega_aislada
def crear_notificaciones_resolucion(solicitud):
    registro = SolicitudCorreccion.objects.filter(pk=solicitud.pk).first()
    if registro is None or registro.estado == SolicitudCorreccion.Estado.PENDIENTE:
        return False
    with transaction.atomic():
        Notificacion.objects.get_or_create(
            destinatario_id=registro.solicitante_id,
            tipo=Notificacion.Tipo.RESOLUCION, solicitud=registro,
            defaults={"mensaje": "Tu solicitud de corrección tiene una resolución disponible."},
        )
    return True
