"""Caja compartida: entradas físicas, conteos y cierres históricos inmutables."""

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


NOMBRE_CAJA_GENERAL = "Caja General — Colegio Santiago Apóstol"


def referencia_movimiento_caja():
    return f"CSA-C-{uuid.uuid4().hex.upper()}"


class CajaInstitucional(EvidenciaMensual):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    nombre = models.CharField(max_length=100, default=NOMBRE_CAJA_GENERAL, editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)
    activa = models.BooleanField(default=True)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "caja institucional"
        verbose_name_plural = "caja institucional"
        constraints = [models.CheckConstraint(condition=Q(pk=1, nombre=NOMBRE_CAJA_GENERAL, moneda="GTQ"), name="caja_general_unica_gtq")]

    def clean(self):
        super().clean()
        self._proteger_evidencia()

    def __str__(self):
        return self.nombre


class JornadaCaja(EvidenciaMensual):
    class Estado(models.TextChoices):
        ABIERTA = "ABIERTA", "Abierta"
        EN_ARQUEO = "EN_ARQUEO", "En arqueo"
        CERRADA = "CERRADA", "Cerrada"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    caja = models.ForeignKey(CajaInstitucional, on_delete=models.PROTECT, related_name="jornadas")
    fecha_operativa = models.DateField(editable=False)
    secuencia = models.PositiveIntegerField(editable=False)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ABIERTA, editable=False)
    fondo_inicial = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))], editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)
    abierta_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="jornadas_caja_abiertas")
    fecha_apertura = models.DateTimeField(default=timezone.now, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    confirmar_excepcional = models.BooleanField(default=False, editable=False)
    motivo_excepcional = models.TextField(max_length=2000, blank=True)
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="jornadas_caja_excepcionales")
    cerrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="jornadas_caja_cerradas")
    fecha_cierre = models.DateTimeField(null=True, blank=True, editable=False)
    arqueo_cierre = models.OneToOneField("pagos.ArqueoCaja", on_delete=models.PROTECT, null=True, blank=True, related_name="cierre_de_jornada")
    confirmar_incidencias = models.BooleanField(default=False, editable=False)
    observaciones_cierre = models.TextField(max_length=2000, blank=True)
    motivo_fuera_fecha = models.TextField(max_length=2000, blank=True)
    resumen_cierre = models.JSONField(default=dict, blank=True, editable=False)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "jornada de caja"
        verbose_name_plural = "jornadas de caja"
        ordering = ("-fecha_operativa", "-secuencia", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("caja",), condition=Q(estado__in=("ABIERTA", "EN_ARQUEO")), name="caja_una_jornada_activa"),
            models.UniqueConstraint(fields=("fecha_operativa", "secuencia"), name="caja_dia_secuencia_unicos"),
            models.CheckConstraint(condition=Q(estado__in=("ABIERTA", "EN_ARQUEO", "CERRADA")), name="caja_jornada_estado_valido"),
            models.CheckConstraint(condition=Q(fondo_inicial__gte=0, moneda="GTQ", secuencia__gte=1), name="caja_jornada_datos_validos"),
            models.CheckConstraint(
                condition=Q(secuencia=1, autorizado_por__isnull=True, confirmar_excepcional=False, motivo_excepcional="")
                | (Q(secuencia__gt=1, autorizado_por__isnull=False, confirmar_excepcional=True) & ~Q(motivo_excepcional="")),
                name="caja_apertura_excepcional_audit",
            ),
            models.CheckConstraint(
                condition=Q(estado="CERRADA", cerrada_por__isnull=False, fecha_cierre__isnull=False, arqueo_cierre__isnull=False)
                | (Q(estado__in=("ABIERTA", "EN_ARQUEO")) & Q(cerrada_por__isnull=True, fecha_cierre__isnull=True, arqueo_cierre__isnull=True)),
                name="caja_cierre_evidencia_coherente",
            ),
        ]
        indexes = [models.Index(fields=("fecha_operativa", "estado"), name="caja_jornada_fecha_estado_idx")]

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        self.motivo_excepcional = (self.motivo_excepcional or "").strip()
        if self._state.adding and (
            self.estado != self.Estado.ABIERTA or self.cerrada_por_id or self.fecha_cierre
            or self.arqueo_cierre_id or self.resumen_cierre or self.confirmar_incidencias
            or self.observaciones_cierre or self.motivo_fuera_fecha
        ):
            raise ValidationError("La jornada se crea abierta, sin arqueo ni cierre.")
        if self.caja_id != 1:
            raise ValidationError("La jornada pertenece exclusivamente a la Caja General.")
        if self.fecha_apertura and self.fecha_operativa != timezone.localtime(self.fecha_apertura).date():
            raise ValidationError("La fecha operativa se obtiene de la apertura registrada por el servidor.")

    def __str__(self):
        return f"Caja General · {self.fecha_operativa} · {self.secuencia}"


class MovimientoCaja(EvidenciaMensual):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    referencia = models.CharField(max_length=38, default=referencia_movimiento_caja, unique=True, editable=False)
    jornada = models.ForeignKey(JornadaCaja, on_delete=models.PROTECT, related_name="movimientos")
    pago_inscripcion = models.OneToOneField("pagos.PagoInscripcion", on_delete=models.PROTECT, null=True, blank=True, related_name="movimiento_caja")
    pago_mensualidad = models.OneToOneField("pagos.PagoMensualidad", on_delete=models.PROTECT, null=True, blank=True, related_name="movimiento_caja")
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))], editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)
    fecha = models.DateTimeField(editable=False)
    recibido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="movimientos_caja_recibidos")

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "entrada de caja"
        verbose_name_plural = "entradas de caja"
        ordering = ("-fecha", "-pk")
        constraints = [
            models.CheckConstraint(condition=Q(pago_inscripcion__isnull=False, pago_mensualidad__isnull=True) | Q(pago_inscripcion__isnull=True, pago_mensualidad__isnull=False), name="caja_movimiento_original_xor"),
            models.CheckConstraint(condition=Q(monto__gt=0, moneda="GTQ"), name="caja_movimiento_positivo_gtq"),
        ]
        indexes = [models.Index(fields=("jornada", "recibido_por", "fecha"), name="caja_mov_jornada_receptor_idx")]

    @property
    def tipo_pago(self):
        return "INSCRIPCION" if self.pago_inscripcion_id else "MENSUALIDAD"

    @property
    def pago_original(self):
        return self.pago_inscripcion if self.pago_inscripcion_id else self.pago_mensualidad

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        if bool(self.pago_inscripcion_id) == bool(self.pago_mensualidad_id):
            raise ValidationError("La entrada debe corresponder a un único cobro confirmado.")
        pago = self.pago_original
        if pago.estado != "CONFIRMADO" or (self.monto, self.moneda, self.fecha, self.recibido_por_id) != (
            pago.monto, pago.moneda, pago.fecha_confirmacion, pago.recibido_por_id,
        ):
            raise ValidationError("La entrada debe conservar el importe, fecha y receptor del cobro original.")
        if self._state.adding and (
            self.jornada.estado != JornadaCaja.Estado.ABIERTA
            or self.jornada.fecha_operativa != timezone.localtime(self.fecha).date()
        ):
            raise ValidationError("El cobro requiere una jornada abierta en su fecha operativa.")

    def __str__(self):
        return self.referencia


class ArqueoCaja(EvidenciaMensual):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    jornada = models.ForeignKey(JornadaCaja, on_delete=models.PROTECT, related_name="arqueos")
    version = models.PositiveIntegerField(editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    contado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="arqueos_caja_realizados")
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    total_contado = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))], editable=False)
    fondo_inicial = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    ingresos_brutos = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    importe_reversiones = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    neto_academico = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    por_conciliar = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    efectivo_esperado = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    diferencia = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    observaciones = models.TextField(max_length=2000, blank=True)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "arqueo de caja"
        verbose_name_plural = "arqueos de caja"
        ordering = ("-version", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("jornada", "version"), name="caja_arqueo_version_unica"),
            models.CheckConstraint(condition=Q(version__gte=1, total_contado__gte=0, fondo_inicial__gte=0, ingresos_brutos__gte=0, importe_reversiones__gte=0, neto_academico__gte=0, por_conciliar__gte=0, efectivo_esperado__gte=0), name="caja_arqueo_importes_validos"),
            models.CheckConstraint(condition=Q(efectivo_esperado=Round(F("fondo_inicial") + F("ingresos_brutos"), precision=2)), name="caja_arqueo_fisico_bruto"),
            models.CheckConstraint(condition=Q(diferencia=Round(F("total_contado") - F("efectivo_esperado"), precision=2)), name="caja_arqueo_diferencia_coherente"),
            models.CheckConstraint(condition=Q(neto_academico=Round(F("ingresos_brutos") - F("importe_reversiones"), precision=2), por_conciliar=F("importe_reversiones")), name="caja_arqueo_conciliacion"),
            models.CheckConstraint(condition=Q(diferencia=0) | ~Q(observaciones=""), name="caja_arqueo_diferencia_motivo"),
        ]

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        self.observaciones = (self.observaciones or "").strip()
        if self.diferencia != 0 and not self.observaciones:
            raise ValidationError({"observaciones": "Justifica la diferencia detectada en el conteo."})
        if self._state.adding and self.jornada.estado not in (JornadaCaja.Estado.ABIERTA, JornadaCaja.Estado.EN_ARQUEO):
            raise ValidationError("No se puede contar una jornada cerrada.")

    def __str__(self):
        return f"Arqueo {self.version} · {self.jornada}"
