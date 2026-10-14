"""Consulta técnica, sin edición de obligaciones, autorizaciones o pagos."""

from django.contrib import admin

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .mensual_models import Mensualidad, NotificacionMensualidad, PagoMensualidad, SolicitudParcialMensualidad


class ConsultaMensualAdmin(TechnicalSuperuserAdminMixin, admin.ModelAdmin):
    actions = None

    def get_readonly_fields(self, request, obj=None):
        return tuple(campo.name for campo in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Mensualidad)
class MensualidadAdmin(ConsultaMensualAdmin):
    list_display = ("identificador", "inscripcion", "ciclo_escolar", "mes", "importe_historico", "habilitada", "fecha_vencimiento")
    list_filter = ("ciclo_escolar", "mes", "habilitada")
    list_select_related = ("inscripcion__estudiante", "inscripcion__ciclo_escolar", "ciclo_escolar")
    search_fields = ("identificador", "inscripcion__estudiante__nombres", "inscripcion__estudiante__apellidos")


@admin.register(SolicitudParcialMensualidad)
class SolicitudParcialMensualidadAdmin(ConsultaMensualAdmin):
    list_display = ("identificador", "mensualidad", "monto", "estado", "fecha_solicitud", "vigente_hasta")
    list_filter = ("estado", "mensualidad__ciclo_escolar", "mensualidad__mes")
    list_select_related = ("mensualidad__ciclo_escolar", "solicitante", "resuelto_por")
    search_fields = ("identificador",)


@admin.register(PagoMensualidad)
class PagoMensualidadAdmin(ConsultaMensualAdmin):
    list_display = ("referencia", "mensualidad", "monto", "fecha_confirmacion", "recibido_por")
    list_filter = ("mensualidad__ciclo_escolar", "mensualidad__mes", "fecha_confirmacion")
    list_select_related = ("mensualidad__ciclo_escolar", "recibido_por")
    search_fields = ("referencia", "identificador")


@admin.register(NotificacionMensualidad)
class NotificacionMensualidadAdmin(ConsultaMensualAdmin):
    list_display = ("tipo", "fecha", "leida")
    list_filter = ("tipo", "leida")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(destinatario=request.user)

    def has_view_permission(self, request, obj=None):
        return bool(super().has_view_permission(request, obj) and (obj is None or obj.destinatario_id == request.user.pk))
