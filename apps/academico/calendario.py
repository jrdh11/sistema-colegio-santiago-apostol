"""Configuración de plazos por Dirección, con comparación de versión y auditoría."""
import json
from django import forms
from django.contrib.admin.models import LogEntry, CHANGE
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, connection
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from apps.core.permissions import has_institutional_permission, institutional_permission_required
from apps.core.role_catalog import DIRECTION
from .models import CicloEscolar

CAMPOS = ("fecha_limite_ordinaria", "fecha_limite_traslado", "calendario_validado", "referencia_calendario")
SALT = "csa.calendario.inscripcion"

def puede_configurar(actor):
    return bool(has_institutional_permission(actor, "usuarios.formalizar_inscripciones")
                and actor.groups.filter(name=DIRECTION).exists())

def valores(ciclo):
    return {c: getattr(ciclo,c).isoformat() if hasattr(getattr(ciclo,c), "isoformat") else getattr(ciclo,c) for c in CAMPOS}

class CalendarioForm(forms.ModelForm):
    motivo = forms.CharField(label="Motivo y referencia de la decisión", max_length=1000, widget=forms.Textarea(attrs={"rows":2}))
    version = forms.CharField(widget=forms.HiddenInput)
    class Meta:
        model = CicloEscolar
        fields = CAMPOS
        widgets = {c: forms.DateInput(format="%Y-%m-%d", attrs={"type":"date"}) for c in CAMPOS[:2]}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["fecha_limite_ordinaria"].required = True

def guardar_calendario(*, actor, ciclo_id, datos, version, motivo):
    with transaction.atomic():
        if connection.vendor == "sqlite":
            CicloEscolar.objects.filter(pk=ciclo_id).update(activo=F("activo"))
        ciclo = CicloEscolar.objects.select_for_update().get(pk=ciclo_id)
        actual_actor = get_user_model().objects.get(pk=actor.pk)
        if not puede_configurar(actual_actor):
            raise PermissionDenied
        try:
            anterior = signing.loads(version, salt=SALT, max_age=7200)
        except signing.BadSignature as error:
            raise ValidationError("Actualiza la configuración antes de guardar.") from error
        if anterior != {"ciclo": ciclo.pk, "valores": valores(ciclo)}:
            raise ValidationError("El calendario cambió. Revisa los valores vigentes.")
        if not motivo.strip() or len(motivo)>1000 or not datos.get("fecha_limite_ordinaria"):
            raise ValidationError("Indica fecha límite y motivo de la configuración.")
        for c in CAMPOS:
            setattr(ciclo,c,datos[c])
        ciclo.full_clean()
        ciclo.save(update_fields=CAMPOS)
        LogEntry.objects.create(user=actual_actor, content_type=ContentType.objects.get_for_model(CicloEscolar),
            object_id=str(ciclo.pk), object_repr=str(ciclo), action_flag=CHANGE,
            change_message=json.dumps({"operacion":"calendario_inscripcion", "motivo":motivo.strip(),
                "anterior":anterior["valores"], "nuevo":valores(ciclo)}, ensure_ascii=False))
        return ciclo

@institutional_permission_required("usuarios.formalizar_inscripciones")
@never_cache
@require_http_methods(("GET","POST"))
def configurar(request, pk):
    actor = get_user_model().objects.get(pk=request.user.pk)
    if not puede_configurar(actor):
        raise PermissionDenied
    ciclo = get_object_or_404(CicloEscolar, pk=pk)
    version = signing.dumps({"ciclo":ciclo.pk,"valores":valores(ciclo)}, salt=SALT)
    form = CalendarioForm(request.POST or None, instance=ciclo, initial={"version":version})
    if request.method == "POST" and form.is_valid():
        try:
            guardar_calendario(actor=actor,ciclo_id=ciclo.pk,datos=form.cleaned_data,
                version=form.cleaned_data["version"],motivo=form.cleaned_data["motivo"])
        except ValidationError as error:
            form.add_error(None,error)
        else:
            return redirect("inscripciones:calendario",pk=ciclo.pk)
    return render(request,"inscripciones/calendario.html",{"form":form,"ciclo":ciclo})
