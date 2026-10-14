"""Consulta técnica; ningún pago puede alterarse desde Django Admin."""

from django.contrib import admin

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .models import PagoInscripcion


@admin.register(PagoInscripcion)
class PagoInscripcionAdmin(TechnicalSuperuserAdminMixin, admin.ModelAdmin):
    list_display = ("referencia", "inscripcion", "monto", "fecha_confirmacion", "recibido_por", "estado")
    list_filter = ("inscripcion__ciclo_escolar", "estado", "metodo", "fecha_confirmacion")
    search_fields = ("referencia", "inscripcion__estudiante__numero_expediente", "inscripcion__estudiante__nombres", "inscripcion__estudiante__apellidos")
    list_select_related = ("inscripcion__estudiante", "inscripcion__ciclo_escolar", "recibido_por")
    readonly_fields = tuple(field.name for field in PagoInscripcion._meta.fields)
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


from . import mensual_admin  # noqa: E402,F401
from . import anulacion_admin  # noqa: E402,F401
from . import caja_admin  # noqa: E402,F401
