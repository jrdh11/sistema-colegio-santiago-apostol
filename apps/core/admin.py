"""Administración de grupos nativos, reservada al superusuario técnico."""

from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin
from django.contrib.auth.models import Group

from .admin_security import TechnicalSuperuserAdminMixin
from .models import ConfiguracionInstitucional

admin.site.unregister(Group)


@admin.register(Group)
class InstitutionalGroupAdmin(TechnicalSuperuserAdminMixin, GroupAdmin):
    """Impide que un usuario staff se conceda roles institucionales desde Admin."""


@admin.register(ConfiguracionInstitucional)
class ConfiguracionInstitucionalAdmin(TechnicalSuperuserAdminMixin, admin.ModelAdmin):
    list_display = ("nombre", "fecha_actualizacion", "actualizado_por")
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        # ModelAdmin normalmente agrega una transacción exterior. El servicio
        # coordina su propio commit durable y la compensación del archivo.
        from django.core.exceptions import PermissionDenied
        from django.http import Http404
        from .identidad_views import configuracion_institucional

        if not self._technical_access(request):
            raise PermissionDenied
        if object_id != "1":
            raise Http404
        return configuracion_institucional(request, via_admin=True)
