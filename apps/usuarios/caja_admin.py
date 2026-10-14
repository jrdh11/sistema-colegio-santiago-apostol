"""Consulta técnica de autorizaciones, sin modificaciones ni borrado de evidencia."""

from django.contrib import admin

from apps.estudiantes.admin import ConsultaTecnicaAdmin
from .caja import HabilitacionCaja


@admin.register(HabilitacionCaja)
class HabilitacionCajaAdmin(ConsultaTecnicaAdmin):
    list_display = ("identificador", "usuario", "tipo_cobro", "habilitada", "permite_anulaciones", "fecha", "autorizado_por")
    list_filter = ("tipo_cobro", "habilitada", "permite_anulaciones", "fecha")
    search_fields = ("identificador", "usuario__username")
    list_select_related = ("usuario", "autorizado_por")
    readonly_fields = tuple(field.name for field in HabilitacionCaja._meta.fields)
