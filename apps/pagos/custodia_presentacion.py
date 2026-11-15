"""Evidencia de entrega compartida por sus vistas y el historial de jornada."""
from django.core.exceptions import PermissionDenied

from .custodia_policy import puede_ver_operacion
from .caja_policy import es_direccion_caja
from .caja_models import MovimientoCaja
from .custodia_services import situacion_entrega


def datos_entrega(*, actor, operacion):
    if operacion.tipo != "ENTREGA":
        return {}
    if not puede_ver_operacion(actor, operacion):
        raise PermissionDenied
    evento = getattr(operacion, "evento_custodia", None)
    aceptada = evento.conciliacion if evento else None
    situacion = situacion_entrega(actor=actor, operacion=operacion) if operacion.reserva_vigente else {}
    cache = getattr(operacion, "_prefetched_objects_cache", {})
    propuestas = list(operacion.conciliaciones.all() if "conciliaciones" in cache else operacion.conciliaciones.select_related("registrado_por", "operacion"))
    presentadas = []
    for propuesta in propuestas:
        if aceptada and aceptada.pk == propuesta.pk:
            estado = "Aceptada"
        elif operacion.estado_efectivo == "CANCELADA":
            estado = "Cancelada — no aceptada"
        elif operacion.estado_efectivo == "CADUCADA":
            estado = "Caducada — no aceptada"
        elif operacion.estado_efectivo == "INVALIDADA":
            estado = "Invalidada — no aceptada"
        elif operacion.reserva_vigente and situacion.get("propuesta_vigente") and situacion["propuesta"].pk == propuesta.pk:
            estado = "Pendiente — Vigente para revisión"
        elif operacion.reserva_vigente:
            estado = "Invalidada para recepción — corte desactualizado"
        else:
            estado = "Propuesta histórica — no aceptada"
        movimientos = propuesta.movimientos_posteriores
        if not es_direccion_caja(actor):
            ids_propios = set(MovimientoCaja.objects.filter(
                pk__in=[movimiento["id"] for movimiento in movimientos], recibido_por_id=actor.pk,
            ).values_list("pk", flat=True))
            movimientos = [movimiento for movimiento in movimientos if movimiento["id"] in ids_propios]
        presentadas.append({"propuesta": propuesta, "estado": estado,
                            "movimientos_visibles": movimientos,
                            "movimientos_count": len(propuesta.movimientos_posteriores)})
    return {"situacion": situacion, "conciliaciones": propuestas,
            "conciliaciones_presentadas": presentadas, "conciliacion_aceptada": aceptada}
