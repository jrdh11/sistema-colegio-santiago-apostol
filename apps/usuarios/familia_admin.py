"""Confirmaciones académicas y restablecimiento de cuentas familiares."""

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_http_methods

from apps.core.permissions import institutional_permission_required
from apps.estudiantes.models import Encargado

from .familia_services import confirmar_nombre_historico, vincular_docente_encargado
from .models import CuentaEncargado, CuentaEstudiante
from .personal_services import _credencial_temporal


class NombreHistoricoForm(forms.Form):
    nombres = forms.CharField(max_length=120)
    primer_apellido = forms.CharField(max_length=120)
    segundo_apellido = forms.CharField(max_length=120, required=False)
    confirmar = forms.BooleanField(label="Confirmo los componentes de la identidad revisada")


class VinculoDocenteForm(forms.Form):
    usuario_docente = forms.CharField(max_length=150, label="Usuario exacto del docente")
    confirmar = forms.BooleanField(label="Confirmo que se verificó la identidad de la misma persona")


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def confirmar_nombre(request, encargado_id):
    encargado = get_object_or_404(Encargado, pk=encargado_id)
    form = NombreHistoricoForm(request.POST or None, initial={
        "nombres": encargado.nombres, "primer_apellido": encargado.primer_apellido,
        "segundo_apellido": encargado.segundo_apellido,
    })
    if request.method == "POST" and form.is_valid():
        try:
            confirmar_nombre_historico(actor=request.user, encargado=encargado,
                nombres=form.cleaned_data["nombres"], primer_apellido=form.cleaned_data["primer_apellido"],
                segundo_apellido=form.cleaned_data["segundo_apellido"])
            return redirect("core:dashboard")
        except ValidationError as error:
            form.add_error(None, error)
    return render(request, "usuarios/confirmar_nombre.html", {"form": form, "encargado": encargado})


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def vincular_docente(request, encargado_id):
    encargado = get_object_or_404(Encargado, pk=encargado_id)
    form = VinculoDocenteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        docente = get_user_model().objects.filter(username=form.cleaned_data["usuario_docente"]).first()
        if docente is None:
            form.add_error("usuario_docente", "No existe esa cuenta docente.")
        else:
            try:
                vincular_docente_encargado(actor=request.user, encargado=encargado, docente=docente)
                return redirect("core:dashboard")
            except ValidationError as error:
                form.add_error(None, error)
    return render(request, "usuarios/vincular_docente.html", {"form": form, "encargado": encargado})


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_variables()
def restablecer_familiar(request, usuario_id):
    usuario = get_object_or_404(get_user_model(), pk=usuario_id)
    if not (CuentaEncargado.objects.filter(usuario=usuario).exists() or CuentaEstudiante.objects.filter(usuario=usuario).exists()):
        raise PermissionDenied
    if usuario.groups.exists() or usuario.is_staff or usuario.is_superuser:
        raise PermissionDenied("Las cuentas de personal se restablecen desde Administración de usuarios.")
    if request.method == "POST":
        if set(request.POST) - {"csrfmiddlewaretoken", "confirmar"} or request.POST.get("confirmar") != "on":
            raise PermissionDenied
        with transaction.atomic():
            usuario = get_user_model().objects.select_for_update().get(pk=usuario.pk)
            clave = _credencial_temporal(usuario)
            usuario.save(update_fields=("password", "debe_cambiar_password"))
        respuesta = render(request, "usuarios/restablecer_familiar.html", {"usuario": usuario, "clave": clave})
        respuesta["Cache-Control"] = "private, no-store, max-age=0"
        return respuesta
    return render(request, "usuarios/restablecer_familiar.html", {"usuario": usuario})
