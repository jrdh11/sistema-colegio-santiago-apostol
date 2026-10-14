"""Auditoría técnica de solo lectura; la autoridad institucional no se sustituye."""

from django.contrib import admin

from .anulacion_models import NotificacionAnulacion, ReversionPago, SolicitudAnulacionPago
from .mensual_admin import ConsultaMensualAdmin


@admin.register(SolicitudAnulacionPago)
class SolicitudAnulacionPagoAdmin(ConsultaMensualAdmin):
    list_display = ("identificador", "tipo_pago", "monto", "estado", "fecha_solicitud", "fecha_resolucion")
    list_filter = ("estado", "inscripcion__ciclo_escolar")
    list_select_related = ("inscripcion__ciclo_escolar", "solicitante", "resuelto_por")
    search_fields = ("identificador",)


@admin.register(ReversionPago)
class ReversionPagoAdmin(ConsultaMensualAdmin):
    list_display = ("referencia", "tipo_pago", "monto", "fecha_confirmacion", "ejecutado_por", "autorizado_por")
    list_filter = ("inscripcion__ciclo_escolar", "fecha_confirmacion")
    list_select_related = ("inscripcion__ciclo_escolar", "ejecutado_por", "autorizado_por")
    search_fields = ("referencia", "identificador")


@admin.register(NotificacionAnulacion)
class NotificacionAnulacionAdmin(ConsultaMensualAdmin):
    list_display = ("tipo", "fecha", "leida")
    list_filter = ("tipo", "leida")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(destinatario=request.user)

    def has_view_permission(self, request, obj=None):
        return bool(super().has_view_permission(request, obj) and (obj is None or obj.destinatario_id == request.user.pk))
