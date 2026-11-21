"""Consultas privadas y cobros explícitos con autorización e idempotencia."""

from decimal import Decimal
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
from apps.inscripciones.models import Inscripcion

from .mensual_forms import (
    CobroMensualForm, PrepararMensualidadesForm,
)
from .anulacion_context import preparar_pago, preparar_pagos
from .context import contexto_operativo_cobros
from .mensual_models import Mensualidad, NotificacionMensualidad, PagoMensualidad
from .mensual_policy import (
    puede_consultar_mensualidades, puede_generar_mensualidades,
)
from .mensual_services import (
    confirmar_pago_mensualidad, generar_mensualidades,
    resumen_mensualidad, resumenes_inscripcion,
)
from .policy import puede_registrar_mensualidad


SESSION_TOKENS = "csa_mensualidad_operaciones"
TOKEN_LIFETIME = 2 * 60 * 60


def _context(request, **extra):
    return {**dashboard_context(request), "modulo_actual": "inscripciones", **extra}


def _exigir_consulta(actor):
    if not puede_consultar_mensualidades(actor):
        raise PermissionDenied


def _emitir_token(request, mensualidad, accion, saldo, mora=Decimal("0.00")):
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
        "saldo": format(saldo, ".2f"), "mora": format(mora, ".2f"), "emitido": ahora,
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


def contexto_mensualidades(actor, inscripcion):
    """Lee cuentas y pagos; abrir una ficha nunca crea obligaciones."""
    if not puede_consultar_mensualidades(actor):
        return {}
    filas = resumenes_inscripcion(inscripcion)
    return {
        "mensualidades_filas": filas,
        "tiene_mensualidades_registradas": any(fila["mensualidad"] is not None for fila in filas),
        "puede_cobrar_mensualidades": inscripcion.estado in (Inscripcion.Estado.INSCRITO, Inscripcion.Estado.RETIRADO) and puede_registrar_mensualidad(actor),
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
                    confirmar_mora=form.cleaned_data["confirmar_mora"],monto_mora=registro.get("mora", "0.00"),
                    aporte_familia=form.cleaned_data.get("aporte_familia"), aporte_tercero=form.cleaned_data.get("aporte_tercero"),
                    tercero_financiador=form.cleaned_data.get("tercero_financiador", ""),
                    origen_pago=form.cleaned_data.get("origen_pago") or "FAMILIA",
                )
            except ValidationError as error:
                _error(form, error)
            else:
                messages.success(request, "Pago de mensualidad confirmado." if creado else "Este pago ya fue registrado.")
                return redirect("pagos:mensualidad_comprobante", identificador=pago.identificador)
    elif resumen["total_pendiente"] + resumen["mora_estimada"] > 0 and resumen["habilitada"] and mensualidad.inscripcion.estado in (Inscripcion.Estado.INSCRITO, Inscripcion.Estado.RETIRADO) and not mensualidad.suspension_retiro_id:
        form = CobroMensualForm(initial={
            "token_operacion": _emitir_token(request, mensualidad, "COMPLETO", resumen["saldo"], resumen["mora_pendiente"]+resumen["mora_estimada"]),
        })
    return render(request, "pagos/mensualidades/cobro.html", _context(
        request, **contexto_operativo_cobros(request.user), mensualidad=mensualidad, inscripcion=mensualidad.inscripcion,
        resumen=resumen, monto_cobro=resumen["total_pendiente"]+resumen["mora_estimada"], saldo_resultante=Decimal("0.00"), form=form,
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
        puede_cobrar=mensualidad.inscripcion.estado in (Inscripcion.Estado.INSCRITO, Inscripcion.Estado.RETIRADO) and not mensualidad.suspension_retiro_id and puede_registrar_mensualidad(request.user),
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
    from .mensual_lote import presentacion_comprobante
    return render(request, "pagos/mensualidades/comprobante.html", _context(
        request, pago=pago, mensualidad=pago.mensualidad, inscripcion=pago.inscripcion,
        pagos=[pago], referencia=pago.referencia, total=pago.monto,
        **presentacion_comprobante([pago]),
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
