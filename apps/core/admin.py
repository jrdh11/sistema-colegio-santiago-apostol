"""Administración de grupos nativos, reservada al superusuario técnico."""

from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin
from django.contrib.auth.models import Group

from .admin_security import TechnicalSuperuserAdminMixin

admin.site.unregister(Group)


@admin.register(Group)
class InstitutionalGroupAdmin(TechnicalSuperuserAdminMixin, GroupAdmin):
    """Impide que un usuario staff se conceda roles institucionales desde Admin."""
