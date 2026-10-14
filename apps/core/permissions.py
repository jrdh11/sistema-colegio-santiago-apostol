"""Acceso extensible basado en permisos nativos, incluidas asignaciones a grupos."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .role_catalog import PERMISSION_APP_LABEL, PERMISSION_MODEL, PERMISSIONS_BY_IDENTIFIER


def is_active_authenticated(user):
    return bool(
        user.is_authenticated and user.is_active and user.pk
        and not getattr(user, "debe_cambiar_password", False)
    )


def active_login_required(view):
    """Exige sesión y estado activo, incluso con un backend futuro distinto."""
    @login_required
    @wraps(view)
    def guarded_view(request, *args, **kwargs):
        if not request.user.is_active:
            raise PermissionDenied
        if getattr(request.user, "debe_cambiar_password", False):
            return redirect("usuarios:cambiar_password")
        return view(request, *args, **kwargs)

    return guarded_view


def has_institutional_permission(user, identifier):
    """Las autoridades institucionales se verifican antes del permiso nativo."""
    definition = PERMISSIONS_BY_IDENTIFIER.get(identifier)
    if definition is None or not is_active_authenticated(user):
        return False
    if definition.required_roles:
        if not user.groups.filter(name__in=definition.required_roles).exists():
            return False
        # Una autoridad requiere una asignación real; el bypass del superusuario
        # en has_perm no constituye por sí mismo un nombramiento ni un permiso.
        filters = {
            "content_type__app_label": PERMISSION_APP_LABEL,
            "content_type__model": PERMISSION_MODEL,
            "codename": definition.codename,
        }
        return bool(
            user.user_permissions.filter(**filters).exists()
            or user.groups.filter(**{
                f"permissions__{name}": value for name, value in filters.items()
            }).exists()
        )
    return user.has_perm(identifier)


def institutional_permission_required(identifier):
    """Protege futuras operaciones, incluidas aprobaciones financieras."""
    def decorator(view):
        @active_login_required
        @wraps(view)
        def guarded_view(request, *args, **kwargs):
            if not has_institutional_permission(request.user, identifier):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return guarded_view

    return decorator


def can_authorize_correction(user, requested_by):
    """Separación de funciones: quien solicita no autoriza su propia corrección."""
    return bool(
        user.pk and getattr(requested_by, "pk", None) and user.pk != requested_by.pk
        and has_institutional_permission(user, "usuarios.autorizar_correcciones_inscripcion")
    )


def can_access_module(user, module):
    """Deniega módulos deshabilitados o sin ruta y permiso configurados."""
    return bool(
        module.enabled
        and module.url_name
        and module.permission
        and has_institutional_permission(user, module.permission)
    )


def module_access_required(module):
    """Aplicar a las vistas de futuros módulos, además del control de su tarjeta."""
    def decorator(view):
        @active_login_required
        @wraps(view)
        def guarded_view(request, *args, **kwargs):
            if not can_access_module(request.user, module):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return guarded_view

    return decorator
