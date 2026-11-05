"""Dirección/Coordinación verifican; Secretaría consume una autorización exacta."""
from datetime import date
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from apps.core.permissions import active_login_required, has_institutional_permission
from apps.core.role_catalog import DIRECTION, ACADEMIC_COORDINATION
from apps.academico.models import OfertaAcademica
from .models import Inscripcion
from .traslado_models import VerificacionTraslado
from .ingreso import validar_formalizacion

def puede_verificar(actor):
    return has_institutional_permission(actor,'usuarios.autorizar_correcciones_inscripcion') and actor.groups.filter(name__in=(DIRECTION,ACADEMIC_COORDINATION)).exists()

def identidad(datos):
    from apps.estudiantes.models import Estudiante
    previo=Estudiante.objects.get(numero_expediente=datos['estudiante_existente']) if datos.get('estudiante_existente') else None
    valores={k:getattr(previo,k) if previo else datos.get(k) for k in ('nombres','apellidos','fecha_nacimiento')}
    valores.update({k:datos.get(k) for k in ('establecimiento_origen','tipo_establecimiento','fecha_traslado')})
    valores['oferta']=datos['oferta'].pk
    return {k:v.isoformat() if hasattr(v,'isoformat') else ' '.join(v.split()) if isinstance(v,str) else v for k,v in valores.items()}

def resolver_verificacion(datos,actor):
    codigo=datos.get('verificacion_traslado')
    if not codigo and datos.get('tipo_ingreso')!='TRASLADO': return None
    if not has_institutional_permission(actor,'usuarios.registrar_preinscripciones'):
        raise PermissionDenied
    if codigo:
        verificacion=VerificacionTraslado.objects.select_related('verificado_por').filter(identificador=codigo).first()
    else:
        contexto=identidad(datos)
        filtros={'datos__'+campo:contexto[campo] for campo in (
            'nombres','apellidos','fecha_nacimiento','establecimiento_origen','tipo_establecimiento','oferta')}
        coincidencias=list(VerificacionTraslado.objects.select_related('verificado_por').filter(
            inscripcion__isnull=True,**filtros).order_by('-fecha','-pk')[:2])
        if len(coincidencias)!=1:
            raise ValidationError('El traslado necesita una verificación previa única de Dirección o Coordinación que coincida con el estudiante, oferta y establecimiento.')
        verificacion=coincidencias[0]
        datos['fecha_traslado']=date.fromisoformat(verificacion.datos['fecha_traslado'])
        datos['inicio_ciclo_en_origen']=True
    if not verificacion or verificacion.inscripcion_id or datos.get('tipo_ingreso')!='TRASLADO' or identidad(datos)!=verificacion.datos:
        raise ValidationError('La verificación previa no coincide con este estudiante, oferta y procedencia, o ya fue utilizada.')
    datos['referencia_verificacion_traslado']=verificacion.referencia
    return verificacion

class VerificacionForm(forms.Form):
    nombres=forms.CharField(max_length=120)
    apellidos=forms.CharField(max_length=120)
    fecha_nacimiento=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    oferta=forms.ModelChoiceField(queryset=OfertaAcademica.objects.none())
    establecimiento_origen=forms.CharField(max_length=255)
    tipo_establecimiento=forms.ChoiceField(choices=Inscripcion.TipoEstablecimiento.choices)
    fecha_traslado=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    inicio_ciclo_en_origen=forms.BooleanField(label='Confirmo que inició este ciclo en el establecimiento de origen')
    referencia=forms.CharField(max_length=255,label='Referencia de la verificación de procedencia y calendario')
    confirmar=forms.BooleanField(label='Confirmo la verificación administrativa; no registra matrícula ni pagos')
    token=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['oferta'].queryset=OfertaAcademica.objects.disponibles()
        for f in self.fields.values(): f.widget.attrs['class']='form-check-input' if isinstance(f.widget,forms.CheckboxInput) else 'form-control'

@active_login_required
@never_cache
@require_http_methods(('GET','POST'))
def verificar(request):
    if not puede_verificar(request.user): raise PermissionDenied
    from .views import _emitir_token,_token_valido,_context
    resultado=None
    form=VerificacionForm(request.POST or None,initial={'token':_emitir_token(request)} if request.method=='GET' else None)
    if request.method=='POST' and form.is_valid():
        try:
            datos=form.cleaned_data
            if not _token_valido(request,datos['token']) or any(k not in {*form.fields,'csrfmiddlewaretoken'} or len(request.POST.getlist(k))!=1 for k in request.POST):
                raise ValidationError('Solicitud inválida o expirada.')
            candidato=Inscripcion(tipo_ingreso='TRASLADO',oferta=datos['oferta'],ciclo_escolar=datos['oferta'].ciclo_escolar,
                establecimiento_origen=datos['establecimiento_origen'],tipo_establecimiento=datos['tipo_establecimiento'],
                fecha_traslado=datos['fecha_traslado'],inicio_ciclo_en_origen=True,
                referencia_verificacion_traslado=datos['referencia'],traslado_verificado_por=request.user)
            validar_formalizacion(candidato)
            with transaction.atomic():
                resultado,creado=VerificacionTraslado.objects.get_or_create(token=datos['token'],defaults={
                    'datos':identidad(datos),'referencia':datos['referencia'],'verificado_por':request.user})
                if resultado.verificado_por_id!=request.user.pk or resultado.datos!=identidad(datos) or resultado.referencia!=datos['referencia']:
                    raise ValidationError('El token ya se utilizó con otra verificación.')
        except ValidationError as error: form.add_error(None,error.messages)
    return render(request,'inscripciones/verificar_traslado.html',_context(request,form=form,resultado=resultado))
