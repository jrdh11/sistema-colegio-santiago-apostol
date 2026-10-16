"""Consulta técnica sin edición libre de requisitos, fichas ni auditoría."""

from django.contrib import admin

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .models import DocumentoInscripcion, HistorialDocumento, ListaDocumental, RequisitoDocumental, TipoDocumento


class ConsultaDocumentalAdmin(TechnicalSuperuserAdminMixin, admin.ModelAdmin):
    actions = None

    def get_readonly_fields(self, request, obj=None):
        return tuple(campo.name for campo in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TipoDocumento)
class TipoDocumentoAdmin(ConsultaDocumentalAdmin):
    list_display = ("codigo", "nombre", "ambito", "activo", "orden", "version")
    list_filter = ("ambito", "activo")
    search_fields = ("codigo", "nombre")


@admin.register(RequisitoDocumental)
class RequisitoDocumentalAdmin(ConsultaDocumentalAdmin):
    list_display = ("tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado", "condicion", "obligatorio", "version", "vigente")
    list_filter = ("ciclo_escolar", "vigente", "condicion", "obligatorio")
    list_select_related = ("tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado")
    search_fields = ("tipo_documento__codigo", "tipo_documento__nombre")


@admin.register(ListaDocumental)
class ListaDocumentalAdmin(ConsultaDocumentalAdmin):
    list_display = ("identificador", "inscripcion", "configurada", "fecha_creacion", "fecha_configuracion")
    list_filter = ("configurada", "inscripcion__ciclo_escolar")
    list_select_related = ("inscripcion__estudiante", "inscripcion__ciclo_escolar")
    search_fields = ("identificador",)


@admin.register(DocumentoInscripcion)
class DocumentoInscripcionAdmin(ConsultaDocumentalAdmin):
    list_display = ("nombre_snapshot", "lista", "estado", "obligatorio", "fecha_recepcion", "verificado_por")
    list_filter = ("estado", "obligatorio", "ambito_snapshot")
    list_select_related = ("lista", "verificado_por")
    search_fields = ("nombre_snapshot", "identificador")


@admin.register(HistorialDocumento)
class HistorialDocumentoAdmin(ConsultaDocumentalAdmin):
    list_display = ("documento", "version", "estado_anterior", "estado_posterior", "fecha", "actor")
    list_filter = ("estado_posterior", "fecha")
    list_select_related = ("documento", "actor")
    search_fields = ("identificador",)
