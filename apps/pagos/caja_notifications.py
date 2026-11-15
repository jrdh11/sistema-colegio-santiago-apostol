"""Avisos de cierre calculados desde solicitudes vigentes, sin escrituras."""

from .caja_control_models import SolicitudCierreCaja
from .caja_policy import puede_aprobar_cierre


MENSAJE_CIERRE_PENDIENTE = "Hay un cierre de Caja General pendiente de aprobación"


def solicitudes_cierre_notificables(actor):
    """La autorización y la separación de funciones se aplican en la consulta."""
    if not puede_aprobar_cierre(actor):
        return SolicitudCierreCaja.objects.none()
    return (SolicitudCierreCaja.objects.filter(estado=SolicitudCierreCaja.Estado.PENDIENTE)
            .exclude(solicitado_por_id=actor.pk)
            .exclude(arqueo__contado_por_id=actor.pk))
