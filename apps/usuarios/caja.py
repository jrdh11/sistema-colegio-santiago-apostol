"""Habilitaciones independientes e inmutables de las dos operaciones de caja."""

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
CODIGOS_PERMISOS_MENSUALIDAD = frozenset({
    "consultar_pagos", "registrar_cobro_mensualidad", "solicitar_mensualidad_parcial",
})
CODIGO_PERMISO_ANULACION = "solicitar_anulacion_pago"
CODIGOS_PERMISOS_CAJA_TODOS = (
    CODIGOS_PERMISOS_CAJA | CODIGOS_PERMISOS_MENSUALIDAD | {CODIGO_PERMISO_ANULACION, "registrar_cobro_evento"}
)


class HabilitacionCajaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("La evidencia de habilitación de caja no se modifica.")

    def delete(self):
        raise ValidationError("La evidencia de habilitación de caja no se elimina.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("Utiliza el servicio de habilitación de caja autorizado.")


class HabilitacionCaja(models.Model):
    class TipoCobro(models.TextChoices):
        INSCRIPCION = "INSCRIPCION", "Inscripción"
        MENSUALIDAD = "MENSUALIDAD", "Mensualidades"
        EVENTO = "EVENTO", "Cuotas extraordinarias"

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
    tipo_cobro = models.CharField(
        max_length=12, choices=TipoCobro.choices,
        default=TipoCobro.INSCRIPCION, editable=False,
    )
    permite_anulaciones = models.BooleanField(default=False, editable=False)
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
            models.CheckConstraint(
                condition=Q(tipo_cobro__in=("INSCRIPCION", "MENSUALIDAD", "EVENTO")),
                name="usuarios_caja_tipo_valido",
            ),
            models.CheckConstraint(
                condition=Q(habilitada=True) | Q(permite_anulaciones=False),
                name="usuarios_caja_anula_si_activa",
            ),
        ]
        indexes = [
            models.Index(fields=("usuario", "id"), name="usuarios_caja_usuario_idx"),
            models.Index(fields=("usuario", "tipo_cobro", "id"), name="usuarios_caja_tipo_idx"),
        ]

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
        if self.permite_anulaciones and not self.habilitada:
            raise ValidationError("Las anulaciones requieren la habilitación de caja vigente.")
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


class DelegacionCierreCaja(models.Model):
    """Decisión inmutable sobre el permiso personal de supervisar cierres."""

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                related_name="delegaciones_cierre_caja", editable=False)
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                       related_name="autorizaciones_cierre_caja", editable=False)
    habilitada = models.BooleanField(editable=False)
    fecha = models.DateTimeField(auto_now_add=True)

    objects = HabilitacionCajaQuerySet.as_manager()

    class Meta:
        ordering = ("-pk",)
        default_permissions = ()
        constraints = [models.CheckConstraint(
            condition=~Q(usuario=F("autorizado_por")), name="usuarios_cierre_sin_autoasignar",
        )]

    def save(self, *args, **kwargs):
        if self.pk is not None or not self._state.adding:
            raise ValidationError("La delegación de cierre es de solo lectura.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La delegación de cierre no se elimina.")


def codigos_permisos_caja(tipo_cobro=HabilitacionCaja.TipoCobro.INSCRIPCION):
    if tipo_cobro == HabilitacionCaja.TipoCobro.INSCRIPCION:
        return CODIGOS_PERMISOS_CAJA
    if tipo_cobro == HabilitacionCaja.TipoCobro.MENSUALIDAD:
        return CODIGOS_PERMISOS_MENSUALIDAD
    if tipo_cobro == "EVENTO":
        return frozenset({"consultar_pagos", "registrar_cobro_evento"})
    raise ValidationError("El tipo de autorización de caja no es válido.")


def ultima_habilitacion_caja(cuenta, tipo_cobro=HabilitacionCaja.TipoCobro.INSCRIPCION):
    codigos_permisos_caja(tipo_cobro)
    if not getattr(cuenta, "pk", None):
        return None
    return HabilitacionCaja.objects.filter(usuario_id=cuenta.pk, tipo_cobro=tipo_cobro).first()


def tipos_caja_vigentes(cuenta):
    """La última decisión de cada operación gobierna solo esa habilitación."""
    return frozenset(
        tipo for tipo in HabilitacionCaja.TipoCobro.values
        if (ultima := ultima_habilitacion_caja(cuenta, tipo)) and ultima.habilitada
    )


def codigos_caja_autorizados(cuenta):
    decisiones = [
        ultima for tipo in HabilitacionCaja.TipoCobro.values
        if (ultima := ultima_habilitacion_caja(cuenta, tipo)) and ultima.habilitada
    ]
    codigos = frozenset().union(*(codigos_permisos_caja(ultima.tipo_cobro) for ultima in decisiones))
    if any(ultima.permite_anulaciones for ultima in decisiones):
        codigos |= {CODIGO_PERMISO_ANULACION}
    return codigos


def tiene_habilitacion_caja(cuenta, tipo_cobro=HabilitacionCaja.TipoCobro.INSCRIPCION):
    """Comprueba evidencia vigente y asignación real, sin bypass de superusuario."""
    if not getattr(cuenta, "pk", None) or cuenta.is_staff or cuenta.is_superuser:
        return False
    from apps.core.role_catalog import SECRETARIAT
    if tuple(cuenta.groups.values_list("name", flat=True)) != (SECRETARIAT,):
        return False
    permisos = set(cuenta.user_permissions.values_list(
        "content_type__app_label", "content_type__model", "codename",
    ))
    tipos = tipos_caja_vigentes(cuenta)
    if tipo_cobro not in tipos:
        return False
    codigos = codigos_caja_autorizados(cuenta)
    permitidos = {("usuarios", "usuario", codigo) for codigo in codigos}
    from .evento_permisos import CODIGOS_EVENTO
    permisos_operativos = permisos - {("usuarios", "usuario", codigo) for codigo in CODIGOS_EVENTO | {"aprobar_cierre_caja"}}
    if permisos_operativos != permitidos:
        return False
    return True


def tiene_habilitacion_anulacion(cuenta, tipo_cobro=HabilitacionCaja.TipoCobro.INSCRIPCION):
    """Solicitar/ejecutar no autoriza: requiere delegación explícita del tipo."""
    if (
        not getattr(cuenta, "is_active", False)
        or getattr(cuenta, "debe_cambiar_password", False)
        or not tiene_habilitacion_caja(cuenta, tipo_cobro)
    ):
        return False
    ultima = ultima_habilitacion_caja(cuenta, tipo_cobro)
    return bool(
        ultima and ultima.habilitada and ultima.permite_anulaciones
        and cuenta.user_permissions.filter(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename=CODIGO_PERMISO_ANULACION,
        ).exists()
    )
