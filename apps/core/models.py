"""Identidad única institucional; las modificaciones usan el servicio validado."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from .identidad_storage import IdentidadStorage


NOMBRE_INSTITUCIONAL = "Colegio Santiago Apóstol"


class IdentidadQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Utiliza la configuración institucional autorizada.")

    def delete(self):
        raise ValidationError("La configuración institucional no puede eliminarse.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("Solo existe una configuración institucional.")

    def bulk_update(self, *args, **kwargs):
        raise ValidationError("Utiliza la configuración institucional autorizada.")


class ConfiguracionInstitucional(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    nombre = models.CharField(max_length=180, default=NOMBRE_INSTITUCIONAL)
    logotipo = models.FileField(storage=IdentidadStorage(), blank=True, max_length=100, editable=False)
    logotipo_mime = models.CharField(max_length=10, blank=True, editable=False)
    revision = models.UUIDField(default=uuid.uuid4, editable=False)
    fecha_actualizacion = models.DateTimeField(null=True, blank=True, editable=False)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="actualizaciones_identidad_institucional", editable=False,
    )

    objects = IdentidadQuerySet.as_manager()

    class Meta:
        verbose_name = "configuración institucional"
        verbose_name_plural = "configuración institucional"
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="core_identidad_unica"),
            models.CheckConstraint(condition=~Q(nombre=""), name="core_identidad_nombre_presente"),
            models.CheckConstraint(
                condition=Q(logotipo="", logotipo_mime="")
                | (~Q(logotipo="") & Q(logotipo_mime__in=("image/png", "image/jpeg"))),
                name="core_identidad_imagen_coherente",
            ),
            models.CheckConstraint(
                condition=Q(actualizado_por__isnull=True, fecha_actualizacion__isnull=True)
                | Q(actualizado_por__isnull=False, fecha_actualizacion__isnull=False),
                name="core_identidad_autor_fecha_coherentes",
            ),
        ]

    def save(self, *args, **kwargs):
        raise ValidationError("Utiliza el servicio autorizado de configuración institucional.")

    def delete(self, *args, **kwargs):
        raise ValidationError("La configuración institucional no puede eliminarse.")

    def __str__(self):
        return self.nombre
