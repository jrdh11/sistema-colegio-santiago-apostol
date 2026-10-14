"""Consulta de evidencia para el administrador técnico, sin resolución desde Admin."""

from django.contrib import admin

from apps.estudiantes.admin import ConsultaTecnicaAdmin
from .models import Notificacion, SolicitudCorreccion


@admin.register(SolicitudCorreccion)
class SolicitudCorreccionAdmin(ConsultaTecnicaAdmin):
    list_display = ("identificador", "estado", "fecha_solicitud", "requiere_direccion")
    list_filter = ("estado", "requiere_direccion", "fecha_solicitud")
    search_fields = ("identificador",)
    list_select_related = ("inscripcion", "solicitante", "resuelto_por")
    readonly_fields = tuple(field.name for field in SolicitudCorreccion._meta.fields)


@admin.register(Notificacion)
class NotificacionAdmin(ConsultaTecnicaAdmin):
    list_display = ("tipo", "fecha", "leida")
    list_filter = ("tipo", "leida", "fecha")
    readonly_fields = tuple(field.name for field in Notificacion._meta.fields)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(destinatario=request.user)

    def has_view_permission(self, request, obj=None):
        return bool(
            super().has_view_permission(request, obj)
            and (obj is None or obj.destinatario_id == request.user.pk)
        )
