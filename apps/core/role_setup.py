"""Planificación de solo lectura y aplicación de la matriz institucional."""

from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import CommandError

from .role_catalog import (
    PERMISSION_APP_LABEL,
    PERMISSION_DEFINITIONS,
    PERMISSION_MODEL,
    PERMISSIONS,
    ROLE_PERMISSIONS,
)


def build_role_plan(database):
    # No usar get_for_model: puede crear un ContentType durante un dry-run.
    try:
        content_type = ContentType.objects.using(database).get(
            app_label=PERMISSION_APP_LABEL, model=PERMISSION_MODEL,
        )
    except ContentType.DoesNotExist as error:
        raise CommandError(
            "Falta el ContentType de usuarios.Usuario. Revisa y aplica las migraciones iniciales."
        ) from error
    existing_permissions = {
        item.codename: item
        for item in Permission.objects.using(database).filter(
            content_type=content_type, codename__in=PERMISSIONS,
        )
    }
    permission_changes = []
    for definition in PERMISSION_DEFINITIONS:
        existing = existing_permissions.get(definition.codename)
        if existing is None or existing.name != definition.name:
            permission_changes.append({
                "codename": definition.codename,
                "create": existing is None,
            })
    groups = {
        group.name: group
        for group in Group.objects.using(database).filter(
            name__in=ROLE_PERMISSIONS,
        ).prefetch_related("permissions")
    }
    group_changes = []
    for role, expected in ROLE_PERMISSIONS.items():
        group = groups.get(role)
        assigned = list(group.permissions.all()) if group else []
        managed = {
            permission.codename for permission in assigned
            if permission.content_type_id == content_type.pk and permission.codename in PERMISSIONS
        }
        group_changes.append({
            "role": role,
            "create": group is None,
            "add": sorted(expected - managed),
            "remove": sorted(managed - expected),
            "preserved": len(assigned) - len(managed),
        })
    return {
        "content_type_id": content_type.pk,
        "permissions": permission_changes,
        "groups": group_changes,
    }


def apply_role_plan(plan, database):
    """Invocar dentro de transaction.atomic; preserva grupos y permisos ajenos."""
    permissions = {}
    for definition in PERMISSION_DEFINITIONS:
        permission, _ = Permission.objects.using(database).get_or_create(
            content_type_id=plan["content_type_id"],
            codename=definition.codename,
            defaults={"name": definition.name},
        )
        if permission.name != definition.name:
            permission.name = definition.name
            permission.save(using=database, update_fields=["name"])
        permissions[definition.codename] = permission
    for change in plan["groups"]:
        group, _ = Group.objects.using(database).get_or_create(name=change["role"])
        if change["add"]:
            group.permissions.add(*(permissions[code] for code in change["add"]))
        if change["remove"]:
            group.permissions.remove(*(permissions[code] for code in change["remove"]))
