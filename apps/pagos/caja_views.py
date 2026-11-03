"""Caja institucional: las consultas no alteran jornadas ni movimientos."""

import time
import uuid

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required

from .caja_forms import AperturaCajaForm, ArqueoCajaForm, CierreCajaForm, FiltrosCajaForm, RangoCajaForm
from .caja_models import ArqueoCaja, JornadaCaja
from .caja_policy import (
    es_direccion_caja, puede_cerrar_caja, puede_abrir_caja, puede_arqueo, puede_consultar_caja,
)
from .caja_services import (
    abrir_caja, cerrar_caja, jornadas_visibles, movimientos_visibles,
    iniciar_arqueo_cierre, registrar_arqueo, reportes_rango, resumen_jornada,
)


SESSION_TOKENS = "csa_caja_general_operaciones"
TOKEN_LIFETIME = 2 * 60 * 60


def _context(request, **extra):
    return {
        **dashboard_context(request), "modulo_actual": "caja",
        "es_direccion_caja": es_direccion_caja(request.user),
        "puede_abrir_caja": puede_abrir_caja(request.user),
        "puede_arqueo": puede_arqueo(request.user),
        "puede_cerrar_caja": puede_cerrar_caja(request.user), **extra,
    }


def _exigir_consulta(actor):
    if not puede_consultar_caja(actor):
        raise PermissionDenied


def _jornada(request, pk):
    return get_object_or_404(jornadas_visibles(request.user).select_related("abierta_por", "cerrada_por"), pk=pk)


def _emitir_token(request, accion, jornada=None):
    ahora = time.time()
    tokens = {
        key: value for key, value in request.session.get(SESSION_TOKENS, {}).items()
        if value.get("actor") == request.user.pk and 0 <= ahora - value.get("emitido", 0) <= TOKEN_LIFETIME
    }
    tokens = dict(sorted(tokens.items(), key=lambda item: item[1]["emitido"])[-15:])
    token = str(uuid.uuid4())
    tokens[token] = {
        "actor": request.user.pk, "accion": accion,
        "jornada": jornada.pk if jornada else None, "emitido": ahora,
    }
    request.session[SESSION_TOKENS] = tokens
    return token


def _token_valido(request, token, accion, jornada=None):
    try:
        token = str(uuid.UUID(str(token)))
    except (ValueError, TypeError, AttributeError):
        return False
    registro = request.session.get(SESSION_TOKENS, {}).get(token, {})
    return bool(
        registro.get("actor") == request.user.pk and registro.get("accion") == accion
        and registro.get("jornada") == (jornada.pk if jornada else None)
        and 0 <= time.time() - registro.get("emitido", 0) <= TOKEN_LIFETIME
    )


def _validar_envio(request, form):
    form.is_valid()
    if request.FILES:
        form.add_error(None, "Este formulario no admite archivos.")


def _arqueos(jornada):
    return ArqueoCaja.objects.filter(jornada=jornada).select_related("contado_por").prefetch_related("denominaciones").order_by("-version")


@active_login_required
@never_cache
@require_GET
def estado(request):
    _exigir_consulta(request.user)
    jornadas = jornadas_visibles(request.user).select_related("abierta_por", "cerrada_por")
    jornada = jornadas.filter(estado__in=("ABIERTA", "EN_ARQUEO")).first()
    recientes = jornadas.filter(estado="CERRADA").order_by("-fecha_apertura", "-pk")[:10]
    from .custodia_policy import puede_control_caja, puede_inicializar_custodia, puede_operar_custodia
    from .custodia_models import OperacionConteoCaja
    from .custodia_models import EventoCustodiaCaja
    from .custodia_services import custodia_actual, operaciones_visibles
    custodia = custodia_actual(jornada) if jornada else None
    operaciones_caja = list(operaciones_visibles(request.user, jornada=jornada).select_related("iniciado_por", "receptor").order_by("-fecha_inicio")[:20]) if jornada else []
    entrega_pendiente = OperacionConteoCaja.objects.filter(jornada=jornada, tipo="ENTREGA", estado__in=("BORRADOR", "PENDIENTE"), vence_en__gt=timezone.now()).only("vence_en", "iniciado_por_id", "receptor_id", "identificador").first() if jornada else None
    return render(request, "pagos/caja/estado.html", _context(
        request, jornada=jornada,
        resumen=resumen_jornada(actor=request.user, jornada=jornada) if jornada else None,
        jornadas_recientes=recientes, fecha_local=timezone.localdate(),
        fuera_fecha=bool(jornada and jornada.fecha_operativa != timezone.localdate()),
        custodia=custodia, puede_control_caja=puede_control_caja(request.user),
        puede_inicializar_custodia=puede_inicializar_custodia(request.user),
        puede_entregar_caja=bool(custodia and custodia.responsable_id == request.user.pk and puede_operar_custodia(request.user)),
        operaciones_caja=operaciones_caja,
        entrega_pendiente=entrega_pendiente,
        puede_ver_entrega=bool(entrega_pendiente and (es_direccion_caja(request.user) or request.user.pk in (entrega_pendiente.iniciado_por_id, entrega_pendiente.receptor_id))),
        custodia_inicial=EventoCustodiaCaja.objects.filter(jornada=jornada, tipo="INICIALIZACION").select_related("responsable", "registrado_por").first() if jornada and es_direccion_caja(request.user) else None,
    ))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def abrir(request):
    if not puede_abrir_caja(request.user):
        raise PermissionDenied
    activa = jornadas_visibles(request.user).filter(estado__in=("ABIERTA", "EN_ARQUEO")).first()
    hoy = timezone.localdate()
    cerrada_hoy = jornadas_visibles(request.user).filter(estado="CERRADA", fecha_operativa=hoy).exists()
    form = AperturaCajaForm(
        request.POST if request.method == "POST" else None,
        initial={"fondo_inicial": "0.00", "token_operacion": _emitir_token(request, "ABRIR")} if request.method == "GET" else None,
    )
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "ABRIR"):
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                jornada, creada = abrir_caja(
                    actor=request.user, fondo_inicial=form.cleaned_data["fondo_inicial"],
                    token_operacion=form.cleaned_data["token_operacion"], confirmado=form.cleaned_data["confirmado"],
                    motivo_excepcional=form.cleaned_data["motivo_excepcional"],
                    confirmar_excepcional=form.cleaned_data["confirmar_excepcional"],
                )
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Caja abierta." if creada else "Esta apertura ya fue registrada.")
                return redirect("pagos:caja_estado")
    return render(request, "pagos/caja/apertura.html", _context(
        request, form=form, jornada_activa=activa, fecha_local=hoy, cerrada_hoy=cerrada_hoy,
        apertura_excepcional=cerrada_hoy,
    ))


@active_login_required
@never_cache
@require_GET
def movimientos(request):
    _exigir_consulta(request.user)
    jornada = _jornada(request, request.GET["jornada"]) if request.GET.get("jornada", "").isdigit() else None
    registros = movimientos_visibles(request.user, jornada=jornada)
    direccion = es_direccion_caja(request.user)
    ids_cajeros = registros.order_by().values_list("recibido_por_id", flat=True).distinct()
    cajeros = get_user_model().objects.filter(pk__in=ids_cajeros).order_by("first_name", "last_name", "pk") if direccion else [request.user]
    parametros = request.GET.copy()
    parametros.pop("page", None)
    parametros.pop("jornada", None)
    if not parametros:
        parametros["desde"] = (jornada.fecha_operativa if jornada else timezone.localdate()).isoformat()
        parametros["hasta"] = parametros["desde"]
    form = FiltrosCajaForm(parametros, cajeros=cajeros, direccion=direccion)
    if form.is_valid():
        datos = form.cleaned_data
        if datos.get("desde"):
            registros = registros.filter(jornada__fecha_operativa__gte=datos["desde"])
        if datos.get("hasta"):
            registros = registros.filter(jornada__fecha_operativa__lte=datos["hasta"])
        if datos.get("cajero"):
            registros = registros.filter(recibido_por_id=datos["cajero"])
        if datos.get("tipo"):
            registros = registros.filter(**{{"INSCRIPCION":"pago_inscripcion__isnull","MENSUALIDAD":"pago_mensualidad__isnull","EVENTO":"pago_evento__isnull"}[datos["tipo"]]:False})
        anulados = Q(pago_inscripcion__reversion__isnull=False) | Q(pago_mensualidad__reversion__isnull=False) | Q(pago_evento__reversion__isnull=False)
        if datos.get("estado") == "ANULADO":
            registros = registros.filter(anulados)
        elif datos.get("estado") == "CONFIRMADO":
            registros = registros.exclude(anulados)
    else:
        registros = registros.none()
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "pagos/caja/movimientos.html", _context(
        request, jornada=jornada, filtros=form,
        page_obj=Paginator(registros.order_by("-fecha", "-pk"), 25).get_page(request.GET.get("page")),
        pagination_query=query.urlencode(),
    ))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def arqueo(request, pk):
    if not puede_arqueo(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    if request.method == "GET" and jornada.estado == "CERRADA":
        return redirect("pagos:caja_reporte", pk=jornada.pk)
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    reenvio_inicio = request.method == "POST" and _token_valido(request, request.POST.get("token_operacion"), "INICIAR_ARQUEO", jornada)
    if jornada.estado == "ABIERTA" or reenvio_inicio:
        from .custodia_forms import IniciarControlForm
        inicio_form = IniciarControlForm(
            request.POST if request.method == "POST" else None,
            initial={"token_operacion": _emitir_token(request, "INICIAR_ARQUEO", jornada)} if request.method == "GET" else None,
        )
        if request.method == "POST":
            _validar_envio(request, inicio_form)
            if not _token_valido(request, request.POST.get("token_operacion"), "INICIAR_ARQUEO", jornada):
                inicio_form.add_error(None, "La solicitud expiró. Abre un formulario nuevo.")
            if inicio_form.is_valid():
                try:
                    iniciar_arqueo_cierre(actor=request.user, jornada=jornada, confirmado=inicio_form.cleaned_data["confirmado"])
                except ValidationError as error:
                    inicio_form.add_error(None, error.messages)
                else:
                    return redirect("pagos:caja_arqueo", pk=jornada.pk)
        return render(request, "pagos/caja/arqueo.html", _context(request, jornada=jornada, resumen=resumen, inicio_form=inicio_form, arqueos=_arqueos(jornada)))
    # El corte se guarda en la sesión, ligado al token del actor; no se toma del POST.
    if request.method == "GET":
        from .custodia_services import _corte_actual
        token = _emitir_token(request, "ARQUEO", jornada)
        tokens = request.session[SESSION_TOKENS]
        tokens[token]["corte"] = _corte_actual(jornada)[1]
        request.session[SESSION_TOKENS] = tokens
    form = ArqueoCajaForm(
        request.POST if request.method == "POST" else None, esperado=resumen["efectivo_esperado"],
        initial={"token_operacion": token} if request.method == "GET" else None,
    )
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "ARQUEO", jornada):
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                registro, creado = registrar_arqueo(
                    actor=request.user, jornada=jornada, desglose=form.cleaned_data["desglose"],
                    token_operacion=form.cleaned_data["token_operacion"], observaciones=form.cleaned_data["observaciones"],
                    confirmado=form.cleaned_data["confirmado"],
                    corte_revisado=request.session.get(SESSION_TOKENS, {}).get(str(form.cleaned_data["token_operacion"]), {}).get("corte", ""),
                )
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Arqueo registrado; los cobros están detenidos." if creado else "Este arqueo ya fue registrado.")
                return redirect("pagos:caja_revision", pk=jornada.pk)
    return render(request, "pagos/caja/arqueo.html", _context(
        request, jornada=jornada, resumen=resumen, form=form, arqueos=_arqueos(jornada),
    ))


def _render_revision(request, jornada, form=None):
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    ultimo = resumen.get("ultimo_arqueo")
    incidencias = bool(ultimo and (ultimo.diferencia != 0 or resumen["por_conciliar"] != 0))
    fuera_fecha = jornada.fecha_operativa != timezone.localdate()
    puede_cerrar = (
        jornada.estado == "EN_ARQUEO" and ultimo is not None
        and puede_cerrar_caja(request.user)
    )
    return render(request, "pagos/caja/revision.html", _context(
        request, jornada=jornada, resumen=resumen, arqueos=_arqueos(jornada),
        incidencias=incidencias, fuera_fecha=fuera_fecha, puede_cerrar_jornada=puede_cerrar,
        form=form or CierreCajaForm(
            incidencias=incidencias, fuera_fecha=fuera_fecha,
            initial={"arqueo_revisado": ultimo.identificador if ultimo else None, "token_operacion": _emitir_token(request, "CERRAR", jornada)},
        ),
    ))


@active_login_required
@never_cache
@require_GET
def revision(request, pk):
    if not puede_consultar_caja(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    if jornada.estado == "CERRADA":
        return redirect("pagos:caja_reporte", pk=jornada.pk)
    return _render_revision(request, jornada)


@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def cerrar(request, pk):
    if not puede_cerrar_caja(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    ultimo = resumen.get("ultimo_arqueo")
    form = CierreCajaForm(
        request.POST, incidencias=bool(ultimo and (ultimo.diferencia != 0 or resumen["por_conciliar"] != 0)),
        fuera_fecha=jornada.fecha_operativa != timezone.localdate(),
    )
    _validar_envio(request, form)
    if not _token_valido(request, request.POST.get("token_operacion"), "CERRAR", jornada):
        form.add_error(None, "La solicitud expiró o no es válida. Revisa de nuevo el cierre.")
    if form.is_valid():
        try:
            cerrar_caja(
                actor=request.user, jornada=jornada, confirmado=form.cleaned_data["confirmado"],
                confirmar_incidencias=form.cleaned_data["confirmar_incidencias"],
                observaciones=form.cleaned_data["observaciones"], motivo_fuera_fecha=form.cleaned_data["motivo_fuera_fecha"],
                arqueo_revisado=form.cleaned_data["arqueo_revisado"],
            )
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Jornada cerrada. El resumen histórico se conserva.")
            return redirect("pagos:caja_reporte", pk=jornada.pk)
    return _render_revision(request, jornada, form=form)


@active_login_required
@never_cache
@require_GET
def reporte(request, pk):
    _exigir_consulta(request.user)
    jornada = _jornada(request, pk)
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    from .custodia_services import operaciones_visibles
    from .custodia_models import ConciliacionEntregaCaja, EventoCustodiaCaja
    from .custodia_presentacion import datos_entrega
    operaciones = list(operaciones_visibles(request.user, jornada=jornada).select_related(
        "iniciado_por", "receptor", "cerrada_por", "evento_custodia__conciliacion",
    ).prefetch_related("denominaciones", Prefetch(
        "conciliaciones", queryset=ConciliacionEntregaCaja.objects.select_related("registrado_por", "operacion"),
    )).order_by("fecha_inicio"))
    for operacion in operaciones:
        operacion.evidencia_entrega = datos_entrega(actor=request.user, operacion=operacion)
    return render(request, "pagos/caja/reporte.html", _context(
        request, jornada=jornada, resumen=resumen,
        movimientos=movimientos_visibles(request.user, jornada=jornada).order_by("fecha", "pk"),
        arqueos=_arqueos(jornada),
        operaciones_caja=operaciones,
        custodia_inicial=EventoCustodiaCaja.objects.filter(jornada=jornada, tipo="INICIALIZACION").select_related("responsable", "registrado_por").first() if es_direccion_caja(request.user) else None,
    ))


@active_login_required
@never_cache
@require_GET
def reporte_intervalo(request):
    _exigir_consulta(request.user)
    parametros = request.GET.copy()
    if not parametros:
        parametros["desde"] = timezone.localdate().isoformat()
        parametros["hasta"] = parametros["desde"]
    form = RangoCajaForm(parametros)
    resultado = None
    if form.is_valid():
        try:
            resultado = reportes_rango(actor=request.user, desde=form.cleaned_data["desde"], hasta=form.cleaned_data["hasta"])
        except ValidationError as error:
            form.add_error(None, error.messages)
    return render(request, "pagos/caja/intervalo.html", _context(request, filtros=form, resultado=resultado))
