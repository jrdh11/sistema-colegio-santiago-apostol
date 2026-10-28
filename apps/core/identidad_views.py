"""Configuración autorizada y entrega pública exclusiva del logotipo vigente."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from .context import dashboard_context
from .identidad_forms import ConfiguracionInstitucionalForm
from .identidad_policy import puede_configurar_identidad, puede_configurar_identidad_tecnica
from .identidad_services import actualizar_identidad, obtener_identidad
from .identidad_storage import RUTA_LOGOTIPO
from .models import ConfiguracionInstitucional
from .permissions import active_login_required


@never_cache
@active_login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def configuracion_institucional(request, *, via_admin=False):
    autorizado = puede_configurar_identidad_tecnica if via_admin else puede_configurar_identidad
    if not autorizado(request.user):
        raise PermissionDenied
    identidad = obtener_identidad()
    form = ConfiguracionInstitucionalForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        initial={"nombre": identidad.nombre, "revision_revisada": identidad.revision},
    )
    if request.method == "POST":
        if getattr(request, "csa_upload_error", None):
            form.is_valid()
            form.add_error("logotipo", request.csa_upload_error)
        elif form.is_valid():
            try:
                actualizar_identidad(
                    actor=request.user, logotipo=form.cleaned_data["logotipo"],
                    revision_revisada=form.cleaned_data["revision_revisada"],
                    confirmar=form.cleaned_data["confirmar"], via_admin=via_admin,
                )
            except ValidationError as error:
                form.add_error("logotipo", error)
            else:
                messages.success(request, "Logotipo institucional actualizado.")
                return redirect(request.path if via_admin else "core:configuracion_institucional")
    contexto = {
        **dashboard_context(request), "form": form, "identidad": identidad,
        "modulo_actual": "identidad", "configuracion_desde_admin": via_admin,
        "puede_configurar_mora": puede_configurar_identidad(request.user),
    }
    return render(request, "core/configuracion_institucional.html", contexto)


@require_GET
def logotipo_institucional(request, revision):
    actual = ConfiguracionInstitucional.objects.filter(pk=1, revision=revision).first()
    if actual is None or not actual.logotipo or not RUTA_LOGOTIPO.fullmatch(actual.logotipo.name):
        raise Http404
    if actual.logotipo_mime not in {"image/png", "image/jpeg"}:
        raise Http404
    try:
        archivo = actual.logotipo.storage.open(actual.logotipo.name, "rb")
    except (FileNotFoundError, OSError, ValueError):
        raise Http404 from None
    extension = "png" if actual.logotipo_mime == "image/png" else "jpg"
    respuesta = FileResponse(archivo, content_type=actual.logotipo_mime, filename=f"logotipo-institucional.{extension}")
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Content-Security-Policy"] = "default-src 'none'; sandbox"
    respuesta["Cache-Control"] = "public, max-age=86400, immutable"
    return respuesta
