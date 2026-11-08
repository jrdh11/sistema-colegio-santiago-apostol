"""Vinculación explícita de otro encargado a una familia existente."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.permissions import institutional_permission_required
from apps.estudiantes.models import Encargado, Familia, FamiliaEncargado
from apps.estudiantes.models import FamiliaEstudiante
from .models import Inscripcion


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def asignar_estudiante(request, pk):
    inscripcion = get_object_or_404(Inscripcion.objects.select_related("estudiante", "ciclo_escolar"), pk=pk)
    actual = FamiliaEstudiante.objects.filter(estudiante=inscripcion.estudiante, ciclo=inscripcion.ciclo_escolar).first()
    if actual:
        return redirect("inscripciones:ficha", pk=pk)
    principal = inscripcion.estudiante.encargado_principal
    if principal is None:
        raise ValidationError("El expediente no tiene encargado principal; requiere corrección autorizada.")
    opciones = Familia.objects.filter(encargados__encargado=principal.encargado).distinct().order_by("pk")
    error = ""
    if request.method == "POST":
        try:
            if set(request.POST) - {"csrfmiddlewaretoken", "familia", "confirmar"} or request.POST.get("confirmar") != "on":
                raise ValidationError("Confirma la familia del ciclo.")
            with transaction.atomic():
                actual = FamiliaEstudiante.objects.select_for_update().filter(
                    estudiante=inscripcion.estudiante, ciclo=inscripcion.ciclo_escolar).first()
                if actual:
                    raise ValidationError("El estudiante ya tiene familia en este ciclo.")
                identificador = request.POST.get("familia")
                if identificador:
                    familia = opciones.filter(pk=identificador).first()
                    if familia is None:
                        raise ValidationError("Selecciona una familia vinculada al encargado.")
                else:
                    familia = Familia.objects.create(creada_por=request.user)
                    FamiliaEncargado.objects.create(familia=familia, encargado=principal.encargado, vinculada_por=request.user)
                FamiliaEstudiante.objects.create(familia=familia, estudiante=inscripcion.estudiante,
                    ciclo=inscripcion.ciclo_escolar, vinculada_por=request.user)
            return redirect("inscripciones:ficha", pk=pk)
        except (ValidationError, ValueError, IntegrityError) as exc:
            error = "; ".join(exc.messages) if isinstance(exc, ValidationError) else "No se pudo asignar la familia."
    return render(request, "inscripciones/asignar_familia.html", {"inscripcion": inscripcion,
        "opciones": opciones, "error": error})


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def vincular_encargado(request, identificador):
    familia = get_object_or_404(Familia, identificador=identificador)
    error = ""
    if request.method == "POST":
        try:
            if set(request.POST) - {"csrfmiddlewaretoken", "encargado", "confirmar"} or request.POST.get("confirmar") != "on":
                raise ValidationError("Confirma la vinculación explícita del encargado.")
            contacto = Encargado.objects.filter(pk=request.POST.get("encargado"),
                estudiantes__estudiante__inscripciones__isnull=False).distinct().first()
            if contacto is None:
                raise ValidationError("Selecciona un encargado institucional válido.")
            with transaction.atomic():
                FamiliaEncargado.objects.get_or_create(familia=familia, encargado=contacto,
                    defaults={"vinculada_por": request.user})
            return redirect("inscripciones:vincular_familia", identificador=identificador)
        except (ValidationError, ValueError, IntegrityError) as exc:
            error = "; ".join(exc.messages) if isinstance(exc, ValidationError) else "No se pudo vincular el encargado."
    q = request.GET.get("q", "").strip()[:100]
    contactos = Encargado.objects.none()
    if len(q) >= 3:
        contactos = Encargado.objects.filter(Q(nombre_completo__icontains=q) | Q(telefono__icontains=q),
            estudiantes__estudiante__inscripciones__isnull=False).exclude(
            familias__familia=familia).distinct().order_by("nombre_completo", "pk")[:10]
    return render(request, "inscripciones/vincular_familia.html", {"familia": familia,
        "contactos": contactos, "q": q, "error": error,
        "vinculos": familia.encargados.select_related("encargado", "vinculada_por"),
        "estudiantes": familia.estudiantes.select_related("estudiante", "ciclo")})
