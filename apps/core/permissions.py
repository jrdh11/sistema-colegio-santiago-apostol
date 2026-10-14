"""Acceso extensible basado en permisos nativos, incluidas asignaciones a grupos."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def can_access_module(user, module):
    """Deniega módulos deshabilitados o sin ruta y permiso configurados."""
    return bool(
        user.is_authenticated
        and user.is_active
        and module.enabled
        and module.url_name
        and module.permission
        and user.has_perm(module.permission)
    )


def module_access_required(module):
    """Aplicar a las vistas de futuros módulos, además del control de su tarjeta."""
    def decorator(view):
        @login_required
        @wraps(view)
        def guarded_view(request, *args, **kwargs):
            if not can_access_module(request.user, module):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return guarded_view

    return decorator
