from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(TechnicalSuperuserAdminMixin, UserAdmin):
    """Administra usuarios, grupos y permisos con los formularios de Django."""

    fieldsets = UserAdmin.fieldsets + (
        ("Credenciales institucionales", {"fields": ("debe_cambiar_password",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Credenciales institucionales", {"fields": ("debe_cambiar_password",)}),
    )


from . import caja_admin  # noqa: E402, F401
