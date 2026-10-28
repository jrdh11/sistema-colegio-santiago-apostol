"""Consultas privadas y cobros explícitos con autorización e idempotencia."""

from decimal import Decimal
import time
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required
from apps.inscripciones.models import Inscripcion

from .mensual_forms import (
    AprobarParcialForm, CobroMensualForm, PrepararMensualidadesForm,
    RechazarParcialForm, SolicitudParcialForm,
)
from .anulacion_context import preparar_pago, preparar_pagos
from .context import contexto_operativo_cobros
from .mensual_models import Mensualidad, NotificacionMensualidad, PagoMensualidad, SolicitudParcialMensualidad
from .mensual_policy import (
    puede_autorizar_parcialidad, puede_consultar_mensualidades,
    puede_generar_mensualidades, puede_ver_solicitud,
)
from .mensual_services import (
    aprobar_parcialidad, confirmar_pago_mensualidad, generar_mensualidades,
    rechazar_parcialidad, resumen_mensualidad, resumenes_inscripcion, solicitar_parcialidad,
)
from .policy import puede_registrar_mensualidad, puede_solicitar_parcialidad


SESSION_TOKENS = "csa_mensualidad_operaciones"
TOKEN_LIFETIME = 2 * 60 * 60


def _context(request, **extra):
    return {**dashboard_context(request), "modulo_actual": "inscripciones", **extra}


def _exigir_consulta(actor):
    if not puede_consultar_mensualidades(actor):
        raise PermissionDenied


def _emitir_token(request, mensualidad, accion, saldo):
    ahora = time.time()
    tokens = {
        key: value for key, value in request.session.get(SESSION_TOKENS, {}).items()
        if value.get("actor") == request.user.pk
        and 0 <= ahora - value.get("emitido", 0) <= TOKEN_LIFETIME
    }
    tokens = dict(sorted(tokens.items(), key=lambda item: item[1]["emitido"])[-15:])
    token = str(uuid.uuid4())
    tokens[token] = {
        "actor": request.user.pk, "mensualidad": mensualidad.pk, "accion": accion,
        "saldo": format(saldo, ".2f"), "emitido": ahora,
    }
    request.session[SESSION_TOKENS] = tokens
    return token


def _token_registrado(request, token, mensualidad, accion):
    try:
        token = str(uuid.UUID(str(token)))
    except (ValueError, TypeError, AttributeError):
        return None
    registro = request.session.get(SESSION_TOKENS, {}).get(token, {})
    if (
        registro.get("actor") == request.user.pk and registro.get("mensualidad") == mensualidad.pk
        and registro.get("accion") == accion
        and 0 <= time.time() - registro.get("emitido", 0) <= TOKEN_LIFETIME
    ):
        return registro
    return None


def _validar_envio(request, form):
    form.is_valid()
    if request.FILES:
        form.add_error(None, "Este formulario no admite archivos.")


def _error(form, error):
    form.add_error(None, error.messages if isinstance(error, ValidationError) else error)


def _mensualidad(pk):
    return get_object_or_404(Mensualidad.objects.select_related(
        "inscripcion__estudiante", "inscripcion__ciclo_escolar", "inscripcion__oferta__nivel",
        "inscripcion__oferta__grado", "inscripcion__oferta__carrera", "ciclo_escolar",
    ), pk=pk)


def _solicitud(request, identificador):
    solicitud = get_object_or_404(SolicitudParcialMensualidad.objects.select_related(
        "solicitante", "resuelto_por", "mensualidad__inscripcion__estudiante",
        "mensualidad__inscripcion__ciclo_escolar",
    ), identificador=identificador)
    if not puede_ver_solicitud(request.user, solicitud):
        raise PermissionDenied
    return solicitud


def contexto_mensualidades(actor, inscripcion):
    """Lee cuentas y pagos; abrir una ficha nunca crea obligaciones."""
    if not puede_consultar_mensualidades(actor):
        return {}
    filas = resumenes_inscripcion(inscripcion)
    return {
        "mensualidades_filas": filas,
        "tiene_mensualidades_registradas": any(fila["mensualidad"] is not None for fila in filas),
        "puede_cobrar_mensualidades": inscripcion.estado == Inscripcion.Estado.INSCRITO and puede_registrar_mensualidad(actor),
        "puede_solicitar_parcialidad": inscripcion.estado == Inscripcion.Estado.INSCRITO and puede_solicitar_parcialidad(actor),
        "puede_preparar_mensualidades": (
            inscripcion.estado == Inscripcion.Estado.INSCRITO
            and any(fila["mensualidad"] is None for fila in filas)
            and puede_generar_mensualidades(actor)
        ),
    }


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def preparar(request, pk):
    if not puede_generar_mensualidades(request.user):
        raise PermissionDenied
    inscripcion = get_object_or_404(Inscripcion, pk=pk)
    form = PrepararMensualidadesForm(request.POST)
    _validar_envio(request, form)
    if form.is_valid():
        try:
            generar_mensualidades(actor=request.user, inscripcion=inscripcion)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, "Mensualidades preparadas sin registrar pagos.")
    else:
        messages.error(request, "Confirma la preparación de las mensualidades con el formulario autorizado.")
    return redirect(f"/inscripciones/{inscripcion.pk}/#mensualidades")


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def pagar(request, pk):
    _exigir_consulta(request.user)
    if not puede_registrar_mensualidad(request.user):
        raise PermissionDenied
    mensualidad = _mensualidad(pk)
    resumen = resumen_mensualidad(mensualidad)
    form = None
    if request.method == "POST":
        form = CobroMensualForm(request.POST)
        _validar_envio(request, form)
        registro = _token_registrado(request, request.POST.get("token_operacion"), mensualidad, "COMPLETO")
        if registro is None:
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                pago, creado = confirmar_pago_mensualidad(
                    actor=request.user, mensualidad=mensualidad, monto=Decimal(registro["saldo"]),
                    token_operacion=form.cleaned_data["token_operacion"],
                    confirmado=form.cleaned_data["confirmar_cobro"], observaciones=form.cleaned_data["observaciones"],
                    confirmar_mora=form.cleaned_data["confirmar_mora"],monto_mora=form.cleaned_data.get("monto_mora") or "0.00",
                    origen_pago=form.cleaned_data.get("origen_pago") or "FAMILIA",
                )
            except ValidationError as error:
                _error(form, error)
            else:
                messages.success(request, "Pago de mensualidad confirmado." if creado else "Este pago ya fue registrado.")
                return redirect("pagos:mensualidad_comprobante", identificador=pago.identificador)
    elif resumen["saldo"] > 0 and resumen["habilitada"] and mensualidad.inscripcion.estado == Inscripcion.Estado.INSCRITO:
        form = CobroMensualForm(initial={
            "token_operacion": _emitir_token(request, mensualidad, "COMPLETO", resumen["saldo"]),
        })
    return render(request, "pagos/mensualidades/cobro.html", _context(
        request, **contexto_operativo_cobros(request.user), mensualidad=mensualidad, inscripcion=mensualidad.inscripcion,
        resumen=resumen, monto_cobro=resumen["saldo"], saldo_resultante=Decimal("0.00"), form=form,
    ))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def solicitar(request, pk):
    _exigir_consulta(request.user)
    if not puede_solicitar_parcialidad(request.user):
        raise PermissionDenied
    mensualidad = _mensualidad(pk)
    resumen = resumen_mensualidad(mensualidad)
    form = SolicitudParcialForm(
        request.POST if request.method == "POST" else None, saldo=resumen["saldo"],
        initial={"token_operacion": _emitir_token(request, mensualidad, "SOLICITUD", resumen["saldo"])}
        if request.method == "GET" else None,
    )
    if request.method == "POST":
        _validar_envio(request, form)
        if _token_registrado(request, request.POST.get("token_operacion"), mensualidad, "SOLICITUD") is None:
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                solicitud, creada = solicitar_parcialidad(
                    actor=request.user, mensualidad=mensualidad, monto=form.cleaned_data["monto"],
                    motivo=form.cleaned_data["motivo"], token_operacion=form.cleaned_data["token_operacion"],
                    origen_pago=form.cleaned_data.get("origen_pago") or "FAMILIA",
                )
            except ValidationError as error:
                _error(form, error)
            else:
                messages.success(request, "Solicitud enviada a Dirección." if creada else "Esta solicitud ya fue registrada.")
                return redirect("pagos:parcialidad_detalle", identificador=solicitud.identificador)
    return render(request, "pagos/mensualidades/solicitar.html", _context(
        request, mensualidad=mensualidad, inscripcion=mensualidad.inscripcion,
        resumen=resumen, form=form,
    ))


@active_login_required
@never_cache
@require_GET
def bandeja(request):
    _exigir_consulta(request.user)
    autoridad = puede_autorizar_parcialidad(request.user)
    if not autoridad and not puede_solicitar_parcialidad(request.user):
        raise PermissionDenied
    solicitudes = SolicitudParcialMensualidad.objects.select_related(
        "mensualidad__inscripcion__estudiante", "mensualidad__inscripcion__ciclo_escolar", "solicitante",
    )
    if not autoridad:
        solicitudes = solicitudes.filter(solicitante=request.user)
    estado = request.GET.get("estado", "PENDIENTE")
    if estado:
        solicitudes = solicitudes.filter(estado=estado) if estado in SolicitudParcialMensualidad.Estado.values else solicitudes.none()
    pagina = Paginator(solicitudes.order_by("-fecha_solicitud", "-pk"), 25).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "pagos/mensualidades/bandeja.html", _context(
        request, modulo_actual="parcialidades", page_obj=pagina, estado=estado,
        estados=SolicitudParcialMensualidad.Estado.choices, pagination_query=query.urlencode(),
    ))


def _render_detalle(request, solicitud, form_aprobar=None, form_rechazar=None):
    puede_resolver = (
        solicitud.estado == "PENDIENTE" and solicitud.solicitante_id != request.user.pk
        and puede_autorizar_parcialidad(request.user)
    )
    puede_cobrar = (
        solicitud.estado == "APROBADA" and solicitud.vigente_hasta
        and solicitud.vigente_hasta > timezone.now() and solicitud.solicitante_id == request.user.pk
        and puede_registrar_mensualidad(request.user)
    )
    return render(request, "pagos/mensualidades/detalle.html", _context(
        request, modulo_actual="parcialidades", solicitud=solicitud,
        mensualidad=solicitud.mensualidad, inscripcion=solicitud.mensualidad.inscripcion,
        resumen=resumen_mensualidad(solicitud.mensualidad), puede_resolver=puede_resolver,
        puede_cobrar_parcial=puede_cobrar,
        autorizacion_caducada=solicitud.estado == "APROBADA" and solicitud.vigente_hasta and solicitud.vigente_hasta <= timezone.now(),
        form_aprobar=form_aprobar or AprobarParcialForm(auto_id="id_aprobar_%s"),
        form_rechazar=form_rechazar or RechazarParcialForm(auto_id="id_rechazar_%s"),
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
    if not puede_autorizar_parcialidad(request.user):
        raise PermissionDenied
    solicitud = _solicitud(request, identificador)
    if solicitud.solicitante_id == request.user.pk:
        raise PermissionDenied
    form = AprobarParcialForm(request.POST, auto_id="id_aprobar_%s")
    _validar_envio(request, form)
    if form.is_valid():
        try:
            solicitud = aprobar_parcialidad(
                actor=request.user, solicitud=solicitud, vigente_hasta=form.cleaned_data["vigente_hasta"],
                observaciones=form.cleaned_data["observaciones"],
            )
        except ValidationError as error:
            _error(form, error)
        else:
            if solicitud.estado == "APROBADA":
                messages.success(request, "Parcialidad autorizada. Todavía no se ha registrado dinero.")
            else:
                messages.warning(request, "La solicitud ya no es válida; revisa su resultado.")
            return redirect("pagos:parcialidad_detalle", identificador=solicitud.identificador)
    return _render_detalle(request, solicitud, form_aprobar=form)


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def rechazar(request, identificador):
    if not puede_autorizar_parcialidad(request.user):
        raise PermissionDenied
    solicitud = _solicitud(request, identificador)
    if solicitud.solicitante_id == request.user.pk:
        raise PermissionDenied
    form = RechazarParcialForm(request.POST, auto_id="id_rechazar_%s")
    _validar_envio(request, form)
    if form.is_valid():
        try:
            rechazar_parcialidad(actor=request.user, solicitud=solicitud, observaciones=form.cleaned_data["observaciones"])
        except ValidationError as error:
            _error(form, error)
        else:
            messages.success(request, "Solicitud rechazada.")
            return redirect("pagos:parcialidad_detalle", identificador=solicitud.identificador)
    return _render_detalle(request, solicitud, form_rechazar=form)


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def cobrar_parcial(request, identificador):
    solicitud = _solicitud(request, identificador)
    if solicitud.solicitante_id != request.user.pk or not puede_registrar_mensualidad(request.user):
        raise PermissionDenied
    mensualidad = solicitud.mensualidad
    resumen = resumen_mensualidad(mensualidad)
    form = None
    if request.method == "POST":
        form = CobroMensualForm(request.POST)
        _validar_envio(request, form)
        if _token_registrado(request, request.POST.get("token_operacion"), mensualidad, str(solicitud.identificador)) is None:
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                pago, creado = confirmar_pago_mensualidad(
                    actor=request.user, mensualidad=mensualidad, monto=solicitud.monto,
                    token_operacion=form.cleaned_data["token_operacion"], confirmado=form.cleaned_data["confirmar_cobro"],
                    autorizacion=solicitud, observaciones=form.cleaned_data["observaciones"],
                    confirmar_mora=form.cleaned_data["confirmar_mora"],monto_mora=form.cleaned_data.get("monto_mora") or "0.00",
                    origen_pago=solicitud.origen_pago if solicitud.origen_pago != "NO_CLASIFICADO" else "FAMILIA",
                )
            except ValidationError as error:
                _error(form, error)
            else:
                messages.success(request, "Abono autorizado confirmado." if creado else "Este pago ya fue registrado.")
                return redirect("pagos:mensualidad_comprobante", identificador=pago.identificador)
    elif solicitud.estado == "APROBADA" and solicitud.vigente_hasta and solicitud.vigente_hasta > timezone.now():
        form = CobroMensualForm(initial={
            "token_operacion": _emitir_token(request, mensualidad, str(solicitud.identificador), resumen["saldo"]),
        })
    return render(request, "pagos/mensualidades/cobro.html", _context(
        request, **contexto_operativo_cobros(request.user), mensualidad=mensualidad, inscripcion=mensualidad.inscripcion,
        solicitud=solicitud, resumen=resumen, monto_cobro=solicitud.monto,
        saldo_resultante=resumen["saldo"] - solicitud.monto, form=form,
    ))


@active_login_required
@never_cache
@require_GET
def historial(request, pk):
    _exigir_consulta(request.user)
    mensualidad = _mensualidad(pk)
    pagos = PagoMensualidad.objects.filter(mensualidad=mensualidad).select_related("recibido_por", "reversion").order_by("-fecha_confirmacion", "-pk")
    pagina = Paginator(pagos, 25).get_page(request.GET.get("page"))
    pagina.object_list = preparar_pagos(request.user, pagina.object_list)
    return render(request, "pagos/mensualidades/historial.html", _context(
        request, **contexto_operativo_cobros(request.user), mensualidad=mensualidad, inscripcion=mensualidad.inscripcion,
        resumen=resumen_mensualidad(mensualidad),
        page_obj=pagina,
        puede_cobrar=mensualidad.inscripcion.estado == Inscripcion.Estado.INSCRITO and puede_registrar_mensualidad(request.user),
        puede_solicitar=mensualidad.inscripcion.estado == Inscripcion.Estado.INSCRITO and puede_solicitar_parcialidad(request.user),
    ))


@active_login_required
@never_cache
@require_GET
def comprobante(request, identificador):
    _exigir_consulta(request.user)
    pago = get_object_or_404(PagoMensualidad.objects.select_related(
        "mensualidad", "inscripcion__estudiante", "inscripcion__ciclo_escolar",
        "inscripcion__oferta__nivel", "inscripcion__oferta__grado", "inscripcion__oferta__carrera", "recibido_por", "reversion",
    ), identificador=identificador)
    preparar_pago(request.user, pago)
    return render(request, "pagos/mensualidades/comprobante.html", _context(
        request, pago=pago, mensualidad=pago.mensualidad, inscripcion=pago.inscripcion,
    ))


@active_login_required
@never_cache
@require_POST
def leer_notificacion(request, pk):
    if set(request.POST) - {"csrfmiddlewaretoken"}:
        raise PermissionDenied
    aviso = get_object_or_404(NotificacionMensualidad, pk=pk, destinatario=request.user)
    if not aviso.leida:
        aviso.leida = True
        aviso.save(update_fields=("leida",))
    return redirect("correcciones:notificaciones")
