"""Cortes, controles y custodia: evidencia separada del arqueo de cierre."""

import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import connection, models
from django.db.models import F, Q
from django.db.models.functions import Round
from django.utils import timezone

from .denominaciones import (
    DENOMINACIONES, MAX_CANTIDAD, POR_TIPO_VALOR, POR_TIPO_VALOR_HISTORICO,
    catalogo_registrado_por_pares, catalogo_registrado_por_campos,
    normalizar_desglose, total_desglose, totales_desglose,
)
from .mensual_models import EvidenciaMensual


_ALTA_CUSTODIA = ContextVar("alta_evidencia_custodia", default=False)
_DETALLE_CONTEO = ContextVar("alta_detalle_conteo_caja", default=None)


@contextmanager
def _alta_custodia():
    if not connection.in_atomic_block:
        raise ValidationError("La evidencia de custodia requiere su transacción autorizada.")
    token = _ALTA_CUSTODIA.set(True)
    try:
        yield
    finally:
        _ALTA_CUSTODIA.reset(token)


@contextmanager
def _detalle_conteo(operacion, cantidades):
    if not connection.in_atomic_block or _DETALLE_CONTEO.get() is not None:
        raise ValidationError("El conteo debe confirmarse junto con su desglose.")
    token = _DETALLE_CONTEO.set((operacion.pk, cantidades))
    try:
        yield
        operacion.validar_desglose(exigir=True)
    finally:
        _DETALLE_CONTEO.reset(token)


class EvidenciaCustodia(EvidenciaMensual):
    class Meta(EvidenciaMensual.Meta):
        abstract = True

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        if self._state.adding and not _ALTA_CUSTODIA.get():
            raise ValidationError("Utiliza el procedimiento institucional de control y custodia.")


class OperacionConteoCaja(EvidenciaCustodia):
    class Tipo(models.TextChoices):
        CONTROL = "CONTROL", "Control intermedio"
        ENTREGA = "ENTREGA", "Entrega de custodia"

    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Conteo en curso"
        PENDIENTE = "PENDIENTE", "Pendiente de recepción"
        CONFIRMADA = "CONFIRMADA", "Confirmada"
        CANCELADA = "CANCELADA", "Cancelada"
        CADUCADA = "CADUCADA", "Caducada"
        INVALIDADA = "INVALIDADA", "Corte desactualizado"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    jornada = models.ForeignKey("pagos.JornadaCaja", on_delete=models.PROTECT, related_name="operaciones_conteo")
    tipo = models.CharField(max_length=7, choices=Tipo.choices, editable=False)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR, editable=False)
    iniciado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="controles_entregas_iniciados")
    receptor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="entregas_caja_recibidas")
    fecha_inicio = models.DateTimeField(default=timezone.now, editable=False)
    vence_en = models.DateTimeField(null=True, blank=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    corte = models.JSONField(default=dict, editable=False)
    corte_huella = models.CharField(max_length=64, editable=False)
    fondo_inicial = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    ingresos_brutos = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    retiros_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"), editable=False)
    efectivo_esperado = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    total_contado = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, editable=False)
    diferencia = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, editable=False)
    observaciones = models.TextField(max_length=2000, blank=True)
    fecha_salida = models.DateTimeField(null=True, blank=True, editable=False)
    fecha_recepcion = models.DateTimeField(null=True, blank=True, editable=False)
    huella_sesion_salida = models.CharField(max_length=64, blank=True, editable=False)
    huella_sesion_recepcion = models.CharField(max_length=64, blank=True, editable=False)
    separados_en_salida = models.BooleanField(default=False, editable=False)
    cerrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="operaciones_conteo_cerradas")
    fecha_cierre = models.DateTimeField(null=True, blank=True, editable=False)
    motivo_cierre = models.TextField(max_length=2000, blank=True)

    class Meta(EvidenciaCustodia.Meta):
        abstract = False
        ordering = ("-fecha_inicio", "-pk")
        verbose_name = "control o entrega de caja"
        verbose_name_plural = "controles y entregas de caja"
        constraints = [
            models.UniqueConstraint(fields=("jornada",), condition=Q(tipo="ENTREGA", estado__in=("BORRADOR", "PENDIENTE")), name="custodia_una_entrega_pendiente"),
            models.CheckConstraint(condition=Q(tipo__in=("CONTROL", "ENTREGA"), estado__in=("BORRADOR", "PENDIENTE", "CONFIRMADA", "CANCELADA", "CADUCADA", "INVALIDADA")), name="custodia_tipo_estado_validos"),
            models.CheckConstraint(condition=Q(tipo="CONTROL", receptor__isnull=True, vence_en__isnull=True) | (Q(tipo="ENTREGA", receptor__isnull=False, vence_en__isnull=False) & ~Q(iniciado_por=F("receptor"))), name="custodia_receptor_distinto"),
            models.CheckConstraint(condition=Q(fondo_inicial__gte=0, ingresos_brutos__gte=0, retiros_total__gte=0, efectivo_esperado__gte=0, efectivo_esperado=Round(F("fondo_inicial") + F("ingresos_brutos") - F("retiros_total"), precision=2)), name="custodia_corte_importes_validos"),
            models.CheckConstraint(condition=Q(total_contado__isnull=True, diferencia__isnull=True, fecha_salida__isnull=True) | Q(total_contado__gte=0, diferencia=Round(F("total_contado") - F("efectivo_esperado"), precision=2), fecha_salida__isnull=False), name="custodia_conteo_coherente"),
            models.CheckConstraint(condition=Q(diferencia__isnull=True) | Q(diferencia=0) | ~Q(observaciones=""), name="custodia_diferencia_motivo"),
            models.CheckConstraint(condition=~Q(estado="CONFIRMADA") | (Q(tipo="CONTROL", fecha_salida__isnull=False) | (Q(tipo="ENTREGA", fecha_salida__isnull=False, fecha_recepcion__isnull=False) & ~Q(huella_sesion_salida="") & ~Q(huella_sesion_recepcion="") & ~Q(huella_sesion_salida=F("huella_sesion_recepcion")))), name="custodia_confirmacion_evidencia"),
        ]
        indexes = [models.Index(fields=("jornada", "tipo", "estado"), name="custodia_jornada_tipo_idx")]

    def clean(self):
        super().clean()
        if self._state.adding and (self.estado != self.Estado.BORRADOR or self.total_contado is not None or self.fecha_salida is not None or self.fecha_recepcion is not None):
            raise ValidationError("La operación comienza con un corte pendiente de conteo.")

    @property
    def reserva_vigente(self):
        return bool(self.tipo == self.Tipo.ENTREGA and self.estado in (self.Estado.BORRADOR, self.Estado.PENDIENTE) and self.vence_en and self.vence_en > timezone.now())

    @property
    def control_sorpresivo(self):
        return self.tipo == self.Tipo.CONTROL and self.corte.get("finalidad") == "SORPRESIVO"

    @property
    def estado_efectivo(self):
        if self.tipo == self.Tipo.ENTREGA and self.estado in (self.Estado.BORRADOR, self.Estado.PENDIENTE) and self.vence_en and self.vence_en <= timezone.now():
            return self.Estado.CADUCADA
        return self.estado

    def validar_desglose(self, *, exigir=False):
        detalles = list(self.denominaciones.all())
        if not detalles and not exigir:
            return None
        catalogo = catalogo_registrado_por_pares((d.tipo, d.denominacion) for d in detalles)
        if len(detalles) != len(catalogo):
            raise ValidationError("El desglose histórico del conteo está incompleto.")
        indice = {(d.tipo, d.valor): d for d in catalogo}
        cantidades = normalizar_desglose({indice[(d.tipo, d.denominacion)].campo: d.cantidad for d in detalles}, catalogo=catalogo)
        if total_desglose(cantidades, catalogo=catalogo) != self.total_contado:
            raise ValidationError("El total contado no coincide con su desglose histórico.")
        return cantidades

    @property
    def grupos_denominaciones(self):
        cantidades = self.validar_desglose()
        if cantidades is None:
            return []
        catalogo = catalogo_registrado_por_campos(cantidades)
        return [{"titulo": titulo, "tipo": tipo, "filas": [{"etiqueta": d.etiqueta, "centavos": d.centavos, "tipo": tipo, "denominacion": d.valor, "cantidad": cantidades[d.campo], "subtotal": d.valor * cantidades[d.campo]} for d in catalogo if d.tipo == tipo]} for tipo, titulo in (("BILLETE", "Billetes"), ("MONEDA", "Monedas"))]

    @property
    def totales_denominaciones(self):
        cantidades = self.validar_desglose()
        return {**totales_desglose(cantidades, catalogo=catalogo_registrado_por_campos(cantidades)), "diferencia": self.diferencia} if cantidades is not None else None

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.identificador}"


class DetalleDenominacionConteo(EvidenciaCustodia):
    operacion = models.ForeignKey(OperacionConteoCaja, on_delete=models.PROTECT, related_name="denominaciones")
    tipo = models.CharField(max_length=7, choices=(("BILLETE", "Billete"), ("MONEDA", "Moneda")), editable=False)
    denominacion = models.DecimalField(max_digits=5, decimal_places=2, editable=False)
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(0), MaxValueValidator(MAX_CANTIDAD)], editable=False)

    class Meta(EvidenciaCustodia.Meta):
        abstract = False
        ordering = ("tipo", "-denominacion")
        constraints = [
            models.UniqueConstraint(fields=("operacion", "tipo", "denominacion"), name="custodia_denominacion_unica"),
            models.CheckConstraint(condition=Q(cantidad__gte=0, cantidad__lte=MAX_CANTIDAD, cantidad=Round(F("cantidad"), precision=0)), name="custodia_cantidad_entera"),
            models.CheckConstraint(condition=Q(tipo="BILLETE", denominacion__in=(Decimal("200"), Decimal("100"), Decimal("50"), Decimal("20"), Decimal("10"), Decimal("5"), Decimal("1"))) | Q(tipo="MONEDA", denominacion__in=(Decimal("1"), Decimal(".50"), Decimal(".25"), Decimal(".10"), Decimal(".05"), Decimal(".01"))), name="custodia_denominacion_valida"),
        ]

    def clean(self):
        super().clean()
        registro = _DETALLE_CONTEO.get()
        denominacion = (POR_TIPO_VALOR if self._state.adding else POR_TIPO_VALOR_HISTORICO).get((self.tipo, self.denominacion))
        if self._state.adding and (registro is None or registro[0] != self.operacion_id or denominacion is None or self.cantidad != registro[1][denominacion.campo]):
            raise ValidationError("El detalle solo se registra con el conteo autorizado.")

    @property
    def subtotal(self):
        return self.denominacion * self.cantidad


class HistorialOperacionCaja(EvidenciaCustodia):
    operacion = models.ForeignKey(OperacionConteoCaja, on_delete=models.PROTECT, related_name="historial")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="historial_operaciones_custodia")
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    estado_anterior = models.CharField(max_length=10, blank=True, editable=False)
    estado_nuevo = models.CharField(max_length=10, choices=OperacionConteoCaja.Estado.choices, editable=False)
    motivo = models.TextField(max_length=2000, blank=True)
    token_operacion = models.UUIDField(unique=True, editable=False)

    class Meta(EvidenciaCustodia.Meta):
        abstract = False
        ordering = ("fecha", "pk")


class EventoCustodiaCaja(EvidenciaCustodia):
    class Tipo(models.TextChoices):
        INICIALIZACION = "INICIALIZACION", "Inicialización autorizada"
        ENTREGA = "ENTREGA", "Entrega confirmada"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    jornada = models.ForeignKey("pagos.JornadaCaja", on_delete=models.PROTECT, related_name="custodia_eventos")
    tipo = models.CharField(max_length=14, choices=Tipo.choices, editable=False)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="custodias_caja_recibidas")
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="custodias_caja_registradas")
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    operacion = models.OneToOneField(OperacionConteoCaja, on_delete=models.PROTECT, null=True, blank=True, related_name="evento_custodia")
    conciliacion = models.OneToOneField("ConciliacionEntregaCaja", on_delete=models.PROTECT, null=True, blank=True, related_name="aceptacion")
    anterior = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="siguiente")
    motivo = models.TextField(max_length=2000, blank=True)
    token_operacion = models.UUIDField(unique=True, editable=False)

    class Meta(EvidenciaCustodia.Meta):
        abstract = False
        ordering = ("-pk",)
        constraints = [
            models.UniqueConstraint(fields=("jornada",), condition=Q(tipo="INICIALIZACION"), name="custodia_inicial_unica"),
            models.CheckConstraint(condition=(Q(tipo="INICIALIZACION", operacion__isnull=True, anterior__isnull=True) & ~Q(motivo="")) | Q(tipo="ENTREGA", operacion__isnull=False, anterior__isnull=False), name="custodia_evento_coherente"),
        ]

    def clean(self):
        super().clean()
        if self.tipo == self.Tipo.ENTREGA and self.operacion_id and (self.operacion.estado != OperacionConteoCaja.Estado.CONFIRMADA or self.operacion.receptor_id != self.responsable_id or self.operacion.jornada_id != self.jornada_id):
            raise ValidationError("La nueva custodia requiere una entrega confirmada de la misma jornada.")
        if self.conciliacion_id and (self.tipo != self.Tipo.ENTREGA or self.conciliacion.operacion_id != self.operacion_id):
            raise ValidationError("La conciliación debe corresponder a esta entrega.")


class ConciliacionEntregaCaja(EvidenciaCustodia):
    """Propuesta inmutable del emisor; su aceptación queda en el evento bilateral."""
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    operacion = models.ForeignKey(OperacionConteoCaja, on_delete=models.PROTECT, related_name="conciliaciones")
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="conciliaciones_entrega")
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    corte = models.JSONField(editable=False)
    corte_huella = models.CharField(max_length=64, editable=False)
    movimientos_posteriores = models.JSONField(editable=False)
    cantidades = models.JSONField(editable=False)
    total_posterior = models.DecimalField(max_digits=14, decimal_places=2, editable=False)
    separados = models.BooleanField(default=False, editable=False)
    motivo = models.TextField(max_length=2000)
    huella_sesion = models.CharField(max_length=64, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)

    class Meta(EvidenciaCustodia.Meta):
        abstract = False
        ordering = ("-pk",)
        constraints = [models.CheckConstraint(condition=Q(total_posterior__gt=0, separados=True) & ~Q(motivo="") & ~Q(huella_sesion=""), name="custodia_conciliacion_evidencia")]

    def clean(self):
        super().clean()
        if self.operacion.tipo != "ENTREGA" or self.operacion.estado != "PENDIENTE" or self.operacion.iniciado_por_id != self.registrado_por_id:
            raise ValidationError("La conciliación requiere el conteo previo y al emisor autorizado.")
        catalogo = DENOMINACIONES if self._state.adding else catalogo_registrado_por_campos(self.cantidades)
        if total_desglose(self.cantidades, catalogo=catalogo) != self.total_posterior or not self.movimientos_posteriores:
            raise ValidationError("Cuenta exactamente los ingresos posteriores que permanecieron separados.")

    @property
    def total_transferencia(self):
        return self.operacion.total_contado + self.total_posterior

    @property
    def esperado_transferencia(self):
        return self.operacion.efectivo_esperado + self.total_posterior

    @property
    def grupos_denominaciones(self):
        catalogo = catalogo_registrado_por_campos(self.cantidades)
        cantidades = normalizar_desglose(self.cantidades, catalogo=catalogo)
        return [{"titulo": titulo, "tipo": tipo, "filas": [{"etiqueta": d.etiqueta, "tipo": tipo, "denominacion": d.valor, "cantidad": cantidades[d.campo], "subtotal": d.valor * cantidades[d.campo]} for d in catalogo if d.tipo == tipo]} for tipo, titulo in (("BILLETE", "Billetes"), ("MONEDA", "Monedas"))]
