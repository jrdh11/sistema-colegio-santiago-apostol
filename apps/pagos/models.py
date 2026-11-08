"""Movimientos de efectivo inmutables y evidencia económica del comprobante."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Round
from django.utils import timezone


def referencia_comprobante():
    return f"CSA-I-{uuid.uuid4().hex.upper()}"


class PagoInscripcionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Los pagos confirmados no pueden modificarse.")

    def delete(self):
        raise ValidationError("Los pagos confirmados no pueden eliminarse.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("Registra el efectivo mediante el servicio de cobro autorizado.")


class PagoInscripcion(models.Model):
    class Metodo(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"

    class Estado(models.TextChoices):
        CONFIRMADO = "CONFIRMADO", "Confirmado"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="pagos_inscripcion")
    tarifa = models.ForeignKey("academico.TarifaAcademica", on_delete=models.PROTECT, related_name="pagos_inscripcion")
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    metodo = models.CharField(max_length=8, choices=Metodo.choices, default=Metodo.EFECTIVO, editable=False)
    fecha_confirmacion = models.DateTimeField(default=timezone.now, editable=False)
    recibido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cobros_inscripcion_recibidos")
    referencia = models.CharField(max_length=38, default=referencia_comprobante, unique=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.CONFIRMADO, editable=False)
    observaciones = models.TextField(max_length=1000, blank=True)
    costo_inscripcion = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    total_abonado_anterior = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    saldo_restante = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)

    objects = PagoInscripcionQuerySet.as_manager()

    class Meta:
        verbose_name = "pago de inscripción"
        verbose_name_plural = "pagos de inscripción"
        ordering = ("-fecha_confirmacion", "-pk")
        constraints = [
            models.CheckConstraint(condition=Q(monto__gt=0), name="pago_inscripcion_monto_positivo"),
            models.CheckConstraint(condition=Q(metodo="EFECTIVO", estado="CONFIRMADO", moneda="GTQ"), name="pago_inscripcion_tipo_confirmado"),
            models.CheckConstraint(condition=Q(costo_inscripcion__gte=0, total_abonado_anterior__gte=0, saldo_restante__gte=0), name="pago_inscripcion_importes_validos"),
            models.CheckConstraint(condition=Q(costo_inscripcion=Round(F("total_abonado_anterior") + F("monto") + F("saldo_restante"), precision=2)), name="pago_inscripcion_evidencia_balance"),
        ]
        indexes = [models.Index(fields=("inscripcion", "fecha_confirmacion"), name="pago_inscripcion_fecha_idx")]

    @property
    def total_abonado(self):
        return self.total_abonado_anterior + self.monto

    def clean(self):
        super().clean()
        self.observaciones = (self.observaciones or "").strip()
        if not self._state.adding:
            anterior = type(self).objects.filter(pk=self.pk).values().first()
            if anterior is None or any(anterior[field.attname] != getattr(self, field.attname) for field in self._meta.concrete_fields):
                raise ValidationError("El movimiento confirmado es histórico y no puede modificarse.")
            return
        if self.pk is not None:
            raise ValidationError("El identificador del pago se genera en el servidor.")
        if self.inscripcion_id:
            inscripcion = self.inscripcion
            if inscripcion.estado == inscripcion.Estado.ANULADO:
                raise ValidationError("No se permiten cobros sobre una inscripción anulada.")
            if self.tarifa_id != inscripcion.tarifa_id or self.costo_inscripcion != inscripcion.costo_inscripcion:
                raise ValidationError("El cobro debe conservar la tarifa y el costo histórico de la inscripción.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Los pagos confirmados no pueden eliminarse.")

    def __str__(self):
        return self.referencia


# Django descubre los modelos normalizados del subdominio desde este módulo.
from .mensual_models import Mensualidad, NotificacionMensualidad, PagoMensualidad, SolicitudParcialMensualidad  # noqa: E402,F401
from .anulacion_models import NotificacionAnulacion, ReversionPago, SolicitudAnulacionPago  # noqa: E402,F401
from .caja_models import ArqueoCaja, CajaInstitucional, DetalleDenominacionArqueo, JornadaCaja, MovimientoCaja  # noqa: E402,F401
from .caja_control_models import CorteCaja, EvidenciaDepositoCaja, SolicitudCierreCaja, AutorizacionFondoCaja  # noqa: E402,F401
from .custodia_models import ConciliacionEntregaCaja, DetalleDenominacionConteo, EventoCustodiaCaja, HistorialOperacionCaja, OperacionConteoCaja  # noqa: E402,F401

from .beca_models import BecaEstudiante, HistorialBeca  # noqa: F401,E402

from .mora_models import ConfiguracionMora, CargoMora, ExcepcionMora  # noqa: F401,E402

from .evento_models import Evento, SolicitudEvento, ParticipanteEvento, HistorialEvento, PagoEvento, AnulacionEvento, ReversionEvento
from .recepcion_models import RecepcionInscripcion
