"""Preparación explícita de caja mediante servicios reales en pruebas aisladas.

Este módulo no lo importa ningún flujo operativo. No desactiva comprobaciones
de fecha, autoridad, permisos o cierre para los escenarios financieros previos.
"""

from decimal import Decimal
import uuid

from django.utils import timezone


def asegurar_jornada_pruebas(*, actor):
    from .caja_models import JornadaCaja
    from .caja_services import abrir_caja

    jornada = JornadaCaja.objects.filter(estado__in=("ABIERTA", "EN_ARQUEO")).first()
    if jornada is not None:
        if jornada.fecha_operativa != timezone.localdate() or jornada.estado != "ABIERTA":
            raise AssertionError("La prueba debe cerrar explícitamente la jornada anterior.")
        return jornada
    jornada, _ = abrir_caja(
        actor=actor, fondo_inicial=Decimal("0.00"),
        token_operacion=uuid.uuid4(), confirmado=True,
    )
    return jornada


def cerrar_jornada_vacia_pruebas(*, jornada, contador, autoridad):
    """Cambiar el reloj de una prueba exige antes un cierre real y separado."""
    from .caja_services import cerrar_caja, registrar_arqueo, resumen_jornada

    if resumen_jornada(actor=autoridad, jornada=jornada)["efectivo_esperado"] != Decimal("0.00"):
        raise AssertionError("Esta preparación solo permite cerrar una jornada vacía.")
    registrar_arqueo(
        actor=contador, jornada=jornada, total_contado=Decimal("0.00"),
        token_operacion=uuid.uuid4(), confirmado=True,
        observaciones="Arqueo ficticio de jornada vacía para cambiar la fecha de la prueba.",
    )
    return cerrar_caja(
        actor=autoridad, jornada=jornada, confirmado=True,
        observaciones="Cierre de preparación con contador y autoridad distintos.",
    )
