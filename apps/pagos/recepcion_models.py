"""Referencia común de una recepción, sin un movimiento adicional de efectivo."""
from django.core.exceptions import ValidationError
from django.db import models
from .mensual_models import EvidenciaMensual


class RecepcionInscripcion(EvidenciaMensual):
    pago_inscripcion = models.OneToOneField('pagos.PagoInscripcion', on_delete=models.PROTECT, related_name='recepcion_integrada')
    revision = models.JSONField()
    detalle = models.JSONField()

    class Meta(EvidenciaMensual.Meta):
        abstract = False

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        if not self.revision or not self.detalle:
            raise ValidationError('La recepción requiere revisión y desglose completo.')
