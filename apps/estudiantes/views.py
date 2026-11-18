"""Fotografías privadas, con el mismo permiso de consulta del expediente."""

from pathlib import PurePosixPath
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from apps.core.permissions import institutional_permission_required
from apps.correcciones.policy import es_autoridad
from .models import Estudiante
from .forms import ActualizarFotografiaForm
from .services import actualizar_fotografia as guardar_fotografia


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_GET
def fotografia(request, numero_expediente):
    estudiante = get_object_or_404(Estudiante, numero_expediente=numero_expediente)
    if not estudiante.fotografia:
        raise Http404("El expediente no tiene fotografía.")
    try:
        archivo = estudiante.fotografia.storage.open(estudiante.fotografia.name, "rb")
    except (FileNotFoundError, OSError):
        raise Http404("La fotografía no está disponible.") from None
    png = PurePosixPath(estudiante.fotografia.name).suffix.lower() == ".png"
    respuesta = FileResponse(archivo, content_type="image/png" if png else "image/jpeg", filename="fotografia.png" if png else "fotografia.jpg")
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["X-Robots-Tag"] = "noindex, nofollow"
    return respuesta


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def actualizar_fotografia(request, numero_expediente):
    if not es_autoridad(request.user):
        raise PermissionDenied
    estudiante = get_object_or_404(Estudiante, numero_expediente=numero_expediente)
    inscripcion = estudiante.inscripciones.order_by("-ciclo_escolar__anio", "-pk").first()
    if not inscripcion:
        raise Http404("No hay una inscripción para consultar este expediente.")
    form = (ActualizarFotografiaForm(request.POST, request.FILES) if request.method == "POST"
            else ActualizarFotografiaForm())
    if request.method == "POST":
        if getattr(request, "csa_upload_error", None):
            form.is_valid()
            form.add_error("fotografia", request.csa_upload_error)
        elif form.is_valid():
            try:
                guardar_fotografia(actor=request.user, estudiante_id=estudiante.pk,
                                   archivo=form.cleaned_data["fotografia"])
            except ValidationError as error:
                form.add_error("fotografia", error)
            except OSError:
                form.add_error("fotografia", "No se pudo guardar la fotografía. La anterior se conserva; intenta de nuevo.")
            else:
                return redirect("inscripciones:ficha", pk=inscripcion.pk)
    return render(request, "estudiantes/actualizar_fotografia.html", {
        "estudiante": estudiante,
        "inscripcion": inscripcion,
        "fotografia_disponible": estudiante.fotografia_disponible,
        "form": form,
    })
