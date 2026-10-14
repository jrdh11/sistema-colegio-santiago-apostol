"""Consulta técnica de datos sensibles, sin rutas de edición alternativas."""

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from apps.core.admin_security import TechnicalSuperuserAdminMixin
from .models import Encargado, Estudiante, EstudianteEncargado


class ConsultaTecnicaAdmin(TechnicalSuperuserAdminMixin, admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Estudiante)
class EstudianteAdmin(ConsultaTecnicaAdmin):
    list_display = ("codigo_expediente", "nombres", "apellidos", "fecha_nacimiento")
    search_fields = ("nombres", "apellidos", "codigo_personal", "numero_expediente")
    fields = ("numero_expediente", "nombres", "apellidos", "fecha_nacimiento", "edad", "sexo", "codigo_personal", "fotografia_privada", "posee_telefono_propio", "telefono_propio", "direccion", "creado_en", "actualizado_en")
    readonly_fields = fields

    @admin.display(description="Fotografía")
    def fotografia_privada(self, obj):
        if not obj.fotografia:
            return "—"
        return format_html('<a href="{}">Consultar fotografía privada</a>', reverse("estudiantes:foto", args=[obj.numero_expediente]))


@admin.register(Encargado)
class EncargadoAdmin(ConsultaTecnicaAdmin):
    list_display = ("nombres", "apellidos", "creado_en")
    search_fields = ("nombres", "apellidos")


@admin.register(EstudianteEncargado)
class EstudianteEncargadoAdmin(ConsultaTecnicaAdmin):
    list_display = ("estudiante", "encargado", "parentesco", "principal")
    list_filter = ("parentesco", "principal")
    search_fields = ("estudiante__nombres", "estudiante__apellidos", "encargado__nombres", "encargado__apellidos")
    list_select_related = ("estudiante", "encargado")
