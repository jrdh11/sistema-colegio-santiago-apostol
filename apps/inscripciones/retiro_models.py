"""Evidencia inmutable de retiro; nunca representa una devolución."""
import uuid
from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from .traslado_models import VerificacionQuerySet


class RetiroInscripcion(models.Model):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    token = models.UUIDField(unique=True, editable=False)
    inscripcion = models.OneToOneField('inscripciones.Inscripcion', on_delete=models.PROTECT, related_name='retiro')
    fecha_efectiva = models.DateField()
    motivo = models.TextField(max_length=2000)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha_registro = models.DateTimeField(auto_now_add=True)
    detalle = models.JSONField(default=list, blank=True)
    objects = VerificacionQuerySet.as_manager()

    class Meta:
        default_permissions = ()
        constraints = [models.CheckConstraint(condition=~models.Q(motivo=''), name='retiro_motivo_obligatorio')]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('El retiro es evidencia inmutable.')
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('No se elimina el retiro.')
