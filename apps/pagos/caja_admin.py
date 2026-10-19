"""La consulta técnica nunca habilita aperturas, conteos ni cierres."""

from django.contrib import admin

from .caja_models import ArqueoCaja, CajaInstitucional, DetalleDenominacionArqueo, JornadaCaja, MovimientoCaja
from .mensual_admin import ConsultaMensualAdmin
from .custodia_models import ConciliacionEntregaCaja, DetalleDenominacionConteo, EventoCustodiaCaja, HistorialOperacionCaja, OperacionConteoCaja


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


@admin.register(OperacionConteoCaja)
class OperacionConteoCajaAdmin(ConsultaMensualAdmin):
    list_display = ("identificador", "jornada", "tipo", "estado", "iniciado_por", "receptor", "total_contado", "fecha_inicio")
    list_filter = ("tipo", "estado", "jornada__fecha_operativa")
    list_select_related = ("jornada", "iniciado_por", "receptor")
    search_fields = ("identificador",)


@admin.register(DetalleDenominacionConteo)
class DetalleDenominacionConteoAdmin(ConsultaMensualAdmin):
    list_display = ("operacion", "tipo", "denominacion", "cantidad", "subtotal")
    list_select_related = ("operacion",)


@admin.register(HistorialOperacionCaja)
class HistorialOperacionCajaAdmin(ConsultaMensualAdmin):
    list_display = ("operacion", "estado_anterior", "estado_nuevo", "actor", "fecha")
    list_select_related = ("operacion", "actor")


@admin.register(EventoCustodiaCaja)
class EventoCustodiaCajaAdmin(ConsultaMensualAdmin):
    list_display = ("jornada", "tipo", "responsable", "registrado_por", "fecha")
    list_select_related = ("jornada", "responsable", "registrado_por")


@admin.register(ConciliacionEntregaCaja)
class ConciliacionEntregaCajaAdmin(ConsultaMensualAdmin):
    list_display = ("identificador", "operacion", "registrado_por", "fecha", "total_posterior")
    list_select_related = ("operacion", "registrado_por")
