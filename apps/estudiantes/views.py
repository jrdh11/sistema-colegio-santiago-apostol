"""Fotografías privadas, con el mismo permiso de consulta del expediente."""

from pathlib import PurePosixPath
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from apps.core.permissions import institutional_permission_required
from .models import Estudiante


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
