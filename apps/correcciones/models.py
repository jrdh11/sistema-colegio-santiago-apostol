"""Solicitudes inmutables; los servicios son el único escritor de resoluciones."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from .catalog import CAMPOS_CORREGIBLES


class SolicitudCorreccionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Las solicitudes se resuelven mediante el servicio de autorización.")

    def delete(self):
        raise ValidationError("La evidencia de correcciones no se elimina.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("Crea solicitudes mediante el servicio autorizado.")


class SolicitudCorreccion(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        OBSOLETA = "OBSOLETA", "Obsoleta"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="solicitudes_correccion")
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="correcciones_solicitadas")
    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    valores_anteriores = models.JSONField()
    valores_propuestos = models.JSONField()
    contexto_original = models.JSONField()
    requiere_direccion = models.BooleanField(default=False, editable=False)
    motivo = models.TextField(max_length=2000)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE, editable=False)
    resuelto_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="correcciones_resueltas")
    fecha_resolucion = models.DateTimeField(null=True, blank=True)
    observaciones_resolucion = models.TextField(max_length=2000, blank=True)

    objects = SolicitudCorreccionQuerySet.as_manager()

    class Meta:
        verbose_name = "solicitud de corrección"
        verbose_name_plural = "solicitudes de corrección"
        ordering = ("-fecha_solicitud", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("inscripcion",), condition=Q(estado="PENDIENTE"), name="corr_inscripcion_pendiente"),
            models.CheckConstraint(condition=Q(estado__in=("PENDIENTE", "APROBADA", "RECHAZADA", "OBSOLETA")), name="corr_estado_valido"),
            models.CheckConstraint(condition=~Q(motivo=""), name="corr_motivo_obligatorio"),
            models.CheckConstraint(condition=~Q(estado="RECHAZADA") | ~Q(observaciones_resolucion=""), name="corr_rechazo_con_motivo"),
            models.CheckConstraint(condition=Q(resuelto_por__isnull=True) | ~Q(resuelto_por=F("solicitante")), name="corr_sin_auto_resolucion"),
            models.CheckConstraint(
                condition=Q(estado="PENDIENTE", resuelto_por__isnull=True, fecha_resolucion__isnull=True, observaciones_resolucion="")
                | (~Q(estado="PENDIENTE") & Q(resuelto_por__isnull=False, fecha_resolucion__isnull=False)),
                name="corr_resolucion_coherente",
            ),
        ]
        indexes = [models.Index(fields=("estado", "fecha_solicitud"), name="corr_estado_fecha_idx")]

    def clean(self):
        super().clean()
        if not isinstance(self.valores_propuestos, dict) or not self.valores_propuestos:
            raise ValidationError("La solicitud debe incluir al menos un cambio.")
        if not isinstance(self.valores_anteriores, dict) or set(self.valores_anteriores) != set(self.valores_propuestos):
            raise ValidationError("Los valores originales deben corresponder a los campos propuestos.")
        if set(self.valores_propuestos) - set(CAMPOS_CORREGIBLES):
            raise ValidationError("La solicitud incluye campos que no pueden corregirse.")
        if any(self.valores_anteriores[k] == v for k, v in self.valores_propuestos.items()):
            raise ValidationError("Todos los campos de la solicitud deben contener un cambio real.")
        self.motivo = (self.motivo or "").strip()
        if not self.motivo:
            raise ValidationError({"motivo": "Justifica la corrección solicitada."})
        if self._state.adding:
            if self.estado != self.Estado.PENDIENTE or self.resuelto_por_id or self.fecha_resolucion or self.observaciones_resolucion:
                raise ValidationError("Una nueva solicitud debe quedar pendiente, sin resolución.")
        else:
            anterior = type(self).objects.filter(pk=self.pk).values().first()
            if anterior is None or any(anterior[f.attname] != getattr(self, f.attname) for f in self._meta.concrete_fields):
                raise ValidationError("La solicitud histórica es de solo lectura.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La evidencia de correcciones no se elimina.")

    @property
    def campos(self):
        return tuple(self.valores_propuestos)

    def __str__(self):
        return f"Corrección {self.identificador} · {self.get_estado_display()}"


class Notificacion(models.Model):
    class Tipo(models.TextChoices):
        SOLICITUD = "SOLICITUD", "Solicitud de corrección"
        RESOLUCION = "RESOLUCION", "Resolución de corrección"

    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="notificaciones_correcciones")
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    mensaje = models.CharField(max_length=160)
    fecha = models.DateTimeField(auto_now_add=True)
    leida = models.BooleanField(default=False)
    solicitud = models.ForeignKey(SolicitudCorreccion, on_delete=models.PROTECT, related_name="notificaciones")

    class Meta:
        ordering = ("-fecha", "-pk")
        verbose_name = "notificación interna"
        verbose_name_plural = "notificaciones internas"
        constraints = [
            models.UniqueConstraint(fields=("destinatario", "solicitud", "tipo"), name="corr_notificacion_unica"),
            models.CheckConstraint(condition=Q(tipo__in=("SOLICITUD", "RESOLUCION")), name="corr_notificacion_tipo_valido"),
        ]
        indexes = [models.Index(fields=("destinatario", "leida", "fecha"), name="corr_notif_usuario_leida_idx")]

    def __str__(self):
        return self.get_tipo_display()
