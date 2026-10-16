"""Acceso documental institucional, separado de la administración técnica."""

from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT


def _roles_institucionales(actor):
    if (
        not is_active_authenticated(actor)
        or getattr(actor, "is_staff", False) or getattr(actor, "is_superuser", False)
    ):
        return frozenset()
    return frozenset(actor.groups.filter(
        name__in=(DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT),
    ).values_list("name", flat=True))


def puede_consultar_documentacion(actor):
    return bool(
        _roles_institucionales(actor)
        and has_institutional_permission(actor, "usuarios.consultar_inscripciones")
    )


def puede_configurar_requisitos(actor, ambito=None):
    roles = _roles_institucionales(actor)
    if not (
        roles & {DIRECTION, ACADEMIC_COORDINATION}
        and has_institutional_permission(actor, "usuarios.configurar_requisitos_documentales")
    ):
        return False
    if ambito is None:
        return True
    if ambito not in {"ACADEMICO", "ADMINISTRATIVO"}:
        return False
    return bool(ambito == "ACADEMICO" or DIRECTION in roles)


def puede_registrar_documentacion(actor):
    return bool(
        puede_consultar_documentacion(actor)
        and has_institutional_permission(actor, "usuarios.registrar_documentacion")
    )


def puede_corregir_documentacion(actor):
    return bool(
        _roles_institucionales(actor) & {DIRECTION, ACADEMIC_COORDINATION}
        and puede_registrar_documentacion(actor)
    )
