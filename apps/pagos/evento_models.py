"""Invitaciones voluntarias separadas de obligaciones académicas."""
import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q, F
from django.core.exceptions import ValidationError
from django.utils import timezone
from .mensual_models import EvidenciaMensual

class EvidenciaEvento(EvidenciaMensual):
    class Meta(EvidenciaMensual.Meta): abstract=True
    def clean(self):
        super().clean();self._proteger_evidencia()

class Evento(EvidenciaEvento):
    nombre = models.CharField(max_length=150)
    descripcion = models.CharField(max_length=500, blank=True)
    ciclo = models.ForeignKey("academico.CicloEscolar", on_delete=models.PROTECT)
    fecha_evento = models.DateField(null=True, blank=True)
    fecha_limite = models.DateField()
    monto = models.DecimalField(max_digits=9, decimal_places=2)
    modalidad = models.CharField(max_length=10, choices=(("ESTUDIANTE","Por estudiante"),("FAMILIA","Por familia"),("ENCARGADO","Por encargado principal (histórico)")))
    alcance = models.CharField(max_length=10, choices=(("GENERAL","General"),("OFERTAS","Grados seleccionados")))
    ofertas = models.ManyToManyField("academico.OfertaAcademica", blank=True)
    voluntaria = models.BooleanField(default=True)
    fundamento = models.CharField(max_length=1000, help_text="Referencia de la revisión institucional de procedencia normativa del aporte; no basta su nombre.")
    observaciones = models.TextField(max_length=2000, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    fecha = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=10, default="BORRADOR", choices=tuple((x,x.title()) for x in ("BORRADOR","PUBLICADO","CERRADO","CANCELADO")))
    version = models.PositiveIntegerField(default=1)
    class Meta(EvidenciaMensual.Meta):
        abstract=False
        constraints=[models.CheckConstraint(condition=Q(voluntaria=True,monto__gt=0),name="evento_voluntario_positivo")]
    def clean(self):
        super().clean();self._proteger_evidencia()
        if not self.voluntaria or not self.fundamento.strip():
            raise ValidationError("Solo se admiten aportes voluntarios con procedencia institucional revisada.")
        if self.monto is not None and self.monto<=0: raise ValidationError("Indica un importe positivo.")
        if self.fecha_evento and self.fecha_evento.year!=self.ciclo.anio: raise ValidationError("La fecha del evento debe corresponder al ciclo.")
        if self.fecha_limite and self.fecha_limite.year!=self.ciclo.anio: raise ValidationError("El plazo debe corresponder al ciclo.")
    def __str__(self): return self.nombre

class SolicitudEvento(EvidenciaEvento):
    evento = models.ForeignKey(Evento,on_delete=models.PROTECT,related_name="solicitudes")
    estudiante = models.ForeignKey("estudiantes.Estudiante",on_delete=models.PROTECT,null=True,blank=True)
    encargado = models.ForeignKey("estudiantes.Encargado",on_delete=models.PROTECT,null=True,blank=True)
    familia = models.ForeignKey("estudiantes.Familia", on_delete=models.PROTECT, null=True, blank=True)
    responsable = models.CharField(max_length=250)
    monto = models.DecimalField(max_digits=9,decimal_places=2)
    estado = models.CharField(max_length=12,default="INVITADA",choices=tuple((x,x.replace('_',' ').title()) for x in ("INVITADA","ACEPTADA","NO_PARTICIPA","PAGADA","ANULADA")))
    fecha = models.DateTimeField(auto_now_add=True)
    class Meta(EvidenciaMensual.Meta):
        abstract=False
        constraints=[models.UniqueConstraint(fields=("evento","estudiante"),name="evento_unico_estudiante"),models.UniqueConstraint(fields=("evento","encargado"),name="evento_unico_encargado"),models.UniqueConstraint(fields=("evento","familia"),name="evento_unico_familia"),models.CheckConstraint(condition=Q(estudiante__isnull=False,encargado__isnull=True,familia__isnull=True)|Q(estudiante__isnull=True,encargado__isnull=False,familia__isnull=True)|Q(estudiante__isnull=True,encargado__isnull=True,familia__isnull=False),name="evento_destinatario_xor"),models.CheckConstraint(condition=Q(monto__gt=0),name="evento_solicitud_positiva")]
    def clean(self):
        super().clean();self._proteger_evidencia()
        if self.monto!=self.evento.monto: raise ValidationError("El importe debe conservar el publicado.")

class ParticipanteEvento(EvidenciaEvento):
    evento = models.ForeignKey(Evento,on_delete=models.PROTECT)
    solicitud = models.ForeignKey(SolicitudEvento,on_delete=models.PROTECT,related_name="participantes")
    inscripcion = models.ForeignKey("inscripciones.Inscripcion",on_delete=models.PROTECT)
    estudiante = models.ForeignKey("estudiantes.Estudiante",on_delete=models.PROTECT)
    nombre = models.CharField(max_length=250)
    oferta_original = models.ForeignKey("academico.OfertaAcademica",on_delete=models.PROTECT)
    oferta = models.CharField(max_length=300)
    encargado_original = models.ForeignKey("estudiantes.Encargado",on_delete=models.PROTECT,null=True,blank=True)
    familia_original = models.ForeignKey("estudiantes.Familia", on_delete=models.PROTECT, null=True, blank=True)
    class Meta(EvidenciaMensual.Meta):
        abstract=False
        constraints=[models.UniqueConstraint(fields=("evento","estudiante"),name="evento_participante_unico")]

class HistorialEvento(EvidenciaEvento):
    evento = models.ForeignKey(Evento,on_delete=models.PROTECT,related_name="historial")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    accion = models.CharField(max_length=30)
    motivo = models.TextField(max_length=2000)
    fecha = models.DateTimeField(auto_now_add=True)
    datos = models.JSONField(default=dict)
    class Meta(EvidenciaMensual.Meta): abstract=False

def referencia_evento(): return "CSA-E-"+uuid.uuid4().hex.upper()

class PagoEvento(EvidenciaEvento):
    solicitud = models.OneToOneField(SolicitudEvento,on_delete=models.PROTECT,related_name="pago")
    identificador = models.UUIDField(default=uuid.uuid4,unique=True)
    token_operacion = models.UUIDField(unique=True)
    referencia = models.CharField(max_length=38,default=referencia_evento,unique=True)
    monto = models.DecimalField(max_digits=9,decimal_places=2)
    moneda = models.CharField(max_length=3,default="GTQ")
    estado = models.CharField(max_length=10,default="CONFIRMADO")
    recibido_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="cobros_eventos")
    fecha_confirmacion = models.DateTimeField(default=timezone.now)
    snapshot = models.JSONField(default=dict)
    class Meta(EvidenciaMensual.Meta):
        abstract=False
        constraints=[models.CheckConstraint(condition=Q(monto__gt=0,moneda="GTQ",estado="CONFIRMADO"),name="evento_pago_valido")]
    def clean(self):
        super().clean();self._proteger_evidencia()
        if self.monto!=self.solicitud.monto: raise ValidationError("El aporte requiere pago completo.")

class AnulacionEvento(EvidenciaEvento):
    pago = models.OneToOneField(PagoEvento,on_delete=models.PROTECT,related_name="anulacion")
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    autoridad = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name="+")
    motivo = models.TextField(max_length=2000)
    estado = models.CharField(max_length=10,default="PENDIENTE",choices=(("PENDIENTE","Pendiente"),("APROBADA","Aprobada"),("RECHAZADA","Rechazada"),("EJECUTADA","Ejecutada")))
    fecha = models.DateTimeField(auto_now_add=True)
    fecha_resolucion = models.DateTimeField(null=True,blank=True)
    class Meta(EvidenciaMensual.Meta):
        abstract=False
        constraints=[models.CheckConstraint(condition=~Q(solicitante=F("autoridad")),name="evento_anulacion_separada")]

class ReversionEvento(EvidenciaEvento):
    pago = models.OneToOneField(PagoEvento,on_delete=models.PROTECT,related_name="reversion")
    solicitud = models.OneToOneField(AnulacionEvento,on_delete=models.PROTECT)
    referencia = models.CharField(max_length=38,default=referencia_evento,unique=True)
    monto = models.DecimalField(max_digits=9,decimal_places=2)
    ejecutado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    fecha_confirmacion = models.DateTimeField(default=timezone.now)
    class Meta(EvidenciaMensual.Meta): abstract=False
