"""Bloquea cualquier vista privada hasta sustituir la contraseña temporal."""

from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied
from django.utils.cache import add_never_cache_headers
from django.utils.deprecation import MiddlewareMixin

from .privacy import CredencialesExceptionReporterFilter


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
