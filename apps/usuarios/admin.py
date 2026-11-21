from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.urls import reverse
from django.utils.html import format_html

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(TechnicalSuperuserAdminMixin, UserAdmin):
    """Administra usuarios, grupos y permisos con los formularios de Django."""

    fieldsets = UserAdmin.fieldsets + (
        ("Credenciales institucionales", {"fields": ("debe_cambiar_password",)}),
        ("Permisos institucionales", {"fields": ("enlace_permisos",)}),
    )
    readonly_fields = UserAdmin.readonly_fields + ("enlace_permisos",)
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Credenciales institucionales", {"fields": ("debe_cambiar_password",)}),
    )

    @admin.display(description="Lista unificada")
    def enlace_permisos(self, obj):
        if not obj.pk:
            return "Guarda primero la cuenta."
        return format_html('<a href="{}">Consultar y configurar permisos individuales</a>',
                           reverse("personal:permisos", args=[obj.pk]))


from . import caja_admin  # noqa: E402, F401
