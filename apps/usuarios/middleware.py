"""Controles de sesión y acceso a las vistas privadas."""

import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.deprecation import MiddlewareMixin
from .familia_access import tipo_contexto

from .privacy import CredencialesExceptionReporterFilter


ULTIMA_ACTIVIDAD = "_csa_ultima_actividad"


class InactividadSesionMiddleware:
    """Caduca la sesión antes de CSRF y de cualquier operación privada."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated:
            return self.get_response(request)

        ahora = time.time()
        ultima = request.session.get(ULTIMA_ACTIVIDAD)
        if not isinstance(ultima, (int, float)) or ahora - ultima >= settings.CSA_SESSION_IDLE_SECONDS:
            logout(request)
            if request.headers.get("Sec-Fetch-Mode") == "cors" or request.headers.get("X-Requested-With") == "XMLHttpRequest":
                respuesta = JsonResponse({"sesion_expirada": True}, status=401)
            else:
                respuesta = redirect(f'{reverse("usuarios:login")}?sesion=expirada')
            add_never_cache_headers(respuesta)
            return respuesta

        respuesta = self.get_response(request)
        modo = request.headers.get("Sec-Fetch-Mode")
        navegacion = modo == "navigate" or (modo is None and "text/html" in request.headers.get("Accept", ""))
        aviso = request.path == reverse("usuarios:actividad") and request.method == "POST"
        if respuesta.status_code < 400 and (navegacion or aviso) and request.user.is_authenticated:
            request.session[ULTIMA_ACTIVIDAD] = time.time()
        add_never_cache_headers(respuesta)
        return respuesta


class CambioPasswordObligatorioMiddleware(MiddlewareMixin):
    permitidas = frozenset({"usuarios:login", "usuarios:logout", "usuarios:cambiar_password", "core:logotipo_institucional"})

    def process_request(self, request):
        if request.path in {"/login/", "/cambiar-contrasena/", "/configuracion-institucional/"} or request.path.startswith(("/usuarios/", "/correcciones/", "/pagos/", "/inscripciones/", "/documentacion/", "/admin/core/configuracioninstitucional/")):
            request.exception_reporter_filter = CredencialesExceptionReporterFilter()
            request.sensitive_post_parameters = "__ALL__"

    def process_view(self, request, view_func, view_args, view_kwargs):
        usuario = request.user
        ruta = request.resolver_match
        if (
            usuario.is_authenticated and usuario.debe_cambiar_password
            and (ruta is None or ruta.view_name not in self.permitidas)
        ):
            respuesta = redirect("usuarios:cambiar_password")
            add_never_cache_headers(respuesta)
            return respuesta
        if (
            usuario.is_authenticated and usuario.is_staff and not usuario.is_superuser
            and ruta and ruta.app_name == "admin"
        ):
            raise PermissionDenied
        return None


class ContextoFamiliarMiddleware(MiddlewareMixin):
    """Una cuenta familiar no accede a vistas institucionales por URL directa."""

    permitidas = frozenset({"core:inicio", "core:dashboard", "usuarios:login", "usuarios:logout", "usuarios:mi_password",
                            "usuarios:cambiar_password", "usuarios:cambiar_contexto",
                            "usuarios:detalle_familiar", "core:logotipo_institucional"})

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated or request.user.debe_cambiar_password:
            return None
        contexto = tipo_contexto(request)
        ruta = request.resolver_match
        if contexto in {"FAMILIA", "ESTUDIANTE"} and ruta and ruta.view_name not in self.permitidas:
            raise PermissionDenied
        return None
