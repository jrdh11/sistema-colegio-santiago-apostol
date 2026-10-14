"""Solicitud y aprobación no mueven dinero; la ejecución es explícita y privada."""

import time
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required

from .anulacion_forms import (
    EjecutarAnulacionForm, RechazoAnulacionForm, ResolucionAnulacionForm, SolicitudAnulacionForm,
)
from .anulacion_models import NotificacionAnulacion, ReversionPago, SolicitudAnulacionPago
from .anulacion_policy import (
    puede_autorizar_anulacion, puede_consultar_anulaciones, puede_ejecutar_anulacion,
    puede_solicitar_anulacion, puede_ver_solicitud,
)
from .anulacion_services import (
    aprobar_anulacion, crear_solicitud_anulacion, ejecutar_anulacion, rechazar_anulacion,
)
from .mensual_models import PagoMensualidad
from .models import PagoInscripcion


SESSION_TOKENS = "csa_anulacion_operaciones"
TOKEN_LIFETIME = 2 * 60 * 60


def _context(request, **extra):
    return {**dashboard_context(request), "modulo_actual": "anulaciones", **extra}


def _emitir_token(request, objetivo, accion):
    ahora = time.time()
    tokens = {
        key: value for key, value in request.session.get(SESSION_TOKENS, {}).items()
        if value.get("actor") == request.user.pk and 0 <= ahora - value.get("emitido", 0) <= TOKEN_LIFETIME
    }
    tokens = dict(sorted(tokens.items(), key=lambda item: item[1]["emitido"])[-15:])
    token = str(uuid.uuid4())
    tokens[token] = {
        "actor": request.user.pk, "modelo": objetivo._meta.label_lower,
        "objetivo": str(objetivo.identificador), "accion": accion, "emitido": ahora,
    }
    request.session[SESSION_TOKENS] = tokens
    return token


def _token_valido(request, token, objetivo, accion):
    try:
        token = str(uuid.UUID(str(token)))
    except (ValueError, AttributeError, TypeError):
        return False
    registro = request.session.get(SESSION_TOKENS, {}).get(token, {})
    return bool(
        registro.get("actor") == request.user.pk and registro.get("modelo") == objetivo._meta.label_lower
        and registro.get("objetivo") == str(objetivo.identificador) and registro.get("accion") == accion
        and 0 <= time.time() - registro.get("emitido", 0) <= TOKEN_LIFETIME
    )


def _validar_envio(request, form):
    form.is_valid()
    if request.FILES:
        form.add_error(None, "Este formulario no admite archivos.")


def _pago(modelo, identificador):
    relaciones = (
        "inscripcion__estudiante", "inscripcion__ciclo_escolar", "inscripcion__oferta__nivel",
        "inscripcion__oferta__grado", "inscripcion__oferta__carrera", "recibido_por", "reversion",
    )
    if modelo is PagoMensualidad:
        relaciones = (*relaciones, "mensualidad")
    return get_object_or_404(modelo.objects.select_related(*relaciones), identificador=identificador)


def _solicitud(request, identificador):
    solicitud = get_object_or_404(SolicitudAnulacionPago.objects.select_related(
        "inscripcion__estudiante", "inscripcion__ciclo_escolar", "solicitante", "resuelto_por",
        "pago_inscripcion", "pago_mensualidad__mensualidad",
    ), identificador=identificador)
    if not puede_ver_solicitud(request.user, solicitud):
        raise PermissionDenied
    return solicitud


def _solicitar(request, identificador, modelo):
    pago = _pago(modelo, identificador)
    if not puede_solicitar_anulacion(request.user, pago):
        raise PermissionDenied
    form = SolicitudAnulacionForm(
        request.POST if request.method == "POST" else None,
        initial={"token_operacion": _emitir_token(request, pago, "SOLICITAR")} if request.method == "GET" else None,
    )
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), pago, "SOLICITAR"):
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                solicitud, creada = crear_solicitud_anulacion(
                    actor=request.user, pago=pago, motivo=form.cleaned_data["motivo"],
                    token_operacion=form.cleaned_data["token_operacion"],
                )
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Solicitud de anulación enviada a Dirección." if creada else "Esta solicitud ya fue registrada.")
                return redirect("pagos:anulacion_detalle", identificador=solicitud.identificador)
    return render(request, "pagos/anulaciones/solicitar.html", _context(
        request, pago=pago, inscripcion=pago.inscripcion, form=form,
        es_mensualidad=modelo is PagoMensualidad,
    ))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def solicitar_inscripcion(request, identificador):
    return _solicitar(request, identificador, PagoInscripcion)


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def solicitar_mensualidad(request, identificador):
    return _solicitar(request, identificador, PagoMensualidad)


@active_login_required
@never_cache
@require_GET
def bandeja(request):
    if not puede_consultar_anulaciones(request.user) or not (
        puede_autorizar_anulacion(request.user) or puede_solicitar_anulacion(request.user)
    ):
        raise PermissionDenied
    solicitudes = SolicitudAnulacionPago.objects.select_related(
        "inscripcion__estudiante", "inscripcion__ciclo_escolar", "pago_inscripcion", "pago_mensualidad__mensualidad",
    ).order_by("-fecha_solicitud", "-pk")
    if not puede_autorizar_anulacion(request.user):
        solicitudes = solicitudes.filter(solicitante=request.user)
    estado = request.GET.get("estado", "PENDIENTE")
    if estado:
        solicitudes = solicitudes.filter(estado=estado) if estado in SolicitudAnulacionPago.Estado.values else solicitudes.none()
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "pagos/anulaciones/bandeja.html", _context(
        request, page_obj=Paginator(solicitudes, 25).get_page(request.GET.get("page")),
        estado=estado, estados=SolicitudAnulacionPago.Estado.choices, pagination_query=query.urlencode(),
    ))


def _render_detalle(request, solicitud, form_aprobar=None, form_rechazar=None):
    return render(request, "pagos/anulaciones/detalle.html", _context(
        request, solicitud=solicitud, pago=solicitud.pago_original, inscripcion=solicitud.inscripcion,
        es_mensualidad=solicitud.tipo_pago == "MENSUALIDAD",
        puede_resolver=solicitud.estado == "PENDIENTE" and solicitud.solicitante_id != request.user.pk and puede_autorizar_anulacion(request.user),
        puede_ejecutar=solicitud.estado == "APROBADA" and puede_ejecutar_anulacion(request.user, solicitud),
        reversion=ReversionPago.objects.filter(solicitud=solicitud).first(),
        form_aprobar=form_aprobar or ResolucionAnulacionForm(auto_id="id_aprobar_%s"),
        form_rechazar=form_rechazar or RechazoAnulacionForm(auto_id="id_rechazar_%s"),
    ))


@active_login_required
@never_cache
@require_GET
def detalle(request, identificador):
    return _render_detalle(request, _solicitud(request, identificador))


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def aprobar(request, identificador):
    if not puede_autorizar_anulacion(request.user):
        raise PermissionDenied
    solicitud = _solicitud(request, identificador)
    if solicitud.solicitante_id == request.user.pk:
        raise PermissionDenied
    form = ResolucionAnulacionForm(request.POST, auto_id="id_aprobar_%s")
    _validar_envio(request, form)
    if form.is_valid():
        try:
            solicitud = aprobar_anulacion(actor=request.user, solicitud=solicitud, observaciones=form.cleaned_data["observaciones"])
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            if solicitud.estado == "APROBADA":
                messages.success(request, "Anulación autorizada; todavía no se ha ejecutado.")
            else:
                messages.warning(request, "La solicitud ya no puede autorizarse. Revisa su resultado.")
            return redirect("pagos:anulacion_detalle", identificador=solicitud.identificador)
    return _render_detalle(request, solicitud, form_aprobar=form)


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def rechazar(request, identificador):
    if not puede_autorizar_anulacion(request.user):
        raise PermissionDenied
    solicitud = _solicitud(request, identificador)
    if solicitud.solicitante_id == request.user.pk:
        raise PermissionDenied
    form = RechazoAnulacionForm(request.POST, auto_id="id_rechazar_%s")
    _validar_envio(request, form)
    if form.is_valid():
        try:
            rechazar_anulacion(actor=request.user, solicitud=solicitud, observaciones=form.cleaned_data["observaciones"])
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Solicitud de anulación rechazada.")
            return redirect("pagos:anulacion_detalle", identificador=solicitud.identificador)
    return _render_detalle(request, solicitud, form_rechazar=form)


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def ejecutar(request, identificador):
    solicitud = _solicitud(request, identificador)
    if not puede_ejecutar_anulacion(request.user, solicitud):
        raise PermissionDenied
    if request.method == "GET" and solicitud.estado == "EJECUTADA":
        reversion = get_object_or_404(ReversionPago, solicitud=solicitud)
        return redirect("pagos:anulacion_constancia", identificador=reversion.identificador)
    form = EjecutarAnulacionForm(
        request.POST if request.method == "POST" else None,
        initial={"token_operacion": _emitir_token(request, solicitud, "EJECUTAR")} if request.method == "GET" else None,
    )
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), solicitud, "EJECUTAR"):
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                reversion, creada = ejecutar_anulacion(
                    actor=request.user, solicitud=solicitud,
                    token_operacion=form.cleaned_data["token_operacion"], confirmado=form.cleaned_data["confirmar"],
                )
            except ValidationError as error:
                solicitud.refresh_from_db()
                if solicitud.estado in ("INVALIDADA", "RECHAZADA", "EJECUTADA"):
                    messages.error(request, " ".join(error.messages))
                    return redirect("pagos:anulacion_detalle", identificador=solicitud.identificador)
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Anulación ejecutada y auditada." if creada else "Esta anulación ya fue ejecutada.")
                return redirect("pagos:anulacion_constancia", identificador=reversion.identificador)
    return render(request, "pagos/anulaciones/ejecutar.html", _context(
        request, solicitud=solicitud, pago=solicitud.pago_original, inscripcion=solicitud.inscripcion,
        es_mensualidad=solicitud.tipo_pago == "MENSUALIDAD", form=form,
    ))


@active_login_required
@never_cache
@require_GET
def constancia(request, identificador):
    if not puede_consultar_anulaciones(request.user):
        raise PermissionDenied
    reversion = get_object_or_404(ReversionPago.objects.select_related(
        "solicitud__solicitante", "inscripcion__estudiante", "inscripcion__ciclo_escolar",
        "pago_inscripcion", "pago_mensualidad__mensualidad", "autorizado_por", "ejecutado_por",
    ), identificador=identificador)
    return render(request, "pagos/anulaciones/constancia.html", _context(
        request, reversion=reversion, solicitud=reversion.solicitud, pago=reversion.pago_original,
        inscripcion=reversion.inscripcion, es_mensualidad=reversion.tipo_pago == "MENSUALIDAD",
    ))


@active_login_required
@never_cache
@require_POST
def leer_notificacion(request, pk):
    if set(request.POST) - {"csrfmiddlewaretoken"} or request.FILES:
        raise PermissionDenied
    aviso = get_object_or_404(NotificacionAnulacion, pk=pk, destinatario=request.user)
    if not aviso.leida:
        aviso.leida = True
        aviso.save(update_fields=("leida",))
    return redirect("correcciones:notificaciones")
