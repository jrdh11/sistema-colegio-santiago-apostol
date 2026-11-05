"""Obligaciones históricas, autorización separada y efectivo mensual inmutable."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Round
from django.utils import timezone


MESES = (
    (1, "Enero"), (2, "Febrero"), (3, "Marzo"), (4, "Abril"), (5, "Mayo"),
    (6, "Junio"), (7, "Julio"), (8, "Agosto"), (9, "Septiembre"), (10, "Octubre"),
)


def referencia_mensualidad():
    return f"CSA-M-{uuid.uuid4().hex.upper()}"


class EvidenciaMensualQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Utiliza los servicios autorizados de mensualidades.")

    def delete(self):
        raise ValidationError("La información financiera histórica no puede eliminarse.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("Utiliza los servicios autorizados de mensualidades.")


class EvidenciaMensual(models.Model):
    objects = EvidenciaMensualQuerySet.as_manager()

    class Meta:
        abstract = True
        default_permissions = ()

    def _proteger_evidencia(self):
        if not self._state.adding:
            anterior = type(self).objects.filter(pk=self.pk).values().first()
            if anterior is None or any(
                anterior[campo.attname] != getattr(self, campo.attname)
                for campo in self._meta.concrete_fields
            ):
                raise ValidationError("La información registrada es histórica y de solo lectura.")
        elif self.pk is not None:
            raise ValidationError("El identificador se genera en el servidor.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La información financiera histórica no puede eliminarse.")


ORIGENES_PAGO = (("FAMILIA", "Familia"), ("TERCERO", "Tercero financiador"), ("MIXTO", "Familia y tercero"), ("NO_CLASIFICADO", "Histórico sin clasificación"))

class Mensualidad(EvidenciaMensual):
    beca = models.ForeignKey("pagos.BecaEstudiante", on_delete=models.PROTECT, null=True, blank=True, related_name="mensualidades")
    descuento_beca = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    cobertura_externa = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    beca_snapshot = models.JSONField(default=dict, blank=True)

    @property
    def importe_neto(self):
        return self.importe_historico - self.descuento_beca

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="mensualidades")
    ciclo_escolar = models.ForeignKey("academico.CicloEscolar", on_delete=models.PROTECT, related_name="mensualidades")
    mes = models.PositiveSmallIntegerField(choices=MESES)
    importe_historico = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)
    habilitada = models.BooleanField(default=True)
    suspension_retiro = models.ForeignKey("inscripciones.RetiroInscripcion", on_delete=models.PROTECT, null=True, blank=True, editable=False, related_name="cuotas")
    fecha_vencimiento = models.DateField(null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "mensualidad"
        verbose_name_plural = "mensualidades"
        ordering = ("ciclo_escolar", "inscripcion", "mes")
        constraints = [
            models.UniqueConstraint(fields=("inscripcion", "mes"), name="mensual_inscripcion_mes_unico"),
            models.CheckConstraint(condition=Q(descuento_beca__gte=0, descuento_beca__lte=F("importe_historico"), cobertura_externa__gte=0, cobertura_externa__lte=F("importe_historico")), name="mensual_beca_importes_validos"),
            models.CheckConstraint(condition=Q(descuento_beca=0) | Q(cobertura_externa=0), name="mensual_beca_no_combinada"),
            models.CheckConstraint(condition=Q(mes__gte=1, mes__lte=10), name="mensual_mes_enero_octubre"),
            models.CheckConstraint(condition=Q(importe_historico__gt=0, moneda="GTQ"), name="mensual_importe_moneda_validos"),
        ]

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        if self.beca_id:
            if self.beca.inscripcion_id != self.inscripcion_id or not self.beca_snapshot:
                raise ValidationError("La beca debe conservar su inscripción y autorización histórica.")
            if self._state.adding:
                from .beca_services import valores_beca
                if self.beca.estado not in ("APROBADA", "REGISTRADA") or not self.beca.mes_inicial <= self.mes <= self.beca.mes_final:
                    raise ValidationError("La beca no está aprobada y vigente para esta cuota.")
                valores = valores_beca(self.beca, self.importe_historico)
                if any(getattr(self, campo) != valor for campo, valor in valores.items()):
                    raise ValidationError("Los importes deben coincidir con la beca autorizada.")
        elif self.descuento_beca or self.cobertura_externa or self.beca_snapshot:
            raise ValidationError("Una cobertura requiere beca autorizada.")
        if self.inscripcion_id:
            inscripcion = self.inscripcion
            if inscripcion.estado != inscripcion.Estado.INSCRITO:
                raise ValidationError("Solo se preparan mensualidades de una inscripción formalizada.")
            if self.ciclo_escolar_id != inscripcion.ciclo_escolar_id:
                raise ValidationError("El ciclo no corresponde a la inscripción.")
            if (self.importe_historico, self.moneda) != (inscripcion.costo_mensualidad, inscripcion.moneda):
                raise ValidationError("La mensualidad debe conservar el importe histórico de la inscripción.")

    def __str__(self):
        return f"Mensualidad {self.get_mes_display()} · {self.ciclo_escolar}"


class SolicitudParcialMensualidad(EvidenciaMensual):
    origen_pago = models.CharField(max_length=14, choices=tuple(c for c in ORIGENES_PAGO if c[0] != "MIXTO"), default="NO_CLASIFICADO")

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        UTILIZADA = "UTILIZADA", "Utilizada"
        CADUCADA = "CADUCADA", "Caducada"
        INVALIDADA = "INVALIDADA", "Invalidada"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    mensualidad = models.ForeignKey(Mensualidad, on_delete=models.PROTECT, related_name="solicitudes_parciales")
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    saldo_original = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="parcialidades_solicitadas")
    token_operacion = models.UUIDField(unique=True, editable=False)
    motivo = models.TextField(max_length=2000)
    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE, editable=False)
    resuelto_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="parcialidades_resueltas")
    fecha_resolucion = models.DateTimeField(null=True, blank=True, editable=False)
    vigente_hasta = models.DateTimeField(null=True, blank=True, editable=False)
    observaciones_resolucion = models.TextField(max_length=2000, blank=True)
    fecha_uso = models.DateTimeField(null=True, blank=True, editable=False)
    fecha_cierre = models.DateTimeField(null=True, blank=True, editable=False)
    resultado_cierre = models.CharField(max_length=200, blank=True, editable=False)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "solicitud de mensualidad parcial"
        verbose_name_plural = "solicitudes de mensualidad parcial"
        ordering = ("-fecha_solicitud", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("mensualidad",), condition=Q(estado__in=("PENDIENTE", "APROBADA")), name="mensual_solicitud_vigente_unica"),
            models.CheckConstraint(condition=Q(monto__gt=0, saldo_original__gt=F("monto")), name="mensual_parcial_menor_saldo"),
            models.CheckConstraint(condition=Q(estado__in=("PENDIENTE", "APROBADA", "RECHAZADA", "UTILIZADA", "CADUCADA", "INVALIDADA")), name="mensual_solicitud_estado_valido"),
            models.CheckConstraint(condition=~Q(motivo=""), name="mensual_solicitud_motivo"),
            models.CheckConstraint(condition=Q(resuelto_por__isnull=True) | ~Q(resuelto_por=F("solicitante")), name="mensual_parcial_sin_autoaprobar"),
            models.CheckConstraint(condition=~Q(estado="RECHAZADA") | ~Q(observaciones_resolucion=""), name="mensual_rechazo_motivo"),
            models.CheckConstraint(
                condition=Q(resuelto_por__isnull=True, fecha_resolucion__isnull=True)
                | Q(resuelto_por__isnull=False, fecha_resolucion__isnull=False),
                name="mensual_resolucion_autor_fecha",
            ),
            models.CheckConstraint(
                condition=~Q(estado__in=("APROBADA", "UTILIZADA", "CADUCADA"))
                | Q(resuelto_por__isnull=False, fecha_resolucion__isnull=False, vigente_hasta__isnull=False),
                name="mensual_aprobacion_evidencia",
            ),
            models.CheckConstraint(condition=Q(estado="UTILIZADA", fecha_uso__isnull=False) | (~Q(estado="UTILIZADA") & Q(fecha_uso__isnull=True)), name="mensual_uso_coherente"),
        ]
        indexes = [models.Index(fields=("estado", "fecha_solicitud"), name="mensual_solicitud_fecha_idx")]

    @property
    def caducada(self):
        return bool(self.estado == self.Estado.CADUCADA or (
            self.estado == self.Estado.APROBADA and self.vigente_hasta and self.vigente_hasta <= timezone.now()
        ))

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        self.motivo = (self.motivo or "").strip()
        if not self.motivo:
            raise ValidationError({"motivo": "Justifica el pago parcial solicitado."})
        if self._state.adding and (
            self.estado != self.Estado.PENDIENTE or self.resuelto_por_id
            or self.fecha_resolucion or self.vigente_hasta or self.fecha_uso
            or self.fecha_cierre or self.observaciones_resolucion or self.resultado_cierre
        ):
            raise ValidationError("La nueva solicitud debe quedar pendiente, sin autorización ni cobro.")

    def __str__(self):
        return f"Parcialidad {self.identificador} · {self.get_estado_display()}"


class PagoMensualidad(EvidenciaMensual):
    aporte_familia = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, editable=False)
    aporte_tercero = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, editable=False)

    monto_mora = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"), editable=False)
    cargo_mora = models.ForeignKey("pagos.CargoMora", on_delete=models.PROTECT, null=True, blank=True, related_name="pagos")
    @property
    def monto_principal(self):
        return self.monto - self.monto_mora

    origen_pago = models.CharField(max_length=14, choices=ORIGENES_PAGO, default="NO_CLASIFICADO")
    tercero_financiador = models.CharField(max_length=180, blank=True)

    class Metodo(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"

    class Estado(models.TextChoices):
        CONFIRMADO = "CONFIRMADO", "Confirmado"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    mensualidad = models.ForeignKey(Mensualidad, on_delete=models.PROTECT, related_name="pagos")
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="pagos_mensualidades")
    tarifa = models.ForeignKey("academico.TarifaAcademica", on_delete=models.PROTECT, related_name="pagos_mensualidades")
    autorizacion = models.OneToOneField(SolicitudParcialMensualidad, on_delete=models.PROTECT, null=True, blank=True, related_name="pago")
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    metodo = models.CharField(max_length=8, choices=Metodo.choices, default=Metodo.EFECTIVO, editable=False)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.CONFIRMADO, editable=False)
    fecha_confirmacion = models.DateTimeField(default=timezone.now, editable=False)
    recibido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cobros_mensualidades_recibidos")
    referencia = models.CharField(max_length=38, default=referencia_mensualidad, unique=True, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    observaciones = models.TextField(max_length=1000, blank=True)
    importe_mensualidad = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    total_abonado_anterior = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    saldo_restante = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        verbose_name = "pago de mensualidad"
        verbose_name_plural = "pagos de mensualidades"
        ordering = ("-fecha_confirmacion", "-pk")
        constraints = [
            models.CheckConstraint(condition=(
                Q(aporte_familia__isnull=True, aporte_tercero__isnull=True)
                | Q(aporte_familia__isnull=False, aporte_tercero__isnull=False,
                    aporte_familia__gte=0, aporte_tercero__gte=0,
                    monto=Round(F("aporte_familia")+F("aporte_tercero"), precision=2), saldo_restante=0,
                    autorizacion__isnull=True)
            ), name="mensual_aportes_liquidacion"),
            models.CheckConstraint(condition=Q(monto__gt=0), name="mensual_pago_positivo"),
            models.CheckConstraint(condition=Q(monto_mora__gte=0,monto_mora__lte=F("monto")),name="mensual_pago_desglose_valido"),
            models.CheckConstraint(condition=Q(monto_mora=0)|Q(cargo_mora__isnull=False),name="mensual_mora_cargo_obligatorio"),
            models.CheckConstraint(condition=Q(metodo="EFECTIVO", estado="CONFIRMADO", moneda="GTQ"), name="mensual_pago_tipo_confirmado"),
            models.CheckConstraint(condition=Q(importe_mensualidad__gt=0, total_abonado_anterior__gte=0, saldo_restante__gte=0), name="mensual_pago_importes_validos"),
            models.CheckConstraint(condition=Q(importe_mensualidad=Round(F("total_abonado_anterior") + F("monto") - F("monto_mora") + F("saldo_restante"), precision=2)), name="mensual_pago_evidencia_balance"),
            models.CheckConstraint(condition=Q(saldo_restante=0) | Q(monto=F("monto_mora")) | Q(autorizacion__isnull=False), name="mensual_pago_parcial_autorizado"),
        ]
        indexes = [models.Index(fields=("mensualidad", "fecha_confirmacion"), name="mensual_pago_fecha_idx")]

    def clean(self):
        super().clean()
        self._proteger_evidencia()
        self.observaciones = (self.observaciones or "").strip()
        if self.mensualidad_id:
            cuenta = self.mensualidad
            if self.monto_mora and (not self.cargo_mora_id or self.cargo_mora.mensualidad_id != cuenta.pk):
                raise ValidationError("La mora requiere cargo de la misma cuota y responsabilidad definida.")
            if self.origen_pago in ("TERCERO", "MIXTO") and not self.tercero_financiador.strip():
                raise ValidationError("Identifica al financiador del pago.")
            if self.origen_pago not in ("TERCERO", "MIXTO") and self.tercero_financiador:
                raise ValidationError("La fuente del pago no corresponde al tercero.")
            if self.aporte_familia is not None:
                if (self.origen_pago == "FAMILIA" and self.aporte_tercero != 0
                    or self.origen_pago == "TERCERO" and self.aporte_familia != 0
                    or self.origen_pago == "MIXTO" and min(self.aporte_familia, self.aporte_tercero) <= 0):
                    raise ValidationError("El desglose no coincide con el origen del efectivo.")
            if self.inscripcion_id != cuenta.inscripcion_id or self.importe_mensualidad != cuenta.importe_neto or self.moneda != cuenta.moneda:
                raise ValidationError("El pago debe conservar la obligación mensual histórica.")
            if self.tarifa_id != cuenta.inscripcion.tarifa_id:
                raise ValidationError("La tarifa no corresponde a la inscripción histórica.")

    def __str__(self):
        return self.referencia


class NotificacionMensualidad(models.Model):
    class Tipo(models.TextChoices):
        SOLICITUD = "SOLICITUD", "Solicitud de parcialidad"
        RESOLUCION = "RESOLUCION", "Resolución de parcialidad"

    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="notificaciones_mensualidades")
    solicitud = models.ForeignKey(SolicitudParcialMensualidad, on_delete=models.PROTECT, related_name="notificaciones")
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    mensaje = models.CharField(max_length=160)
    fecha = models.DateTimeField(auto_now_add=True)
    leida = models.BooleanField(default=False)

    class Meta:
        default_permissions = ()
        verbose_name = "notificación de mensualidad"
        verbose_name_plural = "notificaciones de mensualidades"
        ordering = ("-fecha", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("destinatario", "solicitud", "tipo"), name="mensual_notificacion_unica"),
            models.CheckConstraint(condition=Q(tipo__in=("SOLICITUD", "RESOLUCION")), name="mensual_notificacion_tipo_valido"),
        ]
        indexes = [models.Index(fields=("destinatario", "leida", "fecha"), name="mensual_notif_usuario_idx")]

    def __str__(self):
        return self.get_tipo_display()
