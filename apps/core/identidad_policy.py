"""La autoridad institucional y la administración técnica tienen accesos separados."""

from .permissions import has_institutional_permission, is_active_authenticated


def puede_configurar_identidad(actor):
    return bool(
        actor is not None and not actor.is_staff and not actor.is_superuser
        and has_institutional_permission(actor, "usuarios.configurar_identidad_institucional")
    )


def puede_configurar_identidad_tecnica(actor):
    return bool(
        actor is not None and is_active_authenticated(actor)
        and actor.is_staff and actor.is_superuser
    )
