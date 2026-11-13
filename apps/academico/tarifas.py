"""Revisión explícita de las 23 tarifas de 2027, conservando cada versión."""
import uuid
from decimal import Decimal
from django import forms
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Max
from django.shortcuts import render, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.decorators.debug import sensitive_post_parameters
from apps.core.permissions import active_login_required
from apps.pagos.caja_services import bloquear_caja_institucional
from .calendario import puede_configurar
from .models import OfertaAcademica, TarifaAcademica, ActualizacionTarifaria
from .catalogo_2027 import OFERTAS_2027

SALT = 'csa.tarifas.2027.aj02'


def autoridad(actor):
    return bool(not actor.is_staff and not actor.is_superuser and puede_configurar(actor))


def nuevos_importes(oferta):
    nivel, grado = oferta.nivel.codigo, oferta.grado.ordinal
    if nivel == 'preprimaria':
        valores = ('265.00', '155.00')
    elif nivel == 'primaria':
        valores = ('275.00', '165.00')
    elif nivel == 'basico':
        valores = ('290.00', '215.00' if grado == 1 else '240.00')
    elif oferta.carrera.codigo == 'bachillerato-biologicas':
        valores = ('390.00', '365.00')
    elif oferta.carrera.codigo in ('magisterio-infantil', 'perito-contador', 'perito-administracion'):
        valores = ('365.00', '240.00' if grado == 4 else '265.00')
    else:
        raise ValidationError('La oferta no pertenece a la matriz autorizada.')
    return tuple(map(Decimal, valores))


def vista_previa():
    ofertas = list(OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027))
    def clave(o):
        return (o.jornada.codigo, o.nivel.codigo, o.carrera.codigo if o.carrera_id else None, o.grado.codigo)
    esperadas = {(o['jornada'], o['nivel'], o['carrera'], o['grado']) for o in OFERTAS_2027}
    if len(ofertas) != 23 or {clave(o) for o in ofertas} != esperadas:
        raise ValidationError('Se requieren exactamente las 23 ofertas oficiales de 2027. Revisa el catálogo.')
    resultado = []
    for oferta in ofertas:
        actual = oferta.tarifa_vigente
        if actual is None:
            raise ValidationError('Falta la tarifa vigente de una oferta.')
        inscripcion, mensualidad = nuevos_importes(oferta)
        resultado.append(dict(oferta=oferta.pk, nombre=str(oferta), tarifa=actual.pk, revision=actual.revision,
            inscripcion_anterior=str(actual.inscripcion), mensualidad_anterior=str(actual.mensualidad),
            inscripcion=str(inscripcion), mensualidad=str(mensualidad)))
    return resultado


def actualizar(*, actor, revision, motivo, confirmado):
    if confirmado is not True or not isinstance(motivo, str) or not 1 <= len(motivo.strip()) <= 2000:
        raise ValidationError('Confirma la actualización e indica su motivo (máximo 2000 caracteres).')
    try:
        previo = signing.loads(revision, salt=SALT, max_age=7200)
    except signing.BadSignature as error:
        raise ValidationError('La revisión caducó. Vuelve a consultar las tarifas.') from error
    with transaction.atomic():
        bloquear_caja_institucional()
        actual_actor = get_user_model().objects.select_for_update().get(pk=actor.pk)
        if not autoridad(actual_actor) or previo['actor'] != actual_actor.pk:
            raise PermissionDenied
        anterior = ActualizacionTarifaria.objects.filter(token=previo['token']).first()
        if anterior:
            if anterior.actor_id != actor.pk or anterior.motivo != motivo.strip():
                raise ValidationError('Esta confirmación ya se utilizó con otro motivo.')
            return anterior
        list(OfertaAcademica.objects.select_for_update(of=('self',)).filter(pk__in=[r['oferta'] for r in previo['filas']]))
        if previo['filas'] != vista_previa():
            raise ValidationError('Las tarifas u ofertas cambiaron. Revisa los valores actuales antes de confirmar.')
        cambios = []
        for fila in previo['filas']:
            if (fila['inscripcion_anterior'], fila['mensualidad_anterior']) == (fila['inscripcion'], fila['mensualidad']):
                continue
            tarifa = TarifaAcademica.objects.select_for_update().get(pk=fila['tarifa'], activo=True)
            ultima = TarifaAcademica.objects.filter(oferta=tarifa.oferta).aggregate(n=Max('revision'))['n']
            tarifa.activo = False
            tarifa.save(update_fields=('activo',))
            nueva = TarifaAcademica.objects.create(oferta=tarifa.oferta, revision=ultima+1,
                inscripcion=Decimal(fila['inscripcion']), mensualidad=Decimal(fila['mensualidad']))
            cambios.append({**fila, 'tarifa_nueva':nueva.pk, 'revision_nueva':nueva.revision})
        return ActualizacionTarifaria.objects.create(token=previo['token'], actor=actual_actor, motivo=motivo.strip(), detalle=cambios)


class TarifasForm(forms.Form):
    motivo = forms.CharField(label='Motivo de actualización', max_length=2000, widget=forms.Textarea(attrs={'rows':2, 'class':'form-control'}))
    confirmado = forms.BooleanField(label='Confirmo la matriz 2027 y la conservación de importes históricos')
    revision = forms.CharField(widget=forms.HiddenInput)

    def clean(self):
        datos = super().clean()
        if set(self.data) - set(self.fields) - {'csrfmiddlewaretoken'} or any(len(self.data.getlist(k)) != 1 for k in self.data if hasattr(self.data,'getlist')):
            raise ValidationError('Campos desconocidos o repetidos.')
        return datos


@active_login_required
@never_cache
@require_http_methods(('GET','POST'))
@sensitive_post_parameters()
def configurar(request):
    actor = get_user_model().objects.get(pk=request.user.pk)
    if not autoridad(actor):
        raise PermissionDenied
    filas, error = [], ''
    try:
        filas = vista_previa()
    except ValidationError as exc:
        error = '; '.join(exc.messages)
    revision = signing.dumps(dict(actor=actor.pk, token=str(uuid.uuid4()), filas=filas), salt=SALT)
    form = TarifasForm(request.POST or None, initial={'revision':revision})
    if request.method == 'POST' and form.is_valid() and not error:
        try:
            actualizar(actor=actor, **form.cleaned_data)
            return redirect('inscripciones:tarifas_2027')
        except ValidationError as exc:
            form.add_error(None, exc)
    from apps.inscripciones.views import _context
    return render(request, 'inscripciones/tarifas_2027.html', _context(request, filas=filas, error=error, form=form,
        historial=ActualizacionTarifaria.objects.select_related('actor').order_by('-pk')[:20]))
