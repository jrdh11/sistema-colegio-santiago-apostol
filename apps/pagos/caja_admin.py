"""La consulta técnica nunca habilita aperturas, conteos ni cierres."""

from django.contrib import admin

from .caja_models import ArqueoCaja, CajaInstitucional, DetalleDenominacionArqueo, JornadaCaja, MovimientoCaja
from .mensual_admin import ConsultaMensualAdmin


@admin.register(CajaInstitucional)
class CajaInstitucionalAdmin(ConsultaMensualAdmin):
    list_display = ("nombre", "moneda", "activa")


@admin.register(JornadaCaja)
class JornadaCajaAdmin(ConsultaMensualAdmin):
    list_display = ("fecha_operativa", "secuencia", "estado", "fondo_inicial", "abierta_por", "cerrada_por")
    list_filter = ("estado", "fecha_operativa")
    list_select_related = ("abierta_por", "cerrada_por")
    search_fields = ("identificador",)


@admin.register(MovimientoCaja)
class MovimientoCajaAdmin(ConsultaMensualAdmin):
    list_display = ("referencia", "jornada", "tipo_pago", "monto", "fecha", "recibido_por")
    list_filter = ("jornada__fecha_operativa",)
    list_select_related = ("jornada", "recibido_por")
    search_fields = ("referencia", "identificador")


@admin.register(ArqueoCaja)
class ArqueoCajaAdmin(ConsultaMensualAdmin):
    list_display = ("jornada", "version", "total_contado", "efectivo_esperado", "diferencia", "contado_por", "fecha")
    list_filter = ("jornada__fecha_operativa",)
    list_select_related = ("jornada", "contado_por")
    search_fields = ("identificador",)


@admin.register(DetalleDenominacionArqueo)
class DetalleDenominacionArqueoAdmin(ConsultaMensualAdmin):
    list_display = ("arqueo", "tipo", "denominacion", "cantidad", "subtotal")
    list_filter = ("tipo", "arqueo__jornada__fecha_operativa")
    list_select_related = ("arqueo__jornada",)
