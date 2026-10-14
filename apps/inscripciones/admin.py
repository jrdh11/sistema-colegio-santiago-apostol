"""Consulta técnica de fichas; ningún admin permite eludir el flujo institucional."""

from django.contrib import admin

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .models import Inscripcion


@admin.register(Inscripcion)
class InscripcionAdmin(TechnicalSuperuserAdminMixin, admin.ModelAdmin):
    list_display = ("estudiante", "ciclo_escolar", "oferta", "fecha_registro", "estado")
    list_filter = ("ciclo_escolar", "estado", "oferta__jornada", "oferta__nivel", "oferta__carrera")
    search_fields = ("estudiante__nombres", "estudiante__apellidos", "estudiante__codigo_personal", "estudiante__numero_expediente")
    list_select_related = ("estudiante", "ciclo_escolar", "oferta__nivel", "oferta__grado", "oferta__carrera")
    ordering = ("-fecha_registro",)
    actions = None
    readonly_fields = tuple(field.name for field in Inscripcion._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
