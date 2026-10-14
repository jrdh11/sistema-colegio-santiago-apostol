"""La recepción de efectivo exige un permiso realmente asignado."""

from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.core.role_catalog import PERMISSION_APP_LABEL, PERMISSION_MODEL
from apps.usuarios.caja import HabilitacionCaja, tiene_habilitacion_caja


def puede_consultar_pagos(actor):
    return has_institutional_permission(actor, "usuarios.consultar_pagos")


def puede_registrar_cobro(actor):
    """El acceso técnico de superusuario no habilita por sí solo una caja."""
    if not is_active_authenticated(actor) or not tiene_habilitacion_caja(actor):
        return False
    filtros = {
        "content_type__app_label": PERMISSION_APP_LABEL,
        "content_type__model": PERMISSION_MODEL,
        "codename": "registrar_cobro_inscripcion",
    }
    return bool(
        actor.user_permissions.filter(**filtros).exists()
        or actor.groups.filter(**{f"permissions__{nombre}": valor for nombre, valor in filtros.items()}).exists()
    )


def puede_registrar_mensualidad(actor):
    """Cobrar inscripción nunca habilita por sí solo el cobro de mensualidades."""
    return bool(
        is_active_authenticated(actor)
        and tiene_habilitacion_caja(actor, HabilitacionCaja.TipoCobro.MENSUALIDAD)
        and actor.user_permissions.filter(
            content_type__app_label=PERMISSION_APP_LABEL,
            content_type__model=PERMISSION_MODEL,
            codename="registrar_cobro_mensualidad",
        ).exists()
    )


def puede_solicitar_parcialidad(actor):
    return bool(
        puede_registrar_mensualidad(actor)
        and actor.user_permissions.filter(
            content_type__app_label=PERMISSION_APP_LABEL,
            content_type__model=PERMISSION_MODEL,
            codename="solicitar_mensualidad_parcial",
        ).exists()
    )
