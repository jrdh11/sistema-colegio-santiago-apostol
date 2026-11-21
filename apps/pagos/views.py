"""Cobros confirmados y comprobantes privados, con tokens ligados a la sesión."""

import time
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required, has_institutional_permission
from apps.inscripciones.models import Inscripcion

from .forms import AbonoForm
from .context import contexto_operativo_cobros
from .anulacion_context import preparar_pago, preparar_pagos
from .models import PagoInscripcion
from .policy import puede_consultar_pagos, puede_registrar_cobro
from .services import confirmar_pago, resumen_inscripcion


SESSION_TOKENS = "csa_pago_inscripcion_tokens"
TOKEN_LIFETIME = 2 * 60 * 60


def _emitir_token(request, inscripcion):
    ahora = time.time()
    tokens = {
        key: value for key, value in request.session.get(SESSION_TOKENS, {}).items()
        if value.get("actor") == request.user.pk and 0 <= ahora - value.get("emitido", 0) <= TOKEN_LIFETIME
    }
    tokens = dict(sorted(tokens.items(), key=lambda item: item[1]["emitido"])[-15:])
    token = str(uuid.uuid4())
    tokens[token] = {"actor": request.user.pk, "inscripcion": inscripcion.pk, "emitido": ahora}
    request.session[SESSION_TOKENS] = tokens
    return token


def _token_valido(request, token, inscripcion):
    try:
        token = str(uuid.UUID(str(token)))
    except (ValueError, TypeError, AttributeError):
        return False
    registro = request.session.get(SESSION_TOKENS, {}).get(token, {})
    return bool(
        registro.get("actor") == request.user.pk and registro.get("inscripcion") == inscripcion.pk
        and 0 <= time.time() - registro.get("emitido", 0) <= TOKEN_LIFETIME
    )


def _context(request, **extra):
    return {**dashboard_context(request), "modulo_actual": "inscripciones", **extra}


def _inscripcion(pk):
    return get_object_or_404(
        Inscripcion.objects.select_related("estudiante", "ciclo_escolar", "oferta__nivel", "oferta__grado", "oferta__carrera"),
        pk=pk,
    )


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
def registrar_abono(request, pk):
    if not (
        puede_registrar_cobro(request.user) and puede_consultar_pagos(request.user)
        and has_institutional_permission(request.user, "usuarios.consultar_inscripciones")
    ):
        raise PermissionDenied
    inscripcion = _inscripcion(pk)
    if inscripcion.estado != Inscripcion.Estado.INSCRITO:
        raise PermissionDenied("La inscripción no está vigente para registrar cobros por esta ruta.")
    resumen = resumen_inscripcion(inscripcion)
    form = None
    if request.method == "POST":
        token = request.POST.get("token_operacion")
        valido = _token_valido(request, token, inscripcion)
        anterior = PagoInscripcion.objects.filter(
            token_operacion=token, recibido_por=request.user, inscripcion=inscripcion,
        ).first() if valido else None
        saldo_validacion = anterior.saldo_restante + anterior.monto if anterior else resumen["saldo"]
        form = AbonoForm(request.POST, saldo=saldo_validacion)
        form.is_valid()
        if not valido:
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if request.FILES or any(key not in {*form.fields, "csrfmiddlewaretoken"} for key in request.POST):
            form.add_error(None, "El formulario contiene campos no permitidos.")
        if any(len(request.POST.getlist(key)) > 1 for key in request.POST):
            form.add_error(None, "El formulario contiene campos repetidos.")
        if form.is_valid():
            try:
                pago, creado = confirmar_pago(
                    actor=request.user, inscripcion=inscripcion, monto=form.cleaned_data["monto"],
                    token_operacion=form.cleaned_data["token_operacion"],
                    confirmado=form.cleaned_data["confirmar_cobro"], observaciones=form.cleaned_data["observaciones"],
                )
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Pago de inscripción confirmado." if creado else "Este pago ya fue registrado; no se creó un duplicado.")
                return redirect("pagos:comprobante", identificador=pago.identificador)
    elif resumen["saldo"] > 0 and inscripcion.estado != Inscripcion.Estado.ANULADO:
        form = AbonoForm(saldo=resumen["saldo"], initial={"token_operacion": _emitir_token(request, inscripcion)})
    return render(request, "pagos/abono.html", _context(
        request, **contexto_operativo_cobros(request.user),
        inscripcion=inscripcion, resumen=resumen, form=form,
    ))


@active_login_required
@never_cache
@require_http_methods(("GET",))
def historial(request, pk):
    if not puede_consultar_pagos(request.user) or not has_institutional_permission(request.user, "usuarios.consultar_inscripciones"):
        raise PermissionDenied
    inscripcion = _inscripcion(pk)
    registros = PagoInscripcion.objects.filter(inscripcion=inscripcion).select_related("recibido_por", "reversion").order_by("-fecha_confirmacion", "-pk")
    pagina = Paginator(registros, 25).get_page(request.GET.get("page"))
    pagina.object_list = preparar_pagos(request.user, pagina.object_list)
    return render(request, "pagos/historial.html", _context(
        request, **contexto_operativo_cobros(request.user),
        inscripcion=inscripcion, resumen=resumen_inscripcion(inscripcion), page_obj=pagina,
        puede_cobrar=puede_registrar_cobro(request.user),
    ))


@active_login_required
@never_cache
@require_http_methods(("GET",))
def comprobante(request, identificador):
    if not puede_consultar_pagos(request.user):
        raise PermissionDenied
    pago = get_object_or_404(
        PagoInscripcion.objects.select_related(
            "inscripcion__estudiante", "inscripcion__ciclo_escolar", "inscripcion__oferta__nivel",
            "inscripcion__oferta__carrera", "inscripcion__oferta__grado", "recibido_por", "reversion",
        ), identificador=identificador,
    )
    preparar_pago(request.user, pago)
    from .recepcion_models import RecepcionInscripcion
    from .recepcion_presentacion import conceptos_mensuales, direccion_sistema
    from .policy import puede_registrar_mensualidad
    from apps.core.role_catalog import DIRECTION
    recepcion = RecepcionInscripcion.objects.filter(pago_inscripcion=pago).first()
    ver_recepcion = bool(recepcion and (not recepcion.detalle['mensualidades']
        or puede_registrar_mensualidad(request.user)
        or request.user.groups.filter(name=DIRECTION).exists()))
    # La consulta histórica usa las mismas dos copias que la primera entrega.
    # Si falta el registro consolidado o el alcance mensual, solo se muestra
    # el importe de inscripción de este pago; nunca se recuperan credenciales.
    recibo_visible = recepcion if ver_recepcion else {"detalle": {"total": pago.monto}}
    return render(request, "pagos/recepcion_integrada.html", _context(
        request, pago=pago, inscripcion=pago.inscripcion, recibo=recibo_visible,
        conceptos_mensuales=conceptos_mensuales(recepcion.detalle) if ver_recepcion else [],
        direccion_sistema=direccion_sistema(request),
        puede_consultar_inscripciones=has_institutional_permission(request.user, "usuarios.consultar_inscripciones"),
    ))


@active_login_required
@never_cache
@require_http_methods(('GET',))
def recepcion_integrada(request, identificador):
    from .recepcion_models import RecepcionInscripcion
    from .recepcion_presentacion import conceptos_mensuales, direccion_sistema
    from apps.inscripciones.convenios import puede_consultar_convenio
    from .policy import puede_registrar_mensualidad
    from apps.core.role_catalog import DIRECTION
    if not puede_consultar_pagos(request.user):
        raise PermissionDenied
    recibo = get_object_or_404(RecepcionInscripcion.objects.select_related(
        'pago_inscripcion__inscripcion__estudiante','pago_inscripcion__inscripcion__ciclo_escolar',
        'pago_inscripcion__inscripcion__oferta__grado','pago_inscripcion__recibido_por'),
        pago_inscripcion__identificador=identificador)
    pago = recibo.pago_inscripcion
    # El comprobante compuesto exige alcance financiero para todos sus conceptos.
    if recibo.detalle['mensualidades'] and not (
        puede_registrar_mensualidad(request.user) or request.user.groups.filter(name=DIRECTION).exists()
    ):
        raise PermissionDenied
    preparar_pago(request.user, pago)
    return render(request, 'pagos/recepcion_integrada.html', _context(request,
        pago=pago, inscripcion=pago.inscripcion, recibo=recibo,
        conceptos_mensuales=conceptos_mensuales(recibo.detalle),
        direccion_sistema=direccion_sistema(request),
        puede_imprimir_convenio=pago.inscripcion.ciclo_escolar.anio == 2027 and puede_consultar_convenio(request.user),
        puede_consultar_inscripciones=has_institutional_permission(request.user, 'usuarios.consultar_inscripciones')))
