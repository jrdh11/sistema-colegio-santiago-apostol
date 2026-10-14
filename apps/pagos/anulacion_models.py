"""Anulación autorizada mediante movimientos compensatorios, nunca destructivos."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Round
from django.utils import timezone

from .mensual_models import EvidenciaMensual


def referencia_reversion():
    return f"CSA-A-{uuid.uuid4().hex.upper()}"


class PagoOriginalMixin:
    @property
    def pago_original(self):
        return self.pago_inscripcion if self.pago_inscripcion_id else self.pago_mensualidad

    @property
    def tipo_pago(self):
        return "INSCRIPCION" if self.pago_inscripcion_id else "MENSUALIDAD"

    def _validar_original(self):
        if bool(self.pago_inscripcion_id) == bool(self.pago_mensualidad_id):
            raise ValidationError("Selecciona exclusivamente un pago original.")
        pago = self.pago_original
        if pago.estado != "CONFIRMADO" or pago.inscripcion_id != self.inscripcion_id:
            raise ValidationError("El pago original no corresponde a la inscripción.")
        if (self.monto, self.moneda) != (pago.monto, pago.moneda):
            raise ValidationError("La anulación debe corresponder al importe exacto del movimiento original.")


class SolicitudAnulacionPago(PagoOriginalMixin, EvidenciaMensual):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        EJECUTADA = "EJECUTADA", "Ejecutada"
        INVALIDADA = "INVALIDADA", "Invalidada"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="solicitudes_anulacion_pago")
    pago_inscripcion = models.ForeignKey("pagos.PagoInscripcion", on_delete=models.PROTECT, null=True, blank=True, related_name="solicitudes_anulacion")
    pago_mensualidad = models.ForeignKey("pagos.PagoMensualidad", on_delete=models.PROTECT, null=True, blank=True, related_name="solicitudes_anulacion")
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))], editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="anulaciones_pago_solicitadas")
    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    token_operacion = models.UUIDField(unique=True, editable=False)
    motivo = models.TextField(max_length=2000)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE, editable=False)
    resuelto_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="anulaciones_pago_resueltas")
    fecha_resolucion = models.DateTimeField(null=True, blank=True, editable=False)
    observaciones_resolucion = models.TextField(max_length=2000, blank=True)
    fecha_ejecucion = models.DateTimeField(null=True, blank=True, editable=False)
    fecha_cierre = models.DateTimeField(null=True, blank=True, editable=False)
    resultado_cierre = models.CharField(max_length=200, blank=True, editable=False)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "solicitud de anulación de pago"
        verbose_name_plural = "solicitudes de anulación de pagos"
        ordering = ("-fecha_solicitud", "-pk")
        constraints = [
            models.CheckConstraint(condition=Q(pago_inscripcion__isnull=False, pago_mensualidad__isnull=True) | Q(pago_inscripcion__isnull=True, pago_mensualidad__isnull=False), name="anulacion_solicitud_original_xor"),
            models.UniqueConstraint(fields=("pago_inscripcion",), condition=Q(estado__in=("PENDIENTE", "APROBADA")), name="anulacion_inscripcion_vigente"),
            models.UniqueConstraint(fields=("pago_mensualidad",), condition=Q(estado__in=("PENDIENTE", "APROBADA")), name="anulacion_mensualidad_vigente"),
            models.CheckConstraint(condition=Q(monto__gt=0, moneda="GTQ"), name="anulacion_solicitud_importe"),
            models.CheckConstraint(condition=~Q(motivo=""), name="anulacion_solicitud_motivo"),
            models.CheckConstraint(condition=Q(estado__in=("PENDIENTE", "APROBADA", "RECHAZADA", "EJECUTADA", "INVALIDADA")), name="anulacion_solicitud_estado"),
            models.CheckConstraint(condition=Q(resuelto_por__isnull=True) | ~Q(resuelto_por=F("solicitante")), name="anulacion_sin_auto_resolucion"),
            models.CheckConstraint(condition=~Q(estado="RECHAZADA") | ~Q(observaciones_resolucion=""), name="anulacion_rechazo_con_motivo"),
            models.CheckConstraint(condition=Q(resuelto_por__isnull=True, fecha_resolucion__isnull=True) | Q(resuelto_por__isnull=False, fecha_resolucion__isnull=False), name="anulacion_resolucion_coherente"),
            models.CheckConstraint(condition=~Q(estado__in=("APROBADA", "RECHAZADA", "EJECUTADA")) | Q(resuelto_por__isnull=False, fecha_resolucion__isnull=False), name="anulacion_resolucion_evidencia"),
            models.CheckConstraint(condition=Q(estado="EJECUTADA", fecha_ejecucion__isnull=False) | (~Q(estado="EJECUTADA") & Q(fecha_ejecucion__isnull=True)), name="anulacion_ejecucion_coherente"),
            models.CheckConstraint(condition=Q(estado__in=("RECHAZADA", "EJECUTADA", "INVALIDADA"), fecha_cierre__isnull=False) | Q(estado__in=("PENDIENTE", "APROBADA"), fecha_cierre__isnull=True), name="anulacion_cierre_coherente"),
        ]
        indexes = [models.Index(fields=("estado", "fecha_solicitud"), name="anulacion_estado_fecha_idx")]

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        self._validar_original()
        self.motivo = (self.motivo or "").strip()
        if not self.motivo:
            raise ValidationError({"motivo": "Justifica la anulación solicitada."})
        if self._state.adding and (
            self.estado != self.Estado.PENDIENTE or self.resuelto_por_id or self.fecha_resolucion
            or self.observaciones_resolucion or self.fecha_ejecucion or self.fecha_cierre or self.resultado_cierre
        ):
            raise ValidationError("La solicitud inicial debe quedar pendiente, sin resolución ni reversión.")

    def __str__(self):
        return f"Anulación {self.identificador} · {self.get_estado_display()}"


class ReversionPago(PagoOriginalMixin, EvidenciaMensual):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    referencia = models.CharField(max_length=38, default=referencia_reversion, unique=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    solicitud = models.OneToOneField(SolicitudAnulacionPago, on_delete=models.PROTECT, related_name="reversion")
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="reversiones_pago")
    pago_inscripcion = models.OneToOneField("pagos.PagoInscripcion", on_delete=models.PROTECT, null=True, blank=True, related_name="reversion")
    pago_mensualidad = models.OneToOneField("pagos.PagoMensualidad", on_delete=models.PROTECT, null=True, blank=True, related_name="reversion")
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))], editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)
    fecha_confirmacion = models.DateTimeField(default=timezone.now, editable=False)
    ejecutado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reversiones_pago_ejecutadas")
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reversiones_pago_autorizadas")
    importe_obligacion = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    total_pagado_anterior = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    total_pagado_posterior = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    saldo_anterior = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    saldo_posterior = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    estado_inscripcion_anterior = models.CharField(max_length=12, editable=False)
    estado_inscripcion_posterior = models.CharField(max_length=12, editable=False)
    fecha_formalizacion_anterior = models.DateTimeField(null=True, blank=True, editable=False)
    formalizado_por_anterior = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, editable=False, related_name="formalizaciones_revertidas")

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "reversión de pago"
        verbose_name_plural = "reversiones de pagos"
        ordering = ("-fecha_confirmacion", "-pk")
        constraints = [
            models.CheckConstraint(condition=Q(pago_inscripcion__isnull=False, pago_mensualidad__isnull=True) | Q(pago_inscripcion__isnull=True, pago_mensualidad__isnull=False), name="reversion_pago_original_xor"),
            models.CheckConstraint(condition=Q(monto__gt=0, moneda="GTQ"), name="reversion_importe_moneda"),
            models.CheckConstraint(condition=~Q(ejecutado_por=F("autorizado_por")), name="reversion_separacion_funciones"),
            models.CheckConstraint(condition=Q(importe_obligacion__gte=0, total_pagado_anterior__gte=0, total_pagado_posterior__gte=0, saldo_anterior__gte=0, saldo_posterior__gte=0), name="reversion_evidencia_no_negativa"),
            models.CheckConstraint(condition=Q(total_pagado_anterior=Round(F("total_pagado_posterior") + F("monto"), precision=2)), name="reversion_total_coherente"),
            models.CheckConstraint(condition=Q(saldo_posterior=Round(F("saldo_anterior") + F("monto"), precision=2)), name="reversion_saldo_coherente"),
            models.CheckConstraint(condition=Q(importe_obligacion=Round(F("total_pagado_anterior") + F("saldo_anterior"), precision=2)), name="reversion_obligacion_coherente"),
            models.CheckConstraint(condition=Q(estado_inscripcion_anterior__in=("PREINSCRITO", "INSCRITO", "ANULADO"), estado_inscripcion_posterior__in=("PREINSCRITO", "INSCRITO", "ANULADO")), name="reversion_matricula_valida"),
        ]
        indexes = [models.Index(fields=("inscripcion", "fecha_confirmacion"), name="reversion_insc_fecha_idx")]

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        self._validar_original()
        if self.solicitud_id:
            solicitud = self.solicitud
            if (
                solicitud.inscripcion_id != self.inscripcion_id
                or (solicitud.pago_inscripcion_id, solicitud.pago_mensualidad_id, solicitud.monto, solicitud.moneda)
                != (self.pago_inscripcion_id, self.pago_mensualidad_id, self.monto, self.moneda)
                or self.ejecutado_por_id != solicitud.solicitante_id
                or self.autorizado_por_id != solicitud.resuelto_por_id
            ):
                raise ValidationError("La reversión debe conservar exactamente su solicitud, original y responsables.")
            if self._state.adding and solicitud.estado != solicitud.Estado.APROBADA:
                raise ValidationError("La reversión requiere una solicitud aprobada aún no utilizada.")

    def __str__(self):
        return self.referencia


class NotificacionAnulacion(models.Model):
    class Tipo(models.TextChoices):
        SOLICITUD = "SOLICITUD", "Solicitud de anulación"
        RESOLUCION = "RESOLUCION", "Resolución de anulación"

    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="notificaciones_anulaciones")
    solicitud = models.ForeignKey(SolicitudAnulacionPago, on_delete=models.PROTECT, related_name="notificaciones")
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    mensaje = models.CharField(max_length=160)
    fecha = models.DateTimeField(auto_now_add=True)
    leida = models.BooleanField(default=False)

    class Meta:
        default_permissions = ()
        verbose_name = "notificación de anulación"
        verbose_name_plural = "notificaciones de anulaciones"
        ordering = ("-fecha", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("destinatario", "solicitud", "tipo"), name="anulacion_notificacion_unica"),
            models.CheckConstraint(condition=Q(tipo__in=("SOLICITUD", "RESOLUCION")), name="anulacion_notificacion_tipo"),
        ]
        indexes = [models.Index(fields=("destinatario", "leida", "fecha"), name="anulacion_notif_usuario_idx")]

    def __str__(self):
        return self.get_tipo_display()
