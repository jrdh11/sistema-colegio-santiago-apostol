"""Controles y entregas: cortes explícitos y confirmaciones de la sesión actual."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from apps.core.permissions import active_login_required

from .caja_views import _context, _emitir_token, _jornada, _token_valido, _validar_envio
from .custodia_forms import (
    CancelarEntregaForm, ConfirmarRecepcionForm, ConteoOperacionForm, ConteoEntregaForm, ConciliarEntregaForm,
    InicializarCustodiaForm, IniciarControlForm, IniciarEntregaForm,
)
from .custodia_policy import (
    puede_cancelar_entrega, puede_control_caja, puede_inicializar_custodia,
    puede_operar_custodia,
)
from .custodia_services import (
    cancelar_entrega, confirmar_control, confirmar_recepcion,
    confirmar_salida_entrega, custodia_actual, inicializar_custodia,
    iniciar_control, iniciar_entrega, operaciones_visibles, receptores_custodia, conciliar_entrega, situacion_entrega,
)


def _accion(nombre, operacion=None):
    return f"CUSTODIA_{nombre}:{operacion.identificador}" if operacion else f"CUSTODIA_{nombre}"


def _form(request, clase, accion, jornada, operacion=None, **kwargs):
    return clase(
        request.POST if request.method == "POST" else None,
        initial={"token_operacion": _emitir_token(request, _accion(accion, operacion), jornada)} if request.method == "GET" else None,
        **kwargs,
    )


def _envio(request, form, accion, jornada, operacion=None):
    _validar_envio(request, form)
    if not _token_valido(request, request.POST.get("token_operacion"), _accion(accion, operacion), jornada):
        form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
    return form.is_valid()


def _operacion(request, identificador):
    return get_object_or_404(
        operaciones_visibles(request.user).select_related("jornada", "iniciado_por", "receptor", "cerrada_por").prefetch_related("denominaciones", "historial__actor"),
        identificador=identificador,
    )


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def inicializar(request, pk):
    if not puede_inicializar_custodia(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    form = _form(request, InicializarCustodiaForm, "INICIALIZAR", jornada, responsables=receptores_custodia())
    if request.method == "POST" and _envio(request, form, "INICIALIZAR", jornada):
        try:
            inicializar_custodia(actor=request.user, jornada=jornada, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Custodia inicial registrada sin modificar fondos ni movimientos.")
            return redirect("pagos:caja_estado")
    return render(request, "pagos/caja/custodia/inicializar.html", _context(request, jornada=jornada, form=form, custodia=custodia_actual(jornada)))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def iniciar(request, pk, tipo):
    entrega = tipo == "ENTREGA"
    if tipo not in ("CONTROL", "ENTREGA") or not (puede_operar_custodia(request.user) if entrega else puede_control_caja(request.user)):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    kwargs = {"receptores": [cuenta for cuenta in receptores_custodia() if cuenta.pk != request.user.pk]} if entrega else {}
    form = _form(request, IniciarEntregaForm if entrega else IniciarControlForm, tipo, jornada, **kwargs)
    if request.method == "POST" and _envio(request, form, tipo, jornada):
        try:
            if entrega:
                operacion, _ = iniciar_entrega(actor=request.user, jornada=jornada, sesion_clave=request.session.session_key, **form.cleaned_data)
            else:
                operacion, _ = iniciar_control(actor=request.user, jornada=jornada, token_operacion=form.cleaned_data["token_operacion"])
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            return redirect("pagos:caja_operacion", identificador=operacion.identificador)
    return render(request, "pagos/caja/custodia/iniciar.html", _context(request, jornada=jornada, form=form, es_entrega=entrega, custodia=custodia_actual(jornada)))


def _datos_entrega(request, operacion):
    if operacion.tipo != "ENTREGA":
        return {}
    evento = getattr(operacion, "evento_custodia", None)
    return {"situacion": situacion_entrega(actor=request.user, operacion=operacion),
            "conciliaciones": operacion.conciliaciones.select_related("registrado_por", "operacion"),
            "conciliacion_aceptada": evento.conciliacion if evento else None}


def _detalle(request, operacion, form=None, recepcion_form=None, cancelacion_form=None, conciliacion_form=None):
    ahora = timezone.now()
    vigente = operacion.estado in ("BORRADOR", "PENDIENTE") and (operacion.vence_en is None or ahora < operacion.vence_en)
    puede_contar = vigente and operacion.estado == "BORRADOR" and operacion.iniciado_por_id == request.user.pk
    puede_recibir = vigente and operacion.tipo == "ENTREGA" and operacion.estado == "PENDIENTE" and operacion.receptor_id == request.user.pk and puede_operar_custodia(request.user)
    puede_cancelar = vigente and operacion.tipo == "ENTREGA" and puede_cancelar_entrega(request.user, operacion)
    datos_entrega = _datos_entrega(request, operacion)
    situacion = datos_entrega.get("situacion")
    if situacion and situacion["posteriores"] and not situacion["propuesta_vigente"]:
        puede_recibir = False
    if puede_contar and form is None:
        clase = ConteoEntregaForm if operacion.tipo == "ENTREGA" else ConteoOperacionForm
        form = clase(esperado=operacion.efectivo_esperado, initial={"token_operacion": _emitir_token(request, _accion("CONTAR", operacion), operacion.jornada)})
    if puede_recibir and recepcion_form is None:
        recepcion_form = ConfirmarRecepcionForm(initial={"token_operacion": _emitir_token(request, _accion("RECIBIR", operacion), operacion.jornada), "conciliacion": situacion["propuesta"].identificador if situacion and situacion["posteriores"] else None})
    puede_conciliar = bool(vigente and operacion.tipo == "ENTREGA" and operacion.estado == "PENDIENTE" and operacion.iniciado_por_id == request.user.pk and puede_operar_custodia(request.user) and situacion["posteriores"] and situacion["coherente"])
    if puede_conciliar and conciliacion_form is None:
        conciliacion_form = ConciliarEntregaForm(esperado=situacion["total"], auto_id="id_conciliar_%s", initial={"token_operacion": _emitir_token(request, _accion("CONCILIAR", operacion), operacion.jornada)})
    if puede_cancelar and cancelacion_form is None:
        cancelacion_form = CancelarEntregaForm(initial={"token_operacion": _emitir_token(request, _accion("CANCELAR", operacion), operacion.jornada)})
    return render(request, "pagos/caja/custodia/detalle.html", _context(
        request, jornada=operacion.jornada, operacion=operacion, form=form,
        recepcion_form=recepcion_form, cancelacion_form=cancelacion_form,
        puede_contar=puede_contar, puede_recibir=puede_recibir, puede_cancelar_entrega=puede_cancelar,
        caducada=operacion.estado in ("BORRADOR", "PENDIENTE") and not vigente,
        puede_conciliar=puede_conciliar, conciliacion_form=conciliacion_form, **datos_entrega,
    ))


@active_login_required
@never_cache
@require_GET
def detalle(request, identificador):
    return _detalle(request, _operacion(request, identificador))


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def contar(request, identificador):
    operacion = _operacion(request, identificador)
    if operacion.iniciado_por_id != request.user.pk:
        raise PermissionDenied
    clase = ConteoEntregaForm if operacion.tipo == "ENTREGA" else ConteoOperacionForm
    form = clase(request.POST, esperado=operacion.efectivo_esperado)
    if _envio(request, form, "CONTAR", operacion.jornada, operacion):
        datos = {nombre: form.cleaned_data[nombre] for nombre in ("desglose", "token_operacion", "observaciones", "confirmado")}
        try:
            if operacion.tipo == "ENTREGA":
                confirmar_salida_entrega(actor=request.user, operacion=operacion, sesion_clave=request.session.session_key, fondos_separados=form.cleaned_data["fondos_separados"], **datos)
            else:
                confirmar_control(actor=request.user, operacion=operacion, **datos)
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Conteo confirmado. La recepción requiere la sesión de la otra persona." if operacion.tipo == "ENTREGA" else "Control registrado. La jornada continúa abierta.")
            return redirect("pagos:caja_operacion", identificador=operacion.identificador)
    operacion.refresh_from_db()
    return _detalle(request, operacion, form=form)


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def recibir(request, identificador):
    operacion = _operacion(request, identificador)
    if operacion.tipo != "ENTREGA" or operacion.receptor_id != request.user.pk or not puede_operar_custodia(request.user):
        raise PermissionDenied
    form = ConfirmarRecepcionForm(request.POST)
    if _envio(request, form, "RECIBIR", operacion.jornada, operacion):
        try:
            confirmar_recepcion(actor=request.user, operacion=operacion, sesion_clave=request.session.session_key, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Entrega confirmada por ambos responsables. Los cobros continúan habilitados.")
            return redirect("pagos:caja_operacion", identificador=operacion.identificador)
    operacion.refresh_from_db()
    return _detalle(request, operacion, recepcion_form=form)


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def cancelar(request, identificador):
    operacion = _operacion(request, identificador)
    if operacion.tipo != "ENTREGA" or not puede_cancelar_entrega(request.user, operacion):
        raise PermissionDenied
    form = CancelarEntregaForm(request.POST)
    if _envio(request, form, "CANCELAR", operacion.jornada, operacion):
        try:
            resultado, _ = cancelar_entrega(actor=request.user, operacion=operacion, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "La entrega caducó; se conserva la custodia anterior." if resultado.estado == "CADUCADA" else "Entrega cancelada; se conserva la custodia anterior y la evidencia.")
            return redirect("pagos:caja_operacion", identificador=operacion.identificador)
    operacion.refresh_from_db()
    return _detalle(request, operacion, cancelacion_form=form)


@active_login_required
@never_cache
@require_GET
def reporte(request, identificador):
    operacion = _operacion(request, identificador)
    return render(request, "pagos/caja/custodia/reporte.html", _context(request, jornada=operacion.jornada, operacion=operacion, nombre_control="Arqueo sorpresivo de Caja General" if operacion.control_sorpresivo else "Control intermedio de Caja General", reporte_completo=True, **_datos_entrega(request, operacion)))


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def conciliar(request, identificador):
    operacion = _operacion(request, identificador)
    if operacion.iniciado_por_id != request.user.pk or not puede_operar_custodia(request.user):
        raise PermissionDenied
    situacion = situacion_entrega(actor=request.user, operacion=operacion)
    form = ConciliarEntregaForm(request.POST, esperado=situacion["total"], auto_id="id_conciliar_%s")
    if _envio(request, form, "CONCILIAR", operacion.jornada, operacion):
        try:
            conciliar_entrega(actor=request.user, operacion=operacion, sesion_clave=request.session.session_key, **{k: form.cleaned_data[k] for k in ("desglose", "separados", "observaciones", "confirmado", "token_operacion")})
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Conteo separado registrado. La otra persona debe revisar y confirmar la conciliación vigente.")
            return redirect("pagos:caja_operacion", identificador=operacion.identificador)
    return _detalle(request, operacion, conciliacion_form=form)
