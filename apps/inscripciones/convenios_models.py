"""Copia PDF definitiva e inmutable del convenio emitido."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class ConvenioEscolar(models.Model):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    inscripcion = models.OneToOneField("inscripciones.Inscripcion", on_delete=models.PROTECT,
                                      related_name="convenio")
    encargado = models.ForeignKey("estudiantes.Encargado", on_delete=models.PROTECT)
    encargado_nombre = models.CharField(max_length=241)
    encargado_cui = models.CharField(max_length=13)
    estudiante_nombre = models.CharField(max_length=241)
    grado_carrera = models.CharField(max_length=255)
    nivel_codigo = models.CharField(max_length=30)
    entrada = models.TimeField()
    salida = models.TimeField()
    fecha_convenio = models.DateField()
    plantilla_sha256 = models.CharField(max_length=64)
    pdf_sha256 = models.CharField(max_length=64)
    pdf = models.BinaryField()
    emitido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    emitido_en = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Un convenio emitido no se reescribe; conserva su PDF original.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Los convenios emitidos no se eliminan.")
