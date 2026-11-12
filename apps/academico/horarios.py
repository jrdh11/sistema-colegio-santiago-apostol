"""Horarios de 2027 por nivel, con revisión firmada y auditoría persistente."""

from django import forms
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.permissions import has_institutional_permission, institutional_permission_required
from .models import (CambioHorarioAcademico, CicloEscolar, HorarioAcademico,
                     HORARIOS_INICIALES_2027, NivelEducativo)


SALT = "csa.horario.2027.v1"


def puede_configurar(actor):
    return has_institutional_permission(actor, "usuarios.autorizar_correcciones_inscripcion")


def horario_vigente(ciclo, nivel):
    if ciclo.anio != 2027 or nivel.codigo not in HORARIOS_INICIALES_2027:
        raise ValidationError("No existe un horario institucional definido para este nivel y ciclo.")
    actual = HorarioAcademico.objects.filter(ciclo=ciclo, nivel=nivel).first()
    return (actual.entrada, actual.salida) if actual else HORARIOS_INICIALES_2027[nivel.codigo]


def _version(ciclo, nivel, actual):
    entrada, salida = (actual.entrada, actual.salida) if actual else HORARIOS_INICIALES_2027[nivel.codigo]
    return {"ciclo": ciclo.pk, "nivel": nivel.pk, "version": actual.version if actual else 0,
            "entrada": entrada.isoformat(), "salida": salida.isoformat()}


class HorarioForm(forms.Form):
    nivel = forms.IntegerField(widget=forms.HiddenInput)
    version = forms.CharField(widget=forms.HiddenInput)
    entrada = forms.TimeField(label="Entrada", widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))
    salida = forms.TimeField(label="Salida", widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))
    motivo = forms.CharField(label="Motivo del cambio", max_length=500, widget=forms.TextInput)

    def clean(self):
        data = super().clean()
        if data.get("entrada") and data.get("salida") and data["salida"] <= data["entrada"]:
            self.add_error("salida", "La salida debe ser posterior a la entrada.")
        return data


def guardar_horario(*, actor, ciclo, nivel, entrada, salida, motivo, version):
    if not motivo.strip() or len(motivo) > 500 or salida <= entrada:
        raise ValidationError("Indica un horario válido y el motivo del cambio.")
    with transaction.atomic():
        if connection.vendor == "sqlite":
            CicloEscolar.objects.filter(pk=ciclo.pk).update(activo=F("activo"))
        ciclo_actual = CicloEscolar.objects.select_for_update().get(pk=ciclo.pk)
        nivel_actual = NivelEducativo.objects.get(pk=nivel.pk)
        usuario = get_user_model().objects.get(pk=actor.pk)
        if not puede_configurar(usuario):
            raise PermissionDenied
        if ciclo_actual.anio != 2027 or nivel_actual.codigo not in HORARIOS_INICIALES_2027:
            raise ValidationError("El nivel y ciclo no admiten esta configuración.")
        actual = HorarioAcademico.objects.select_for_update().filter(ciclo=ciclo_actual, nivel=nivel_actual).first()
        try:
            anterior = signing.loads(version, salt=SALT, max_age=7200)
        except signing.BadSignature as error:
            raise ValidationError("Actualiza la página antes de modificar el horario.") from error
        if anterior != _version(ciclo_actual, nivel_actual, actual):
            raise ValidationError("El horario cambió; revisa los valores vigentes.")
        origen_entrada, origen_salida = horario_vigente(ciclo_actual, nivel_actual)
        if (entrada, salida) == (origen_entrada, origen_salida):
            return actual
        if actual:
            actual.entrada, actual.salida = entrada, salida
            actual.version += 1
            actual.actualizado_por = usuario
            actual.full_clean()
            actual.save(update_fields=("entrada", "salida", "version", "actualizado_por", "actualizado_en"))
        else:
            actual = HorarioAcademico.objects.create(ciclo=ciclo_actual, nivel=nivel_actual,
                entrada=entrada, salida=salida, actualizado_por=usuario)
        CambioHorarioAcademico.objects.create(horario=actual,
            anterior_entrada=origen_entrada, anterior_salida=origen_salida,
            nueva_entrada=entrada, nueva_salida=salida, motivo=motivo.strip(), actor=usuario)
        return actual


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def configurar(request):
    ciclo = get_object_or_404(CicloEscolar, anio=2027)
    niveles = list(NivelEducativo.objects.filter(codigo__in=HORARIOS_INICIALES_2027).order_by("orden"))
    error = ""
    if request.method == "POST":
        form = HorarioForm(request.POST)
        if form.is_valid():
            nivel = next((n for n in niveles if n.pk == form.cleaned_data["nivel"]), None)
            if nivel is None:
                raise PermissionDenied
            try:
                guardar_horario(actor=request.user, ciclo=ciclo, nivel=nivel,
                    entrada=form.cleaned_data["entrada"], salida=form.cleaned_data["salida"],
                    motivo=form.cleaned_data["motivo"], version=form.cleaned_data["version"])
            except ValidationError as exc:
                error = "; ".join(exc.messages)
            else:
                return redirect("inscripciones:horarios")
        elif form.errors:
            error = "Revisa las horas, nivel y motivo del cambio."
    filas = []
    for nivel in niveles:
        actual = HorarioAcademico.objects.filter(ciclo=ciclo, nivel=nivel).first()
        entrada, salida = horario_vigente(ciclo, nivel)
        initial = {"nivel": nivel.pk, "entrada": entrada, "salida": salida,
                   "version": signing.dumps(_version(ciclo, nivel, actual), salt=SALT)}
        filas.append({"nivel": nivel, "form": HorarioForm(initial=initial),
                      "cambios": list(actual.cambios.select_related("actor").order_by("-pk")[:5]) if actual else []})
    return render(request, "inscripciones/horarios.html", {"ciclo": ciclo, "filas": filas, "error": error})
