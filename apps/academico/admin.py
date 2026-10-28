from django.contrib import admin

from apps.core.admin_security import TechnicalSuperuserAdminMixin

from .forms import NivelEducativoAdminForm
from .models import CicloEscolar, Jornada, NivelEducativo, Carrera, Grado, OfertaAcademica, TarifaAcademica


class AcademicoAdmin(TechnicalSuperuserAdminMixin, admin.ModelAdmin):
    """Sin bajas destructivas ni concesiones a personal ordinario."""

    actions = None

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CicloEscolar)
class CicloEscolarAdmin(AcademicoAdmin):
    list_display = ("anio", "activo", "fecha_inicio", "fecha_fin", "mes_inicio_mensualidades", "mes_fin_mensualidades")
    list_filter = ("activo",)
    search_fields = ("anio",)
    ordering = ("-anio",)

    def get_readonly_fields(self, request, obj=None):
        calendario = ("fecha_limite_ordinaria", "fecha_limite_traslado", "calendario_validado", "referencia_calendario")
        return calendario + (("anio", "mes_inicio_mensualidades", "mes_fin_mensualidades") if obj and obj.ofertas.exists() else ())


@admin.register(Jornada)
class JornadaAdmin(AcademicoAdmin):
    list_display = ("nombre", "codigo", "activo")
    list_filter = ("activo",)
    search_fields = ("nombre", "codigo")
    ordering = ("nombre",)

    def get_readonly_fields(self, request, obj=None):
        return ("codigo",) if obj and obj.ofertas.exists() else ()


@admin.register(NivelEducativo)
class NivelEducativoAdmin(AcademicoAdmin):
    form = NivelEducativoAdminForm
    list_display = ("nombre", "orden", "requiere_carrera", "activo")
    list_filter = ("activo", "requiere_carrera", "jornadas_permitidas")
    search_fields = ("nombre", "codigo")
    ordering = ("orden", "nombre")
    filter_horizontal = ("jornadas_permitidas",)

    def get_readonly_fields(self, request, obj=None):
        return ("codigo", "requiere_carrera") if obj and obj.ofertas.exists() else ()


@admin.register(Carrera)
class CarreraAdmin(AcademicoAdmin):
    list_display = ("nombre", "nivel", "duracion_anios", "ordinal_inicial", "activo")
    list_filter = ("nivel", "activo", "duracion_anios")
    search_fields = ("nombre", "codigo", "nivel__nombre")
    ordering = ("nivel__orden", "nombre")
    autocomplete_fields = ("nivel",)
    list_select_related = ("nivel",)

    def get_readonly_fields(self, request, obj=None):
        return ("codigo", "nivel", "duracion_anios", "ordinal_inicial") if obj and obj.ofertas.exists() else ()


@admin.register(Grado)
class GradoAdmin(AcademicoAdmin):
    list_display = ("nombre", "nivel", "ordinal", "orden", "activo")
    list_filter = ("nivel", "activo")
    search_fields = ("nombre", "codigo", "nivel__nombre")
    ordering = ("nivel__orden", "orden")
    autocomplete_fields = ("nivel",)
    list_select_related = ("nivel",)

    def get_readonly_fields(self, request, obj=None):
        return ("codigo", "ordinal", "nivel") if obj and obj.ofertas.exists() else ()


@admin.register(OfertaAcademica)
class OfertaAcademicaAdmin(AcademicoAdmin):
    list_display = ("ciclo_escolar", "jornada", "nivel", "carrera", "grado", "disponible")
    list_filter = ("ciclo_escolar", "jornada", "nivel", "carrera", "disponible")
    search_fields = ("ciclo_escolar__anio", "jornada__nombre", "nivel__nombre", "carrera__nombre", "grado__nombre")
    ordering = ("-ciclo_escolar__anio", "jornada__nombre", "nivel__orden", "carrera__nombre", "grado__orden")
    autocomplete_fields = ("ciclo_escolar", "jornada", "nivel", "carrera", "grado")
    list_select_related = ("ciclo_escolar", "jornada", "nivel", "carrera", "grado")

    def get_readonly_fields(self, request, obj=None):
        return ("ciclo_escolar", "jornada", "nivel", "carrera", "grado") if obj and obj.tarifas.exists() else ()


@admin.register(TarifaAcademica)
class TarifaAcademicaAdmin(AcademicoAdmin):
    """Tarifas de consulta: futuras revisiones requieren un servicio autorizado."""

    list_display = ("oferta", "revision", "inscripcion", "mensualidad", "moneda", "activo")
    list_filter = ("activo", "oferta__ciclo_escolar", "oferta__jornada", "oferta__nivel", "oferta__carrera")
    search_fields = ("oferta__ciclo_escolar__anio", "oferta__carrera__nombre", "oferta__grado__nombre", "oferta__nivel__nombre")
    ordering = ("oferta__ciclo_escolar__anio", "oferta__nivel__orden", "oferta__grado__orden", "-revision")
    list_select_related = ("oferta__ciclo_escolar", "oferta__jornada", "oferta__nivel", "oferta__carrera", "oferta__grado")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
