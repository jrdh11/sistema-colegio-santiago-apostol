from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(TechnicalSuperuserAdminMixin, UserAdmin):
    """Administra usuarios, grupos y permisos con los formularios de Django."""
