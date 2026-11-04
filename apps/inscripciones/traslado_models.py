"""Verificación prospectiva auditada; no representa matrícula ni dinero."""
import uuid
from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError

class VerificacionQuerySet(models.QuerySet):
    def update(self, **kwargs): raise ValidationError('La verificación es evidencia histórica.')
    def delete(self): raise ValidationError('No se elimina la verificación.')
    def bulk_create(self, *args, **kwargs): raise ValidationError('Utiliza la verificación autorizada.')

class VerificacionTraslado(models.Model):
    identificador=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    token=models.UUIDField(unique=True,editable=False)
    datos=models.JSONField()
    referencia=models.CharField(max_length=255)
    verificado_por=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    fecha=models.DateTimeField(auto_now_add=True)
    inscripcion=models.OneToOneField('inscripciones.Inscripcion',null=True,blank=True,on_delete=models.PROTECT,related_name='verificacion_previa')
    objects=VerificacionQuerySet.as_manager()
    class Meta:
        default_permissions=()
    def save(self,*args,**kwargs):
        if self.pk: raise ValidationError('La verificación no puede editarse.')
        self.full_clean()
        return super().save(*args,**kwargs)
    def delete(self,*args,**kwargs): raise ValidationError('No se elimina evidencia.')
