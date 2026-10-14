"""Autoridad institucional y alcance de cada operación sobre personal ordinario."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Count, OuterRef, Q, Subquery

from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER

from .caja import CODIGOS_PERMISOS_CAJA, HabilitacionCaja, ultima_habilitacion_caja


OPERACIONES_PERSONAL = {
    "consultar": "usuarios.consultar_personal_autorizado",
    "crear": "usuarios.crear_personal_institucional",
    "estado": "usuarios.gestionar_estado_personal",
    "credenciales": "usuarios.restablecer_credenciales_personal",
}
ALCANCE_PERSONAL = {
    DIRECTION: (ACADEMIC_COORDINATION, SECRETARIAT, TEACHER),
    ACADEMIC_COORDINATION: (TEACHER,),
}


def autoridad_personal(actor):
    """Un nombramiento ordinario inequívoco; el acceso técnico no lo sustituye."""
    if not is_active_authenticated(actor) or actor.is_staff or actor.is_superuser:
        return None
    grupos = tuple(actor.groups.values_list("name", flat=True))
    return grupos[0] if len(grupos) == 1 and grupos[0] in ALCANCE_PERSONAL else None


def roles_permitidos(actor):
    return ALCANCE_PERSONAL.get(autoridad_personal(actor), ())


def rol_personal(objetivo):
    """Las cuentas técnicas, mixtas o con permisos especiales quedan protegidas."""
    if not objetivo.pk or objetivo.is_staff or objetivo.is_superuser:
        return None
    grupos = tuple(objetivo.groups.values_list("name", flat=True))
    if len(grupos) != 1:
        return None
    permisos = set(objetivo.user_permissions.values_list(
        "content_type__app_label", "content_type__model", "codename",
    ))
    if permisos:
        permitidos = {("usuarios", "usuario", codigo) for codigo in CODIGOS_PERMISOS_CAJA}
        ultima = ultima_habilitacion_caja(objetivo)
        if grupos[0] != SECRETARIAT or not permisos <= permitidos or not ultima or not ultima.habilitada:
            return None
    return grupos[0]


def puede_habilitar_caja(actor, objetivo=None):
    """Dirección delega exclusivamente cobro de inscripción a Secretaría ordinaria."""
    if autoridad_personal(actor) != DIRECTION:
        return False
    if not (
        has_institutional_permission(actor, "usuarios.consultar_personal_autorizado")
        and has_institutional_permission(actor, "usuarios.gestionar_estado_personal")
        and has_institutional_permission(actor, "usuarios.consultar_pagos")
    ):
        return False
    return bool(objetivo is None or (
        objetivo.pk != actor.pk and rol_personal(objetivo) == SECRETARIAT
    ))


def exigir_habilitacion_caja(actor, objetivo=None):
    if not puede_habilitar_caja(actor, objetivo):
        raise PermissionDenied


def puede_administrar_personal(actor, operacion, objetivo=None, rol=None, *, activo=None):
    permiso = OPERACIONES_PERSONAL.get(operacion)
    alcance = roles_permitidos(actor)
    if not permiso or not alcance or not has_institutional_permission(actor, permiso):
        return False
    if operacion == "crear":
        return bool(
            objetivo is None and (rol is None or rol in alcance)
            and (rol != TEACHER or has_institutional_permission(actor, "usuarios.habilitar_acceso_docentes"))
        )
    if rol is not None:
        return False
    if objetivo is None:
        return True
    rol_objetivo = rol_personal(objetivo)
    if objetivo.pk == actor.pk or rol_objetivo not in alcance:
        return False
    # Dar acceso inicial a un docente exige también la autorización existente;
    # no implica concederle permisos de consulta o de escritura en módulos.
    activar = not objetivo.is_active if activo is None else activo
    return bool(
        operacion != "estado" or rol_objetivo != TEACHER or not activar
        or has_institutional_permission(actor, "usuarios.habilitar_acceso_docentes")
    )


def exigir_administracion_personal(actor, operacion, objetivo=None, rol=None, *, activo=None):
    if not puede_administrar_personal(actor, operacion, objetivo, rol, activo=activo):
        raise PermissionDenied


def personal_autorizado(actor):
    """Aplica en SQL el mismo alcance que se vuelve a verificar al escribir."""
    exigir_administracion_personal(actor, "consultar")
    return (
        get_user_model().objects.annotate(
            total_grupos=Count("groups", distinct=True),
            total_permisos_directos=Count("user_permissions", distinct=True),
            permisos_fuera_caja=Count(
                "user_permissions", distinct=True,
                filter=~Q(
                    user_permissions__content_type__app_label="usuarios",
                    user_permissions__content_type__model="usuario",
                    user_permissions__codename__in=CODIGOS_PERMISOS_CAJA,
                ),
            ),
            caja_vigente=Subquery(
                HabilitacionCaja.objects.filter(usuario_id=OuterRef("pk"))
                .order_by("-pk").values("habilitada")[:1],
            ),
        )
        .filter(
            is_staff=False, is_superuser=False, total_grupos=1,
            groups__name__in=roles_permitidos(actor),
        )
        .filter(
            Q(total_permisos_directos=0)
            | Q(permisos_fuera_caja=0, caja_vigente=True, groups__name=SECRETARIAT),
        )
        .exclude(pk=actor.pk)
        .prefetch_related("groups")
        .order_by("last_name", "first_name", "username", "pk")
    )
