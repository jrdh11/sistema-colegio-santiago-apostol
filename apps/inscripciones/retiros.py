"""Retiro académico y suspensión trazable, bajo el bloqueo común de cobros."""
from datetime import date, datetime
from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core import signing
from django.db import models
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.decorators.debug import sensitive_post_parameters
from apps.core.permissions import active_login_required
from apps.correcciones.policy import es_autoridad
from apps.pagos.mensual_services import _transaccion, _actor_actual, _texto
from apps.pagos.services import _token_validado, _id_inscripcion, _comprobar_correccion_academica
from apps.pagos.mensual_models import Mensualidad
from .models import Inscripcion
from .retiro_models import RetiroInscripcion


def puede_retirar(actor):
    return bool(not actor.is_staff and not actor.is_superuser and es_autoridad(actor))


def retirar(*, actor, inscripcion, fecha_efectiva, motivo, token, confirmado):
    if confirmado is not True:
        raise ValidationError('Confirma expresamente el retiro.')
    if not isinstance(fecha_efectiva, date) or isinstance(fecha_efectiva, datetime):
        raise ValidationError('Indica una fecha válida.')
    motivo = _texto(motivo, 2000, 'Indica el motivo del retiro (máximo 2000 caracteres).', obligatorio=True)
    token = _token_validado(token)
    pk = _id_inscripcion(inscripcion)
    with _transaccion(pk):
        actor = _actor_actual(actor, puede_retirar)
        registro = Inscripcion.objects.select_for_update().select_related('ciclo_escolar').get(pk=pk)
        anterior = RetiroInscripcion.objects.filter(token=token).first()
        if anterior:
            if (anterior.inscripcion_id, anterior.registrado_por_id, anterior.fecha_efectiva, anterior.motivo) != (pk, actor.pk, fecha_efectiva, motivo):
                raise ValidationError('La confirmación ya se utilizó con otros datos.')
            return anterior
        if registro.estado != Inscripcion.Estado.INSCRITO or not registro.fecha_formalizacion:
            raise ValidationError('Solo se retira una inscripción vigente; no se repite ni se reincorpora automáticamente.')
        if not timezone.localtime(registro.fecha_formalizacion).date() <= fecha_efectiva <= timezone.localdate():
            raise ValidationError('La fecha debe estar entre la inscripción efectiva y hoy (Guatemala).')
        _comprobar_correccion_academica(registro)
        cuotas = list(Mensualidad.objects.select_for_update().filter(inscripcion=registro).select_related('ciclo_escolar'))
        posteriores = [c for c in cuotas if (c.ciclo_escolar.anio, c.mes) > (fecha_efectiva.year, fecha_efectiva.month)]
        detalle = []
        for cuota in posteriores:
            pagos = list(cuota.pagos.filter(reversion__isnull=True).values('pk', 'referencia', 'monto', 'monto_mora'))
            from apps.pagos.mora_models import CargoMora
            cargo = CargoMora.objects.filter(mensualidad=cuota).first()
            detalle.append(dict(mensualidad=cuota.pk, mes=cuota.get_mes_display(), habilitada_original=cuota.habilitada,
                pagos=[dict(id=p['pk'], referencia=p['referencia'], monto=str(p['monto'])) for p in pagos],
                cargo_mora=cargo.pk if cargo else None, mora=str(cargo.importe) if cargo else '0.00',
                revision=bool(pagos or cargo)))
        retiro = RetiroInscripcion.objects.create(inscripcion=registro, token=token, fecha_efectiva=fecha_efectiva,
            motivo=motivo, registrado_por=actor, detalle=detalle)
        models.QuerySet(model=Mensualidad).filter(pk__in=[c.pk for c in posteriores], suspension_retiro__isnull=True).update(suspension_retiro=retiro)
        if models.QuerySet(model=Inscripcion).filter(pk=pk, estado='INSCRITO').update(estado='RETIRADO') != 1:
            raise ValidationError('La matrícula cambió; vuelve a revisar.')
        return retiro


class RetiroForm(forms.Form):
    fecha_efectiva = forms.DateField(label='Fecha efectiva del retiro', widget=forms.DateInput(format='%Y-%m-%d', attrs={'type':'date', 'class':'form-control'}))
    motivo = forms.CharField(label='Motivo', max_length=2000, widget=forms.Textarea(attrs={'rows':3, 'class':'form-control'}))
    confirmado = forms.BooleanField(label='Confirmo el retiro y la suspensión de los meses posteriores')
    revision = forms.CharField(widget=forms.HiddenInput)

    def clean(self):
        datos = super().clean()
        if set(self.data) - set(self.fields) - {'csrfmiddlewaretoken'} or any(len(self.data.getlist(k)) != 1 for k in self.data if hasattr(self.data, 'getlist')):
            raise ValidationError('Campos desconocidos o repetidos.')
        return datos


@active_login_required
@never_cache
@require_http_methods(('GET', 'POST'))
@sensitive_post_parameters()
def registrar(request, pk):
    actor = get_user_model().objects.get(pk=request.user.pk)
    if not puede_retirar(actor):
        raise PermissionDenied
    registro = get_object_or_404(Inscripcion.objects.select_related('estudiante', 'ciclo_escolar'), pk=pk)
    import uuid
    revision = signing.dumps({'actor':actor.pk, 'inscripcion':pk, 'token':str(uuid.uuid4())}, salt='retiro')
    form = RetiroForm(request.POST or None, initial={'revision':revision, 'fecha_efectiva':timezone.localdate()})
    if request.method == 'POST' and form.is_valid():
        try:
            datos = signing.loads(form.cleaned_data['revision'], salt='retiro', max_age=3600)
            if (datos['actor'], datos['inscripcion']) != (actor.pk, pk):
                raise PermissionDenied
            retirar(actor=actor, inscripcion=registro, token=datos['token'], **{k:form.cleaned_data[k] for k in ('fecha_efectiva','motivo','confirmado')})
            return redirect('inscripciones:ficha', pk=pk)
        except signing.BadSignature:
            form.add_error(None, 'La confirmación caducó; vuelve a abrir el formulario.')
        except ValidationError as error:
            form.add_error(None, error)
    from .views import _context
    return render(request, 'inscripciones/retiro.html', _context(request, inscripcion=registro, form=form))
