"""Bloquea cualquier vista privada hasta sustituir la contraseña temporal."""

from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied
from django.utils.cache import add_never_cache_headers
from django.utils.deprecation import MiddlewareMixin
from .familia_access import tipo_contexto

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
