"""Evidencia privada e inmutable de las delegaciones de cuotas extraordinarias."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from .caja import HabilitacionCajaQuerySet


PERMISOS_EVENTO = (
    ("consultar_eventos", "Consultar cuotas extraordinarias"),
    ("crear_eventos", "Crear eventos"),
    ("editar_eventos", "Editar eventos"),
    ("publicar_eventos", "Publicar eventos"),
    ("registrar_participacion_evento", "Registrar participación"),
)
CODIGOS_EVENTO = frozenset(codigo for codigo, _ in PERMISOS_EVENTO)


class DelegacionPermisoEvento(models.Model):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                related_name="delegaciones_evento", editable=False)
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                       related_name="autorizaciones_evento", editable=False)
    codigo = models.CharField(max_length=40, choices=PERMISOS_EVENTO, editable=False)
    habilitada = models.BooleanField(editable=False)
    fecha = models.DateTimeField(auto_now_add=True)

    objects = HabilitacionCajaQuerySet.as_manager()

    class Meta:
        ordering = ("-pk",)
        default_permissions = ()
        constraints = [models.CheckConstraint(
            condition=~Q(usuario=F("autorizado_por")), name="usuarios_evento_sin_autoasignar",
        )]

    def save(self, *args, **kwargs):
        if self.pk is not None or not self._state.adding:
            raise ValidationError("La delegación de eventos es de solo lectura.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La delegación de eventos no se elimina.")
