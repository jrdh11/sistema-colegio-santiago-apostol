"""Evidencia de cortes, depósitos, cierres supervisados y fondo excepcional."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from .denominaciones import catalogo_registrado_por_campos, normalizar_desglose, total_desglose
from .mensual_models import EvidenciaMensual


class CorteCaja(EvidenciaMensual):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    jornada = models.ForeignKey("pagos.JornadaCaja", on_delete=models.PROTECT, related_name="cortes")
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    movimiento_inicial_id = models.PositiveBigIntegerField(default=0, editable=False)
    movimiento_final_id = models.PositiveBigIntegerField(default=0, editable=False)
    ingresos_periodo = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    retiros_periodo = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    efectivo_esperado = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    desglose = models.JSONField(null=True, blank=True, editable=False)
    total_contado = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, editable=False)
    diferencia = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, editable=False)
    huella_movimientos = models.CharField(max_length=64, editable=False)
    observaciones = models.TextField(max_length=2000, blank=True)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        ordering = ("-fecha", "-pk")
        constraints = [models.CheckConstraint(
            condition=Q(ingresos_periodo__gte=0, retiros_periodo__gte=0, efectivo_esperado__gte=0,
                        movimiento_final_id__gte=F("movimiento_inicial_id")),
            name="caja_corte_importes_validos",
        ), models.CheckConstraint(
            condition=Q(desglose__isnull=True, total_contado__isnull=True, diferencia__isnull=True)
            | Q(desglose__isnull=False, total_contado__isnull=False, diferencia__isnull=False, total_contado__gte=0,
                diferencia=F("total_contado") - F("efectivo_esperado")),
            name="caja_corte_conteo_coherente",
        )]

    def clean(self):
        self._proteger_evidencia()
        if self._state.adding:
            if self.desglose is None or self.total_contado is None or self.diferencia is None:
                raise ValidationError("El corte nuevo requiere un conteo físico completo.")
            cantidades = normalizar_desglose(self.desglose)
            if self.desglose != cantidades or total_desglose(cantidades) != self.total_contado or self.diferencia != self.total_contado - self.efectivo_esperado:
                raise ValidationError("El conteo del corte debe coincidir con sus denominaciones y saldo.")
            if self.diferencia and not (self.observaciones or "").strip():
                raise ValidationError("Justifica la diferencia del corte.")

    @property
    def saldo_anterior(self):
        return self.efectivo_esperado - self.ingresos_periodo + self.retiros_periodo

    @property
    def grupos_denominaciones(self):
        if self.desglose is None:
            return []
        catalogo = catalogo_registrado_por_campos(self.desglose)
        cantidades = normalizar_desglose(self.desglose, catalogo=catalogo)
        if total_desglose(cantidades, catalogo=catalogo) != self.total_contado:
            raise ValidationError("El conteo histórico del corte no coincide con su desglose.")
        return [{"titulo": titulo, "tipo": tipo, "filas": [
            {"etiqueta": d.etiqueta, "cantidad": cantidades[d.campo], "subtotal": d.valor * cantidades[d.campo]}
            for d in catalogo if d.tipo == tipo
        ]} for tipo, titulo in (("BILLETE", "Billetes"), ("MONEDA", "Monedas"))]


class EvidenciaDepositoCaja(EvidenciaMensual):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    movimiento = models.OneToOneField("pagos.MovimientoCaja", on_delete=models.PROTECT, related_name="evidencia_deposito")
    numero_boleta = models.CharField(max_length=120, null=True, blank=True, unique=True, editable=False)
    referencia_bancaria = models.CharField(max_length=120, blank=True, default="", editable=False)
    fecha_deposito = models.DateField(editable=False)
    monto_depositado = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, editable=False)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha_registro = models.DateTimeField(default=timezone.now, editable=False)
    observaciones = models.TextField(max_length=2000, blank=True)

    class Meta(EvidenciaMensual.Meta):
        abstract = False

    def clean(self):
        self._proteger_evidencia()
        if self.movimiento.tipo_retiro != "DEPOSITO":
            raise ValidationError("La evidencia corresponde a un retiro para depósito bancario.")
        if self._state.adding and (
            not self.numero_boleta or self.monto_depositado is None
            or self.monto_depositado != self.movimiento.monto
        ):
            raise ValidationError("La evidencia requiere boleta y monto iguales al retiro registrado.")


class SolicitudCierreCaja(EvidenciaMensual):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        CANCELADA = "CANCELADA", "Cancelada"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    jornada = models.ForeignKey("pagos.JornadaCaja", on_delete=models.PROTECT, related_name="solicitudes_cierre")
    arqueo = models.ForeignKey("pagos.ArqueoCaja", on_delete=models.PROTECT)
    solicitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cierres_solicitados")
    fecha_solicitud = models.DateTimeField(default=timezone.now, editable=False)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE, editable=False)
    confirmar_incidencias = models.BooleanField(default=False, editable=False)
    resumen_revisado = models.JSONField(default=dict, editable=False)
    corte_huella = models.CharField(max_length=64, editable=False)
    observaciones = models.TextField(max_length=2000, blank=True)
    motivo_fuera_fecha = models.TextField(max_length=2000, blank=True)
    decidido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="cierres_supervisados")
    fecha_decision = models.DateTimeField(null=True, blank=True, editable=False)
    motivo_decision = models.TextField(max_length=2000, blank=True)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        ordering = ("-fecha_solicitud", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("jornada",), condition=Q(estado="PENDIENTE"), name="caja_un_cierre_pendiente"),
            models.CheckConstraint(condition=Q(estado="PENDIENTE", decidido_por__isnull=True, fecha_decision__isnull=True)
                                   | Q(estado__in=("APROBADA", "RECHAZADA", "CANCELADA"), decidido_por__isnull=False, fecha_decision__isnull=False), name="caja_cierre_decision_coherente"),
        ]

    def clean(self):
        self._proteger_evidencia()
        if self.arqueo.jornada_id != self.jornada_id:
            raise ValidationError("El arqueo debe pertenecer a la jornada solicitada.")


class AutorizacionFondoCaja(EvidenciaMensual):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    jornada_anterior = models.ForeignKey("pagos.JornadaCaja", on_delete=models.PROTECT)
    fondo_autorizado = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    motivo = models.TextField(max_length=2000)
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    jornada_apertura = models.OneToOneField("pagos.JornadaCaja", on_delete=models.PROTECT, null=True, blank=True, related_name="autorizacion_fondo")

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        constraints = [models.CheckConstraint(condition=Q(fondo_autorizado__gte=Decimal("0.00")) & ~Q(motivo=""), name="caja_fondo_excepcion_valido")]

    def clean(self):
        self._proteger_evidencia()
        if self.jornada_anterior.estado != "CERRADA":
            raise ValidationError("La excepción requiere una jornada anterior cerrada.")
