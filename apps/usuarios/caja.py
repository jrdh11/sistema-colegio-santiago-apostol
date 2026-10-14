"""Evidencia inmutable de la habilitación limitada para cobros de inscripción."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


PERMISOS_CAJA = frozenset({
    "usuarios.consultar_pagos", "usuarios.registrar_cobro_inscripcion",
})
CODIGOS_PERMISOS_CAJA = frozenset(
    identificador.split(".", 1)[1] for identificador in PERMISOS_CAJA
)


class HabilitacionCajaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("La evidencia de habilitación de caja no se modifica.")

    def delete(self):
        raise ValidationError("La evidencia de habilitación de caja no se elimina.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("Utiliza el servicio de habilitación de caja autorizado.")


class HabilitacionCaja(models.Model):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="habilitaciones_caja", editable=False,
    )
    autorizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="autorizaciones_caja", editable=False,
    )
    habilitada = models.BooleanField(editable=False)
    fecha = models.DateTimeField(auto_now_add=True)

    objects = HabilitacionCajaQuerySet.as_manager()

    class Meta:
        ordering = ("-pk",)
        verbose_name = "habilitación de caja"
        verbose_name_plural = "habilitaciones de caja"
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=~Q(usuario=F("autorizado_por")),
                name="usuarios_caja_sin_autoasignar",
            ),
        ]
        indexes = [models.Index(fields=("usuario", "id"), name="usuarios_caja_usuario_idx")]

    def clean(self):
        super().clean()
        if self.pk is not None or not self._state.adding:
            raise ValidationError("La evidencia de habilitación de caja es de solo lectura.")
        from apps.core.role_catalog import DIRECTION, SECRETARIAT
        from .personal_policy import autoridad_personal
        if not self.usuario_id or not self.autorizado_por_id:
            raise ValidationError("La habilitación requiere cuenta y autoridad.")
        if self.usuario_id == self.autorizado_por_id:
            raise ValidationError("No puedes habilitar tu propia cuenta para caja.")
        if autoridad_personal(self.autorizado_por) != DIRECTION:
            raise ValidationError("La habilitación de caja requiere Dirección.")
        cuenta = self.usuario
        if cuenta.is_staff or cuenta.is_superuser or tuple(cuenta.groups.values_list("name", flat=True)) != (SECRETARIAT,):
            raise ValidationError("La habilitación se limita a cuentas ordinarias de Secretaría.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La evidencia de habilitación de caja no se elimina.")


def ultima_habilitacion_caja(cuenta):
    if not getattr(cuenta, "pk", None):
        return None
    return HabilitacionCaja.objects.filter(usuario_id=cuenta.pk).first()


def tiene_habilitacion_caja(cuenta):
    """Comprueba evidencia vigente y asignación real, sin bypass de superusuario."""
    if not getattr(cuenta, "pk", None) or cuenta.is_staff or cuenta.is_superuser:
        return False
    from apps.core.role_catalog import SECRETARIAT
    if tuple(cuenta.groups.values_list("name", flat=True)) != (SECRETARIAT,):
        return False
    permisos = set(cuenta.user_permissions.values_list(
        "content_type__app_label", "content_type__model", "codename",
    ))
    permitidos = {("usuarios", "usuario", codigo) for codigo in CODIGOS_PERMISOS_CAJA}
    if permisos != permitidos:
        return False
    ultima = ultima_habilitacion_caja(cuenta)
    return bool(ultima and ultima.habilitada)
