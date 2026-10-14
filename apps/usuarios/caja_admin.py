"""Consulta técnica de autorizaciones, sin modificaciones ni borrado de evidencia."""

from django.contrib import admin

from apps.estudiantes.admin import ConsultaTecnicaAdmin
from .caja import HabilitacionCaja


@admin.register(HabilitacionCaja)
class HabilitacionCajaAdmin(ConsultaTecnicaAdmin):
    list_display = ("identificador", "usuario", "habilitada", "fecha", "autorizado_por")
    list_filter = ("habilitada", "fecha")
    search_fields = ("identificador", "usuario__username")
    list_select_related = ("usuario", "autorizado_por")
    readonly_fields = tuple(field.name for field in HabilitacionCaja._meta.fields)
