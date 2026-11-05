"""Solicitudes y evidencia autorizada de becas por inscripción, sin dinero ficticio."""
import uuid
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, F
from .mensual_models import EvidenciaMensual, MESES

class BecaEstudiante(EvidenciaMensual):
    class Tipo(models.TextChoices):
        INTERNA = "INTERNA", "Interna: descuento institucional"
        EXTERNA = "EXTERNA", "Beca externa"
    class Estado(models.TextChoices):
        REGISTRADA = "REGISTRADA", "Beca externa registrada"
        SOLICITADA = "SOLICITADA", "Solicitada"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        FINALIZADA = "FINALIZADA", "Finalizada"
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="becas")
    tipo = models.CharField(max_length=7, choices=Tipo.choices)
    porcentaje = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    monto_fijo = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    mes_inicial = models.PositiveSmallIntegerField(choices=MESES)
    mes_final = models.PositiveSmallIntegerField(choices=MESES)
    tercero_financiador = models.CharField(max_length=180, blank=True)
    motivo = models.TextField(max_length=2000)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.SOLICITADA)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="becas_solicitadas")
    aprobado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="becas_aprobadas")
    fecha_registro = models.DateTimeField(auto_now_add=True)
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    fecha_finalizacion = models.DateTimeField(null=True, blank=True)
    token_operacion = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta(EvidenciaMensual.Meta):
        abstract = False
        ordering = ("-fecha_registro", "-pk")
        constraints = [
            models.CheckConstraint(condition=~Q(estado="REGISTRADA") | Q(tipo="EXTERNA"), name="beca_registro_solo_externo"),
            models.CheckConstraint(condition=Q(mes_inicial__gte=1, mes_final__lte=10, mes_final__gte=F("mes_inicial")), name="beca_meses_validos"),
            models.CheckConstraint(condition=(
                Q(porcentaje__isnull=False, porcentaje__gt=0, porcentaje__lte=100, monto_fijo__isnull=True)
                | Q(porcentaje__isnull=True, monto_fijo__isnull=False, monto_fijo__gt=0)
                | Q(tipo="EXTERNA", porcentaje__isnull=True, monto_fijo__isnull=True)
            ), name="beca_cobertura_valida"),
            models.CheckConstraint(condition=~Q(aprobado_por=F("registrado_por")), name="beca_autoridad_separada"),
            models.CheckConstraint(condition=~Q(estado="APROBADA") | Q(aprobado_por__isnull=False, fecha_aprobacion__isnull=False), name="beca_aprobacion_evidencia"),
        ]
    @property
    def estudiante(self):
        return self.inscripcion.estudiante
    @property
    def ciclo_escolar(self):
        return self.inscripcion.ciclo_escolar
    def clean(self):
        super().clean()
        self._proteger_evidencia()
        sin_cobertura = self.porcentaje is None and self.monto_fijo is None
        if (self.porcentaje is not None and self.monto_fijo is not None) or (sin_cobertura and self.tipo != self.Tipo.EXTERNA):
            raise ValidationError("Indica exclusivamente porcentaje o monto fijo.")
        if self.porcentaje is not None and not Decimal("0") < self.porcentaje <= Decimal("100"):
            raise ValidationError("El porcentaje debe ser mayor que cero y hasta 100.")
        if self.monto_fijo is not None and self.monto_fijo <= 0:
            raise ValidationError("La cobertura fija debe ser positiva.")
        if self.tipo == self.Tipo.EXTERNA and not sin_cobertura and not self.tercero_financiador.strip():
            raise ValidationError("Identifica al tercero financiador de una cobertura histórica.")
        if self.tipo == self.Tipo.INTERNA and self.tercero_financiador:
            raise ValidationError("Una beca interna no registra un tercero financiador.")
        if self.tipo == self.Tipo.INTERNA and not self.motivo.strip():
            raise ValidationError("Indica el motivo de la solicitud.")
        if self.inscripcion_id and self.porcentaje is not None:
            from decimal import ROUND_HALF_UP
            if (self.inscripcion.costo_mensualidad * self.porcentaje / 100).quantize(Decimal(".01"), rounding=ROUND_HALF_UP) <= 0:
                raise ValidationError("La cobertura debe representar al menos un centavo.")
        if self.inscripcion_id and self.monto_fijo is not None and self.monto_fijo > self.inscripcion.costo_mensualidad:
            raise ValidationError("La cobertura no puede superar la mensualidad oficial.")

class HistorialBeca(EvidenciaMensual):
    beca = models.ForeignKey(BecaEstudiante, on_delete=models.PROTECT, related_name="historial")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)
    accion = models.CharField(max_length=20)
    motivo = models.TextField(max_length=2000)
    mensualidad = models.OneToOneField("pagos.Mensualidad", on_delete=models.PROTECT, null=True, blank=True, related_name="aplicacion_beca")
    evidencia = models.JSONField(default=dict, blank=True)
    class Meta(EvidenciaMensual.Meta):
        abstract = False
        ordering = ("fecha", "pk")
    def clean(self):
        super().clean()
        self._proteger_evidencia()
