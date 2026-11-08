"""Validación para una futura interfaz de delegación; no asigna permisos hoy."""

from django.core.exceptions import PermissionDenied

from .modules import DASHBOARD_MODULES
from .permissions import has_institutional_permission, is_active_authenticated
from .role_catalog import PERMISSIONS_BY_IDENTIFIER, ROLE_PERMISSIONS, TEACHER


def can_delegate_teacher_access(actor, teacher, identifier):
    """Permite únicamente consultas académicas declaradas y módulos funcionales."""
    definition = PERMISSIONS_BY_IDENTIFIER.get(identifier)
    if (
        definition is None or not definition.delegable_to_teacher
        or not is_active_authenticated(actor) or not is_active_authenticated(teacher)
        or not actor.pk or not teacher.pk or actor.pk == teacher.pk
        or teacher.is_staff or teacher.is_superuser
    ):
        return False
    if not teacher.groups.filter(name=TEACHER).exists():
        return False
    if teacher.groups.filter(name__in=set(ROLE_PERMISSIONS) - {TEACHER}).exists():
        return False
    if not has_institutional_permission(actor, "usuarios.habilitar_acceso_docentes"):
        return False
    if not has_institutional_permission(actor, identifier):
        return False
    if identifier == "usuarios.aprobar_cierre_caja":
        return True
    return any(
        module.key == definition.module_key and module.enabled and module.url_name
        and module.permission == identifier
        for module in DASHBOARD_MODULES
    )


def require_teacher_delegation(actor, teacher, identifier):
    """Invocar en el servidor antes de una futura asignación controlada."""
    if not can_delegate_teacher_access(actor, teacher, identifier):
        raise PermissionDenied
