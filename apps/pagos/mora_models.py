"""Calendario versionado y cargo único, separados de la tarifa y del efectivo."""
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q
from .mensual_models import EvidenciaMensual

class ConfiguracionMora(EvidenciaMensual):
    ciclo = models.ForeignKey("academico.CicloEscolar", on_delete=models.PROTECT, related_name="configuraciones_mora")
    version = models.PositiveIntegerField()
    habilitada = models.BooleanField(default=False)
    inicio_vigencia = models.DateTimeField(null=True, blank=True)
    inhabiles = models.JSONField(default=list, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)
    motivo = models.TextField(max_length=2000)
    class Meta(EvidenciaMensual.Meta):
        abstract = False
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(fields=("ciclo","version"),name="mora_config_version_unica"),
            models.CheckConstraint(condition=Q(habilitada=False)|Q(inicio_vigencia__isnull=False),name="mora_activacion_fechada"),
        ]
    def clean(self):
        super().clean()
        self._proteger_evidencia()

class ExcepcionMora(EvidenciaMensual):
    mensualidad = models.OneToOneField("pagos.Mensualidad", on_delete=models.PROTECT, related_name="excepcion_mora")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)
    motivo = models.TextField(max_length=2000)
    class Meta(EvidenciaMensual.Meta):
        abstract = False
    def clean(self):
        super().clean()
        self._proteger_evidencia()

class CargoMora(EvidenciaMensual):
    mensualidad = models.OneToOneField("pagos.Mensualidad",on_delete=models.PROTECT,related_name="cargo_mora")
    configuracion = models.ForeignKey(ConfiguracionMora,on_delete=models.PROTECT,related_name="cargos")
    importe = models.DecimalField(max_digits=10,decimal_places=2,default=Decimal("25.00"),editable=False)
    vencimiento = models.DateField()
    inicio_mora = models.DateField()
    fundamento = models.JSONField()
    confirmado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=12,default="REGISTRADO",editable=False)
    class Meta(EvidenciaMensual.Meta):
        abstract = False
        constraints = [models.CheckConstraint(condition=Q(importe=Decimal("25.00"),estado="REGISTRADO"),name="mora_cargo_fijo")]
    def clean(self):
        super().clean()
        self._proteger_evidencia()
