"""Presentación histórica: el movimiento original permanece intacto."""

from django.core.exceptions import ObjectDoesNotExist
from django.urls import reverse

from .anulacion_policy import puede_solicitar_anulacion


def preparar_pago(actor, pago):
    try:
        reversion = pago.reversion
    except ObjectDoesNotExist:
        reversion = None
    pago.reversion_presentada = reversion
    pago.url_constancia_anulacion = reverse(
        "pagos:anulacion_constancia", kwargs={"identificador": reversion.identificador},
    ) if reversion else None
    tipo = "mensualidad" if pago._meta.model_name == "pagomensualidad" else "inscripcion"
    pago.url_solicitar_anulacion = reverse(
        f"pagos:anulacion_solicitar_{tipo}", kwargs={"identificador": pago.identificador},
    ) if reversion is None and puede_solicitar_anulacion(actor, pago) else None
    return pago


def preparar_pagos(actor, pagos):
    return [preparar_pago(actor, pago) for pago in pagos]
