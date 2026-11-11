"""Caja compartida: entradas físicas, conteos y cierres históricos inmutables."""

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

from .mensual_models import EvidenciaMensual
from .denominaciones import (
    DENOMINACIONES, MAX_CANTIDAD, POR_TIPO_VALOR, POR_TIPO_VALOR_HISTORICO,
    catalogo_registrado_por_pares, catalogo_registrado_por_campos,
    normalizar_desglose, total_desglose, totales_desglose,
)


NOMBRE_CAJA_GENERAL = "Caja General — Colegio Santiago Apóstol"

_REGISTRO_DESGLOSE = ContextVar("registro_desglose_arqueo", default=None)


@contextmanager
def _registro_desglose(cantidades):
    """Frontera privada de alta: el servicio confirma cabecera y trece detalles."""
    if not connection.in_atomic_block or _REGISTRO_DESGLOSE.get() is not None:
        raise ValidationError("El conteo detallado requiere su transacción autorizada.")
    registro = {"cantidades": normalizar_desglose(cantidades), "arqueo": None}
    token = _REGISTRO_DESGLOSE.set(registro)
    try:
        yield
        if registro["arqueo"] is None:
            raise ValidationError("No se registró la evidencia del conteo.")
        registro["arqueo"].validar_desglose(exigir=True)
    finally:
        _REGISTRO_DESGLOSE.reset(token)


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

    @property
    def cierre_autonomo(self):
        return self.resumen_cierre.get("modalidad_cierre") == "AUTONOMO"


class MovimientoCaja(EvidenciaMensual):
    class TipoRetiro(models.TextChoices):
        DEPOSITO = "DEPOSITO", "Depósito bancario"
        PROVEEDOR = "PROVEEDOR", "Pago a proveedor"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    referencia = models.CharField(max_length=38, default=referencia_movimiento_caja, unique=True, editable=False)
    jornada = models.ForeignKey(JornadaCaja, on_delete=models.PROTECT, related_name="movimientos")
    pago_inscripcion = models.OneToOneField("pagos.PagoInscripcion", on_delete=models.PROTECT, null=True, blank=True, related_name="movimiento_caja")
    pago_evento = models.OneToOneField("pagos.PagoEvento", on_delete=models.PROTECT, null=True, blank=True, related_name="movimiento_caja")
    pago_mensualidad = models.OneToOneField("pagos.PagoMensualidad", on_delete=models.PROTECT, null=True, blank=True, related_name="movimiento_caja")
    tipo_retiro = models.CharField(max_length=9, choices=TipoRetiro.choices, blank=True, default="", editable=False)
    token_retiro = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    destinatario_retiro = models.CharField(max_length=200, blank=True, editable=False)
    referencia_retiro = models.CharField(max_length=120, blank=True, editable=False)
    motivo_retiro = models.TextField(max_length=2000, blank=True, editable=False)
    observaciones_retiro = models.TextField(max_length=2000, blank=True, editable=False)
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
            models.CheckConstraint(condition=(Q(pago_inscripcion__isnull=False, pago_mensualidad__isnull=True, pago_evento__isnull=True, tipo_retiro="", token_retiro__isnull=True) | Q(pago_inscripcion__isnull=True, pago_mensualidad__isnull=False, pago_evento__isnull=True, tipo_retiro="", token_retiro__isnull=True) | Q(pago_inscripcion__isnull=True, pago_mensualidad__isnull=True, pago_evento__isnull=False, tipo_retiro="", token_retiro__isnull=True) | (Q(pago_inscripcion__isnull=True, pago_mensualidad__isnull=True, pago_evento__isnull=True, tipo_retiro__in=("DEPOSITO", "PROVEEDOR"), token_retiro__isnull=False) & ~Q(destinatario_retiro="") & ~Q(motivo_retiro=""))), name="caja_movimiento_original_xor"),
            models.CheckConstraint(condition=Q(monto__gt=0, moneda="GTQ"), name="caja_movimiento_positivo_gtq"),
        ]
        indexes = [models.Index(fields=("jornada", "recibido_por", "fecha"), name="caja_mov_jornada_receptor_idx")]

    @property
    def tipo_pago(self):
        if self.tipo_retiro:
            return self.tipo_retiro
        return "INSCRIPCION" if self.pago_inscripcion_id else ("EVENTO" if self.pago_evento_id else "MENSUALIDAD")

    @property
    def pago_original(self):
        return self.pago_inscripcion if self.pago_inscripcion_id else (self.pago_evento if self.pago_evento_id else (self.pago_mensualidad if self.pago_mensualidad_id else None))

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        if self.tipo_retiro:
            if self._state.adding and self.tipo_retiro == self.TipoRetiro.PROVEEDOR:
                raise ValidationError("Los nuevos retiros solo pueden destinarse a depósito bancario.")
            if (self.tipo_retiro not in self.TipoRetiro.values or not self.token_retiro
                    or any((self.pago_inscripcion_id, self.pago_mensualidad_id, self.pago_evento_id))
                    or not self.destinatario_retiro.strip() or not self.motivo_retiro.strip()):
                raise ValidationError("El retiro requiere tipo, destinatario, motivo y un token único.")
            if self._state.adding and self.jornada.estado != JornadaCaja.Estado.ABIERTA:
                raise ValidationError("El retiro requiere una jornada abierta.")
            return
        if sum(bool(x) for x in (self.pago_inscripcion_id,self.pago_mensualidad_id,self.pago_evento_id)) != 1 or self.token_retiro:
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
    retiros_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"), editable=False)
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
            models.CheckConstraint(condition=Q(version__gte=1, total_contado__gte=0, fondo_inicial__gte=0, ingresos_brutos__gte=0, retiros_total__gte=0, importe_reversiones__gte=0, neto_academico__gte=0, por_conciliar__gte=0, efectivo_esperado__gte=0), name="caja_arqueo_importes_validos"),
            models.CheckConstraint(condition=Q(efectivo_esperado=Round(F("fondo_inicial") + F("ingresos_brutos") - F("retiros_total"), precision=2)), name="caja_arqueo_fisico_bruto"),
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
        if self._state.adding:
            registro = _REGISTRO_DESGLOSE.get()
            if registro is None or registro["arqueo"] not in (None, self):
                raise ValidationError("Registra el conteo por denominaciones mediante el servicio de arqueo.")
            if self.total_contado != total_desglose(registro["cantidades"]):
                raise ValidationError("El total contado debe coincidir con sus denominaciones.")
            registro["arqueo"] = self

    def validar_desglose(self, *, exigir=False):
        detalles = list(self.denominaciones.all())
        if not detalles and not exigir:
            return None  # Evidencia anterior a CSA-05.4.1, sin cantidades inventadas.
        pares = {(detalle.tipo, detalle.denominacion) for detalle in detalles}
        catalogo = catalogo_registrado_por_pares(pares)
        if len(detalles) != len(catalogo):
            raise ValidationError("El desglose histórico del conteo está incompleto.")
        indice = {(d.tipo, d.valor): d for d in catalogo}
        cantidades = {
            indice[(detalle.tipo, detalle.denominacion)].campo: detalle.cantidad
            for detalle in detalles
        }
        cantidades = normalizar_desglose(cantidades, catalogo=catalogo)
        if self.total_contado != total_desglose(cantidades, catalogo=catalogo):
            raise ValidationError("El total contado no coincide con su desglose histórico.")
        return cantidades

    @property
    def tiene_desglose(self):
        return bool(self.denominaciones.all())

    @property
    def grupos_denominaciones(self):
        cantidades = self.validar_desglose()
        if cantidades is None:
            return []
        catalogo = catalogo_registrado_por_campos(cantidades)
        return [{
            "titulo": titulo, "tipo": tipo,
            "filas": [{
                "etiqueta": denominacion.etiqueta, "centavos": denominacion.centavos,
                "tipo": tipo, "denominacion": denominacion.valor,
                "cantidad": cantidades[denominacion.campo],
                "subtotal": denominacion.valor * cantidades[denominacion.campo],
            } for denominacion in catalogo if denominacion.tipo == tipo],
        } for tipo, titulo in (("BILLETE", "Billetes"), ("MONEDA", "Monedas"))]

    @property
    def totales_denominaciones(self):
        cantidades = self.validar_desglose()
        return ({**totales_desglose(cantidades, catalogo=catalogo_registrado_por_campos(cantidades)), "diferencia": self.diferencia}
                if cantidades is not None else None)

    def __str__(self):
        return f"Arqueo {self.version} · {self.jornada}"


class DetalleDenominacionArqueo(EvidenciaMensual):
    class Tipo(models.TextChoices):
        BILLETE = "BILLETE", "Billete"
        MONEDA = "MONEDA", "Moneda"

    arqueo = models.ForeignKey(ArqueoCaja, on_delete=models.PROTECT, related_name="denominaciones")
    tipo = models.CharField(max_length=7, choices=Tipo.choices, editable=False)
    denominacion = models.DecimalField(max_digits=5, decimal_places=2, editable=False)
    cantidad = models.PositiveIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(MAX_CANTIDAD)], editable=False,
    )

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "detalle de denominación de arqueo"
        verbose_name_plural = "detalles de denominaciones de arqueo"
        ordering = ("tipo", "-denominacion")
        constraints = [
            models.UniqueConstraint(fields=("arqueo", "tipo", "denominacion"), name="arqueo_denominacion_unica"),
            models.CheckConstraint(
                condition=Q(cantidad__gte=0, cantidad__lte=MAX_CANTIDAD, cantidad=Round(F("cantidad"), precision=0)),
                name="arqueo_cantidad_entera_valida",
            ),
            models.CheckConstraint(
                condition=Q(tipo="BILLETE", denominacion__in=(Decimal("200.00"), Decimal("100.00"), Decimal("50.00"), Decimal("20.00"), Decimal("10.00"), Decimal("5.00"), Decimal("1.00")))
                | Q(tipo="MONEDA", denominacion__in=(Decimal("1.00"), Decimal("0.50"), Decimal("0.25"), Decimal("0.10"), Decimal("0.05"), Decimal("0.01"))),
                name="arqueo_tipo_denominacion_valida",
            ),
        ]

    @property
    def subtotal(self):
        return self.denominacion * self.cantidad

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        denominacion = (POR_TIPO_VALOR if self._state.adding else POR_TIPO_VALOR_HISTORICO).get((self.tipo, self.denominacion))
        if denominacion is None:
            raise ValidationError("La denominación no está permitida para ese tipo de efectivo.")
        if self._state.adding:
            registro = _REGISTRO_DESGLOSE.get()
            if registro is None or registro["arqueo"] is None or registro["arqueo"].pk != self.arqueo_id:
                raise ValidationError("El detalle solo se registra junto al nuevo arqueo autorizado.")
            if self.cantidad != registro["cantidades"][denominacion.campo]:
                raise ValidationError("La cantidad no coincide con el conteo validado.")

    def __str__(self):
        return f"{self.get_tipo_display()} Q{self.denominacion:.2f} × {self.cantidad}"
