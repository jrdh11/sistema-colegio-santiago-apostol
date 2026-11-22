"""Consulta técnica de evidencias existentes, sin facultades operativas."""

from django import forms
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.pagos.anulacion_models import ReversionPago, SolicitudAnulacionPago
from apps.pagos.caja_control_models import CorteCaja, EvidenciaDepositoCaja, SolicitudCierreCaja
from apps.pagos.caja_models import ArqueoCaja, JornadaCaja, MovimientoCaja
from apps.pagos.mensual_models import PagoMensualidad
from apps.pagos.models import PagoInscripcion

from .context import dashboard_context
from .permissions import active_login_required


TIPOS = {
    "movimientos": ("Movimientos de Caja", MovimientoCaja, "fecha", "recibido_por", "referencia", "monto", "jornada", None, ("jornada", "recibido_por", "evidencia_deposito", "evidencia_deposito__registrado_por")),
    "cortes": ("Cortes diarios", CorteCaja, "fecha", "registrado_por", "identificador", "total_contado", "jornada", None, ("jornada", "registrado_por")),
    "retiros": ("Retiros bancarios", MovimientoCaja, "fecha", "recibido_por", "referencia", "monto", "jornada", None, ("jornada", "recibido_por", "evidencia_deposito", "evidencia_deposito__registrado_por")),
    "evidencias": ("Evidencias bancarias", EvidenciaDepositoCaja, "fecha_registro", "registrado_por", "identificador", "monto_depositado", "movimiento.jornada", None, ("registrado_por", "movimiento__jornada", "movimiento__recibido_por")),
    "jornadas": ("Aperturas y jornadas", JornadaCaja, "fecha_apertura", "abierta_por", "identificador", "fondo_inicial", None, "cerrada_por", ("abierta_por", "cerrada_por")),
    "arqueos": ("Arqueos", ArqueoCaja, "fecha", "contado_por", "identificador", "total_contado", "jornada", None, ("jornada", "contado_por")),
    "cierres": ("Solicitudes y cierres", SolicitudCierreCaja, "fecha_solicitud", "solicitado_por", "identificador", "arqueo.total_contado", "jornada", "decidido_por", ("jornada", "arqueo", "solicitado_por", "decidido_por")),
    "inscripciones": ("Cobros de inscripción", PagoInscripcion, "fecha_confirmacion", "recibido_por", "referencia", "monto", "movimiento_caja.jornada", None, ("recibido_por", "movimiento_caja__jornada")),
    "mensualidades": ("Cobros de mensualidades", PagoMensualidad, "fecha_confirmacion", "recibido_por", "referencia", "monto", "movimiento_caja.jornada", None, ("recibido_por", "movimiento_caja__jornada")),
    "anulaciones": ("Solicitudes de anulación", SolicitudAnulacionPago, "fecha_solicitud", "solicitante", "identificador", "monto", None, "resuelto_por", ("solicitante", "resuelto_por")),
    "reversiones": ("Reversiones de pago", ReversionPago, "fecha_confirmacion", "ejecutado_por", "referencia", "monto", None, "autorizado_por", ("ejecutado_por", "autorizado_por")),
}


def _estados(tipo):
    if tipo == "movimientos":
        return (("CONFIRMADO", "Cobro registrado"), ("PENDIENTE", "Depósito pendiente"),
                ("COMPROBADO", "Depósito comprobado"), ("REGISTRADO", "Retiro histórico"))
    if tipo == "retiros":
        return (("PENDIENTE", "Pendiente"), ("COMPROBADO", "Comprobado"))
    if tipo == "jornadas":
        return JornadaCaja.Estado.choices
    if tipo == "cierres":
        return SolicitudCierreCaja.Estado.choices
    if tipo == "anulaciones":
        return SolicitudAnulacionPago.Estado.choices
    if tipo in ("inscripciones", "mensualidades"):
        return (("CONFIRMADO", "Confirmado"),)
    return ()


class FiltrosAuditoriaForm(forms.Form):
    tipo = forms.ChoiceField(label="Tipo de operación", choices=[(key, value[0]) for key, value in TIPOS.items()])
    desde = forms.DateField(label="Desde", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    hasta = forms.DateField(label="Hasta", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    responsable = forms.CharField(label="Usuario responsable", max_length=150, required=False)
    estado = forms.ChoiceField(label="Estado", required=False)

    def __init__(self, *args, tipo="movimientos", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["estado"].choices = [("", "Todos")] + list(_estados(tipo))
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control" if not isinstance(field, forms.ChoiceField) else "form-select")

    def clean(self):
        datos = super().clean()
        if datos.get("desde") and datos.get("hasta") and datos["desde"] > datos["hasta"]:
            self.add_error("hasta", "La fecha final no puede ser anterior a la fecha inicial.")
        return datos


def _exigir_tecnico(usuario):
    if not (usuario.is_authenticated and usuario.is_active and usuario.is_staff and usuario.is_superuser):
        raise PermissionDenied


def _valor(objeto, ruta):
    if not ruta:
        return None
    for atributo in ruta.split("."):
        try:
            objeto = getattr(objeto, atributo)
        except (AttributeError, ObjectDoesNotExist):
            return None
        if objeto is None:
            return None
    return objeto


def _consulta(tipo):
    datos = TIPOS[tipo]
    consulta = datos[1].objects.all()
    if tipo == "retiros":
        consulta = consulta.filter(tipo_retiro=MovimientoCaja.TipoRetiro.DEPOSITO)
    return consulta.select_related(*datos[8])


def _filtrar_estado(consulta, tipo, estado):
    if not estado:
        return consulta
    if tipo in ("retiros", "movimientos"):
        if estado == "PENDIENTE":
            return consulta.filter(tipo_retiro="DEPOSITO", evidencia_deposito__isnull=True)
        if estado == "COMPROBADO":
            return consulta.filter(tipo_retiro="DEPOSITO", evidencia_deposito__isnull=False)
        if estado == "CONFIRMADO":
            return consulta.filter(tipo_retiro="")
        return consulta.filter(tipo_retiro="PROVEEDOR")
    return consulta.filter(estado=estado)


def _estado(tipo, registro):
    if tipo in ("retiros", "movimientos"):
        if registro.tipo_retiro == "DEPOSITO":
            return "Comprobado" if _valor(registro, "evidencia_deposito") else "Pendiente"
        return "Retiro registrado" if registro.tipo_retiro else "Cobro registrado"
    if tipo in ("jornadas", "cierres", "anulaciones", "inscripciones", "mensualidades"):
        return registro.get_estado_display()
    return "Ejecutada" if tipo == "reversiones" else "Registrado"


def _tipo_operacion(tipo, registro):
    if tipo != "movimientos":
        return TIPOS[tipo][0]
    if registro.tipo_retiro == "DEPOSITO":
        return "Retiro para depósito"
    if registro.tipo_retiro == "PROVEEDOR":
        return "Retiro a proveedor"
    if registro.pago_inscripcion_id:
        return "Cobro de inscripción"
    if registro.pago_mensualidad_id:
        return "Cobro de mensualidad"
    if registro.pago_evento_id:
        return "Cobro de evento"
    return "Movimiento de Caja"


def _presentar(tipo, registro):
    datos = TIPOS[tipo]
    importe = _valor(registro, datos[5])
    fila = {
        "pk": registro.pk, "tipo": _tipo_operacion(tipo, registro), "fecha": _valor(registro, datos[2]),
        "referencia": _valor(registro, datos[4]), "importe": f"Q{importe:,.2f}" if importe is not None else "—",
        "responsable": _valor(registro, datos[3]), "estado": _estado(tipo, registro),
        "jornada": _valor(registro, datos[6]), "aprobador": _valor(registro, datos[7]),
        "detalles": [],
    }
    if tipo in ("retiros", "movimientos") and registro.tipo_retiro == "DEPOSITO":
        fila["detalles"].append(("Entidad financiera", registro.destinatario_retiro))
        evidencia = _valor(registro, "evidencia_deposito")
        if evidencia:
            fila["detalles"].extend((("Fecha del depósito", evidencia.fecha_deposito),
                                     ("Boleta", evidencia.numero_boleta or "—"),
                                     ("Evidencia registrada por", evidencia.registrado_por)))
    elif tipo == "evidencias":
        fila["detalles"].extend((("Responsable del retiro", registro.movimiento.recibido_por),
                                 ("Entidad financiera", registro.movimiento.destinatario_retiro),
                                 ("Fecha del depósito", registro.fecha_deposito),
                                 ("Boleta", registro.numero_boleta or "—")))
    elif tipo == "jornadas" and registro.fecha_cierre:
        fila["detalles"].append(("Fecha del cierre", registro.fecha_cierre))
    elif tipo == "cierres" and registro.fecha_decision:
        fila["detalles"].append(("Fecha de decisión", registro.fecha_decision))
    elif tipo == "anulaciones" and registro.fecha_resolucion:
        fila["detalles"].append(("Fecha de resolución", registro.fecha_resolucion))
    return fila


@active_login_required
@never_cache
@require_GET
def auditoria_tecnica(request):
    _exigir_tecnico(request.user)
    parametros = request.GET.copy()
    parametros.setdefault("tipo", "movimientos")
    tipo = parametros.get("tipo")
    filtros = FiltrosAuditoriaForm(parametros, tipo=tipo)
    filas = []
    pagina = None
    if filtros.is_valid():
        datos = filtros.cleaned_data
        tipo = datos["tipo"]
        config = TIPOS[tipo]
        consulta = _consulta(tipo)
        if datos["desde"]:
            consulta = consulta.filter(**{f"{config[2]}__date__gte": datos["desde"]})
        if datos["hasta"]:
            consulta = consulta.filter(**{f"{config[2]}__date__lte": datos["hasta"]})
        if datos["responsable"]:
            consulta = consulta.filter(**{f"{config[3]}__username__icontains": datos["responsable"]})
        consulta = _filtrar_estado(consulta, tipo, datos["estado"])
        pagina = Paginator(consulta.order_by(f"-{config[2]}", "-pk"), 25).get_page(request.GET.get("page"))
        filas = [_presentar(tipo, registro) for registro in pagina]
    parametros.pop("page", None)
    return render(request, "core/auditoria_tecnica.html", {
        **dashboard_context(request), "modulo_actual": "auditoria_tecnica", "filtros": filtros,
        "filas": filas, "page_obj": pagina, "pagination_query": parametros.urlencode(), "tipo_actual": tipo,
    })


@active_login_required
@never_cache
@require_GET
def detalle_auditoria(request, tipo, pk):
    _exigir_tecnico(request.user)
    if tipo not in TIPOS:
        raise Http404
    registro = get_object_or_404(_consulta(tipo), pk=pk)
    return render(request, "core/auditoria_detalle.html", {
        **dashboard_context(request), "modulo_actual": "auditoria_tecnica",
        "fila": _presentar(tipo, registro), "tipo_actual": tipo,
    })
