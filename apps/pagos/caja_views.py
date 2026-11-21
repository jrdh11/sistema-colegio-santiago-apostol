"""Caja institucional: las consultas no alteran jornadas ni movimientos."""

import time
import uuid

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required

from .caja_forms import (
    AperturaCajaForm, ArqueoCierreUnificadoForm, CompletarSolicitudCierreForm,
    CierreCajaForm, FiltrosCajaForm, RangoCajaForm,
    DecisionCierreForm, CancelarCierreForm, CorteCajaForm, RetiroCajaForm,
    EvidenciaDepositoForm, AutorizacionFondoForm,
)
from .caja_models import ArqueoCaja, JornadaCaja, MovimientoCaja
from .caja_control_models import AutorizacionFondoCaja, CorteCaja, SolicitudCierreCaja
from .caja_policy import (
    es_direccion_caja, puede_cerrar_caja, puede_abrir_caja, puede_arqueo, puede_consultar_caja, puede_aprobar_cierre,
)
from .caja_services import (
    abrir_caja, cerrar_caja, jornadas_visibles, movimientos_visibles,
    reportes_rango, resumen_jornada,
    registrar_arqueo_y_solicitar_cierre,
    solicitar_cierre_caja, cancelar_procedimiento_cierre, rechazar_cierre_caja, fondo_apertura_propuesto,
)
from .caja_control_services import datos_corte, registrar_corte_con_retiro, registrar_retiro, registrar_evidencia_deposito, autorizar_fondo_excepcional, FONDO_MINIMO


SESSION_TOKENS = "csa_caja_general_operaciones"
TOKEN_LIFETIME = 2 * 60 * 60


def _context(request, **extra):
    return {
        **dashboard_context(request), "modulo_actual": "caja",
        "es_direccion_caja": es_direccion_caja(request.user),
        "puede_abrir_caja": puede_abrir_caja(request.user),
        "puede_arqueo": puede_arqueo(request.user),
        "puede_cerrar_caja": puede_cerrar_caja(request.user), **extra,
        "puede_aprobar_cierre": puede_aprobar_cierre(request.user),
    }


def _exigir_consulta(actor):
    if not puede_consultar_caja(actor):
        raise PermissionDenied


def _jornada(request, pk):
    return get_object_or_404(jornadas_visibles(request.user).select_related("abierta_por", "cerrada_por"), pk=pk)


def _emitir_token(request, accion, jornada=None, solicitud=None):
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
        "solicitud": str(solicitud) if solicitud else None,
    }
    request.session[SESSION_TOKENS] = tokens
    return token


def _token_valido(request, token, accion, jornada=None, solicitud=None):
    try:
        token = str(uuid.UUID(str(token)))
    except (ValueError, TypeError, AttributeError):
        return False
    registro = request.session.get(SESSION_TOKENS, {}).get(token, {})
    return bool(
        registro.get("actor") == request.user.pk and registro.get("accion") == accion
        and registro.get("jornada") == (jornada.pk if jornada else None)
        and registro.get("solicitud") == (str(solicitud) if solicitud else None)
        and 0 <= time.time() - registro.get("emitido", 0) <= TOKEN_LIFETIME
    )


def _validar_envio(request, form):
    form.is_valid()
    if request.FILES:
        form.add_error(None, "Este formulario no admite archivos.")


def _arqueos(jornada):
    return ArqueoCaja.objects.filter(jornada=jornada).select_related("contado_por").prefetch_related("denominaciones").order_by("-version")


def _cierre_aprobado_del_cajero(actor, jornada_id):
    return SolicitudCierreCaja.objects.filter(
        jornada_id=jornada_id, jornada__estado=JornadaCaja.Estado.CERRADA, estado="APROBADA",
    ).filter(Q(solicitado_por_id=actor.pk) | Q(arqueo__contado_por_id=actor.pk)).select_related(
        "jornada", "arqueo", "decidido_por",
    ).first()


def _redirigir_a_cierre_propio(request, jornada):
    if not _cierre_aprobado_del_cajero(request.user, jornada.pk):
        raise PermissionDenied
    return redirect(f"{reverse('pagos:caja_estado')}?cierre={jornada.pk}")


@active_login_required
@never_cache
@require_GET
def estado(request):
    _exigir_consulta(request.user)
    try:
        cierre_id = int(request.GET.get("cierre", ""))
    except (TypeError, ValueError):
        cierre_id = None
    cierre_aprobado_propio = _cierre_aprobado_del_cajero(request.user, cierre_id) if cierre_id and 0 < cierre_id < 2**63 else None
    jornadas = jornadas_visibles(request.user).select_related("abierta_por", "cerrada_por")
    jornada = jornadas.filter(estado__in=("ABIERTA", "EN_ARQUEO")).first()
    recientes = jornadas.filter(estado="CERRADA").order_by("-fecha_apertura", "-pk")[:10] if es_direccion_caja(request.user) else ()
    from .custodia_policy import puede_control_caja, puede_inicializar_custodia, puede_operar_custodia
    from .custodia_models import OperacionConteoCaja
    from .custodia_models import EventoCustodiaCaja
    from .custodia_services import custodia_actual, operaciones_visibles
    custodia = custodia_actual(jornada) if jornada else None
    consulta_global = es_direccion_caja(request.user)
    cortes = CorteCaja.objects.filter(jornada=jornada).select_related("registrado_por") if jornada else CorteCaja.objects.none()
    retiros = MovimientoCaja.objects.filter(jornada=jornada).exclude(tipo_retiro="").select_related("recibido_por", "evidencia_deposito") if jornada else MovimientoCaja.objects.none()
    if not consulta_global:
        cortes = cortes.filter(registrado_por=request.user)
        retiros = retiros.filter(recibido_por=request.user)
    depositos_pendientes = MovimientoCaja.objects.filter(
        tipo_retiro=MovimientoCaja.TipoRetiro.DEPOSITO,
        evidencia_deposito__isnull=True,
    ).select_related("jornada").order_by("-fecha", "-pk")
    if not consulta_global:
        depositos_pendientes = depositos_pendientes.filter(recibido_por=request.user) if puede_abrir_caja(request.user) else MovimientoCaja.objects.none()
    operaciones_caja = list(operaciones_visibles(request.user, jornada=jornada).select_related("iniciado_por", "receptor").order_by("-fecha_inicio")[:20]) if jornada else []
    entrega_pendiente = OperacionConteoCaja.objects.filter(jornada=jornada, tipo="ENTREGA", estado__in=("BORRADOR", "PENDIENTE"), vence_en__gt=timezone.now()).only("vence_en", "iniciado_por_id", "receptor_id", "identificador").first() if jornada else None
    corte_pendiente = datos_corte(jornada) if jornada and jornada.estado == "ABIERTA" and jornada.fecha_operativa == timezone.localdate() and puede_abrir_caja(request.user) else None
    solicitud_pendiente = SolicitudCierreCaja.objects.filter(jornada=jornada, estado="PENDIENTE").select_related(
        "solicitado_por", "arqueo", "arqueo__contado_por",
    ).first() if jornada else None
    puede_decidir_cierre = bool(
        solicitud_pendiente and puede_aprobar_cierre(request.user)
        and request.user.pk not in (solicitud_pendiente.solicitado_por_id,
                                    solicitud_pendiente.arqueo.contado_por_id)
    )
    return render(request, "pagos/caja/estado.html", _context(
        request, jornada=jornada, cierre_aprobado_propio=cierre_aprobado_propio,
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
        solicitud_pendiente=solicitud_pendiente,
        mostrar_solicitud_cierre=bool(solicitud_pendiente and (
            puede_decidir_cierre or request.user.pk in (
                solicitud_pendiente.solicitado_por_id, solicitud_pendiente.arqueo.contado_por_id,
            )
        )),
        puede_decidir_cierre=puede_decidir_cierre,
        token_supervision=_emitir_token(request, "SUPERVISAR", jornada, solicitud_pendiente.identificador) if puede_decidir_cierre else None,
        cortes=cortes.order_by("-fecha")[:5],
        retiros=retiros.order_by("-fecha")[:10],
        depositos_pendientes=depositos_pendientes,
        fondo_minimo=FONDO_MINIMO,
        corte_pendiente=corte_pendiente, hora_corte=timezone.localtime().hour >= 16,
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
    cerrada_anterior, fondo_propuesto = fondo_apertura_propuesto()
    autorizaciones = list(AutorizacionFondoCaja.objects.filter(jornada_anterior=cerrada_anterior, jornada_apertura__isnull=True).order_by("-fecha")[:10]) if cerrada_anterior else []
    form = AperturaCajaForm(
        request.POST if request.method == "POST" else None,
        initial={"fondo_inicial": fondo_propuesto if fondo_propuesto is not None else "0.00", "token_operacion": _emitir_token(request, "ABRIR")} if request.method == "GET" else None,
        propuesto=fondo_propuesto, autorizaciones=autorizaciones,
    )
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "ABRIR"):
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                seleccion = form.cleaned_data["autorizacion_fondo"]
                autorizacion = next((fila for fila in autorizaciones if str(fila.identificador) == seleccion), None)
                jornada, creada = abrir_caja(
                    actor=request.user, fondo_inicial=autorizacion.fondo_autorizado if autorizacion else form.cleaned_data["fondo_inicial"],
                    autorizacion_fondo=seleccion or None,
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
        apertura_excepcional=cerrada_hoy, cerrada_anterior=cerrada_anterior, fondo_propuesto=fondo_propuesto,
        autorizaciones=autorizaciones,
    ))


@active_login_required
@never_cache
@require_GET
def movimientos(request):
    _exigir_consulta(request.user)
    jornada = _jornada(request, request.GET["jornada"]) if request.GET.get("jornada", "").isdigit() else None
    if jornada and not es_direccion_caja(request.user) and jornada.fecha_operativa != timezone.localdate():
        raise PermissionDenied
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
            if datos["tipo"] in ("DEPOSITO", "PROVEEDOR"):
                registros = registros.filter(tipo_retiro=datos["tipo"])
            else:
                registros = registros.filter(**{{"INSCRIPCION":"pago_inscripcion__isnull","MENSUALIDAD":"pago_mensualidad__isnull","EVENTO":"pago_evento__isnull"}[datos["tipo"]]:False})
        anulados = Q(pago_inscripcion__reversion__isnull=False) | Q(pago_mensualidad__reversion__isnull=False) | Q(pago_evento__reversion__isnull=False)
        if datos.get("estado") == "ANULADO":
            registros = registros.filter(tipo_retiro="").filter(anulados)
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
    if jornada.estado == "CERRADA":
        if es_direccion_caja(request.user):
            return redirect("pagos:caja_reporte", pk=jornada.pk)
        return _redirigir_a_cierre_propio(request, jornada)
    if SolicitudCierreCaja.objects.filter(jornada=jornada, estado="PENDIENTE").exists():
        return redirect("pagos:caja_revision", pk=jornada.pk)
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    ultimo = resumen.get("ultimo_arqueo")
    fuera_fecha = jornada.fecha_operativa != timezone.localdate()
    if jornada.estado == "EN_ARQUEO" and ultimo is not None:
        if request.method == "GET":
            token = _emitir_token(request, "COMPLETAR_CIERRE", jornada)
        form = CompletarSolicitudCierreForm(
            request.POST if request.method == "POST" else None,
            incidencias=bool(ultimo.diferencia or resumen["hay_incidencias_reversion"]),
            fuera_fecha=fuera_fecha,
            initial={"token_operacion": token, "arqueo_revisado": ultimo.identificador,
                     "observaciones": ultimo.observaciones} if request.method == "GET" else None,
        )
        if request.method == "POST":
            _validar_envio(request, form)
            if not _token_valido(request, request.POST.get("token_operacion"), "COMPLETAR_CIERRE", jornada):
                form.add_error(None, "La solicitud expiró. Actualiza el formulario.")
            if form.is_valid():
                try:
                    solicitar_cierre_caja(
                        actor=request.user, jornada=jornada, confirmado=True,
                        confirmar_incidencias=bool(ultimo.diferencia or resumen["hay_incidencias_reversion"]),
                        observaciones=form.cleaned_data["observaciones"],
                        motivo_fuera_fecha=form.cleaned_data["motivo_fuera_fecha"],
                        arqueo_revisado=form.cleaned_data["arqueo_revisado"],
                        token_operacion=form.cleaned_data["token_operacion"],
                    )
                except ValidationError as error:
                    form.add_error(None, error.messages)
                else:
                    return redirect("pagos:caja_revision", pk=jornada.pk)
        return render(request, "pagos/caja/arqueo.html", _context(
            request, jornada=jornada, resumen=resumen, completar_form=form,
            fuera_fecha=fuera_fecha,
        ))
    # La huella queda en la sesión, ligada al actor y al token; el POST no la decide.
    if request.method == "GET":
        from .custodia_services import _corte_actual
        token = _emitir_token(request, "ARQUEO_CIERRE", jornada)
        tokens = request.session[SESSION_TOKENS]
        tokens[token]["corte"] = _corte_actual(jornada)[1]
        request.session[SESSION_TOKENS] = tokens
    form = ArqueoCierreUnificadoForm(
        request.POST if request.method == "POST" else None, esperado=resumen["efectivo_esperado"],
        conciliacion_pendiente=resumen["hay_incidencias_reversion"], fuera_fecha=fuera_fecha,
        initial={"token_operacion": token} if request.method == "GET" else None,
    )
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "ARQUEO_CIERRE", jornada):
            form.add_error(None, "La solicitud expiró o no es válida. Abre un formulario nuevo.")
        if form.is_valid():
            try:
                registrar_arqueo_y_solicitar_cierre(
                    actor=request.user, jornada=jornada, desglose=form.cleaned_data["desglose"],
                    token_operacion=form.cleaned_data["token_operacion"], observaciones=form.cleaned_data["observaciones"],
                    motivo_fuera_fecha=form.cleaned_data["motivo_fuera_fecha"],
                    corte_revisado=request.session.get(SESSION_TOKENS, {}).get(str(form.cleaned_data["token_operacion"]), {}).get("corte", ""),
                )
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Arqueo registrado y cierre pendiente de aprobación.")
                return redirect("pagos:caja_revision", pk=jornada.pk)
    return render(request, "pagos/caja/arqueo.html", _context(
        request, jornada=jornada, resumen=resumen, form=form, fuera_fecha=fuera_fecha,
    ))


def _render_revision(request, jornada, form=None):
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    ultimo = resumen.get("ultimo_arqueo")
    incidencias = bool(ultimo and (ultimo.diferencia != 0 or resumen["hay_incidencias_reversion"]))
    fuera_fecha = jornada.fecha_operativa != timezone.localdate()
    puede_cerrar = (
        jornada.estado == "EN_ARQUEO" and ultimo is not None
        and puede_cerrar_caja(request.user)
    )
    solicitud_pendiente = SolicitudCierreCaja.objects.filter(jornada=jornada, estado="PENDIENTE").select_related("arqueo", "solicitado_por").first()
    return render(request, "pagos/caja/revision.html", _context(
        request, jornada=jornada, resumen=resumen, arqueos=_arqueos(jornada),
        incidencias=incidencias, fuera_fecha=fuera_fecha, puede_cerrar_jornada=puede_cerrar and not solicitud_pendiente,
        solicitud_pendiente=solicitud_pendiente,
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
        if es_direccion_caja(request.user):
            return redirect("pagos:caja_reporte", pk=jornada.pk)
        return _redirigir_a_cierre_propio(request, jornada)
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
        request.POST, incidencias=bool(ultimo and (ultimo.diferencia != 0 or resumen["hay_incidencias_reversion"])),
        fuera_fecha=jornada.fecha_operativa != timezone.localdate(),
    )
    _validar_envio(request, form)
    if not _token_valido(request, request.POST.get("token_operacion"), "CERRAR", jornada):
        form.add_error(None, "La solicitud expiró o no es válida. Revisa de nuevo el cierre.")
    if form.is_valid():
        try:
            solicitar_cierre_caja(
                actor=request.user, jornada=jornada, confirmado=form.cleaned_data["confirmado"],
                confirmar_incidencias=form.cleaned_data["confirmar_incidencias"],
                observaciones=form.cleaned_data["observaciones"], motivo_fuera_fecha=form.cleaned_data["motivo_fuera_fecha"],
                arqueo_revisado=form.cleaned_data["arqueo_revisado"],
                token_operacion=form.cleaned_data["token_operacion"],
            )
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Solicitud de cierre enviada para supervisión.")
            return redirect("pagos:caja_revision", pk=jornada.pk)
    return _render_revision(request, jornada, form=form)


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def resolver_cierre(request, pk):
    if not puede_aprobar_cierre(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    solicitud = SolicitudCierreCaja.objects.filter(jornada=jornada, estado="PENDIENTE").select_related("arqueo", "solicitado_por").first()
    if solicitud is None:
        return redirect("pagos:caja_revision", pk=pk)
    if solicitud.solicitado_por_id == request.user.pk or solicitud.arqueo.contado_por_id == request.user.pk:
        raise PermissionDenied
    form = DecisionCierreForm(request.POST if request.method == "POST" else None,
                             initial={"token_operacion": _emitir_token(request, "SUPERVISAR", jornada, solicitud.identificador)} if request.method == "GET" else None)
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "SUPERVISAR", jornada, solicitud.identificador):
            form.add_error(None, "Actualiza la revisión antes de decidir.")
        if form.is_valid():
            try:
                if form.cleaned_data["decision"] == "APROBAR":
                    cerrar_caja(actor=request.user, jornada=jornada, confirmado=True,
                                solicitud=solicitud.identificador, arqueo_revisado=solicitud.arqueo.identificador,
                                confirmar_incidencias=solicitud.confirmar_incidencias,
                                observaciones=solicitud.observaciones, motivo_fuera_fecha=solicitud.motivo_fuera_fecha)
                else:
                    rechazar_cierre_caja(actor=request.user, solicitud=solicitud.identificador,
                                         motivo=form.cleaned_data["motivo"], confirmado=True)
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Decisión de cierre registrada.")
                return redirect("pagos:caja_estado")
    return render(request, "pagos/caja/decision.html", _context(request, jornada=jornada, solicitud=solicitud,
                  resumen=resumen_jornada(actor=request.user, jornada=jornada, supervision=True), form=form))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def cancelar_cierre(request, pk):
    if not puede_cerrar_caja(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    form = CancelarCierreForm(request.POST if request.method == "POST" else None,
                             initial={"token_operacion": _emitir_token(request, "CANCELAR_CIERRE", jornada)} if request.method == "GET" else None)
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "CANCELAR_CIERRE", jornada):
            form.add_error(None, "Actualiza el formulario de cancelación.")
        if form.is_valid():
            try:
                cancelar_procedimiento_cierre(actor=request.user, jornada=jornada,
                    motivo=form.cleaned_data["motivo"], confirmado=form.cleaned_data["confirmado"])
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Procedimiento de cierre cancelado con motivo.")
                return redirect("pagos:caja_estado")
    return render(request, "pagos/caja/accion.html", _context(request, jornada=jornada, form=form,
                  titulo="Cancelar cierre y reanudar jornada", boton="Cancelar cierre"))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def corte(request, pk):
    if not puede_abrir_caja(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    corte_pendiente = datos_corte(jornada)
    esperado_formulario = corte_pendiente["saldo_actual"]
    if request.method == "POST" and _token_valido(request, request.POST.get("token_operacion"), "CORTE", jornada):
        corte_anterior = CorteCaja.objects.filter(
            token_operacion=request.POST["token_operacion"], jornada=jornada, registrado_por=request.user,
        ).first()
        if corte_anterior:
            esperado_formulario = corte_anterior.efectivo_esperado
    form = CorteCajaForm(request.POST if request.method == "POST" else None,
                         initial={"token_operacion": _emitir_token(request, "CORTE", jornada)} if request.method == "GET" else None,
                         esperado=esperado_formulario)
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "CORTE", jornada):
            form.add_error(None, "Actualiza el formulario de corte.")
        if form.is_valid():
            try:
                _, retiro_registrado, _ = registrar_corte_con_retiro(actor=request.user, jornada=jornada,
                    token_operacion=form.cleaned_data["token_operacion"],
                    observaciones=form.cleaned_data["observaciones"],
                    confirmado=form.cleaned_data["confirmado"],
                    desglose=form.cleaned_data["desglose"],
                    retirar_deposito=form.cleaned_data["retirar_deposito"],
                    monto_retiro=form.cleaned_data["monto_retiro"],
                    entidad_financiera=form.cleaned_data["entidad_financiera"],
                    observaciones_retiro=form.cleaned_data["observaciones_retiro"])
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Corte diario y retiro bancario registrados." if retiro_registrado else "Corte diario registrado.")
                return redirect("pagos:caja_estado")
    corte_habilitado = bool(
        jornada.estado == JornadaCaja.Estado.ABIERTA and jornada.fecha_operativa == timezone.localdate()
        and timezone.localtime().hour >= 16 and corte_pendiente["puede_cortar"]
    )
    return render(request, "pagos/caja/accion.html", _context(request, jornada=jornada, form=form,
                  titulo="Corte diario de caja", boton="Registrar corte", corte_pendiente=corte_pendiente,
                  corte_habilitado=corte_habilitado, resumen=resumen_jornada(actor=request.user, jornada=jornada)))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def retiro(request, pk):
    if not puede_abrir_caja(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    form = RetiroCajaForm(request.POST if request.method == "POST" else None,
                          initial={"token_operacion": _emitir_token(request, "RETIRO", jornada)} if request.method == "GET" else None)
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "RETIRO", jornada):
            form.add_error(None, "Actualiza el formulario de retiro.")
        if form.is_valid():
            try:
                registrar_retiro(
                    actor=request.user, jornada=jornada, tipo="DEPOSITO",
                    monto=form.cleaned_data["monto"], destinatario=form.cleaned_data["destinatario"],
                    referencia="", motivo="Retiro bancario independiente",
                    observaciones=form.cleaned_data["observaciones"],
                    token_operacion=form.cleaned_data["token_operacion"],
                    confirmado=form.cleaned_data["confirmado"],
                )
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Retiro para depósito bancario registrado.")
                return redirect("pagos:caja_estado")
    return render(request, "pagos/caja/accion.html", _context(request, jornada=jornada, form=form,
                  titulo="Retiro para depósito bancario", boton="Registrar retiro", resumen=resumen,
                  disponible=max(resumen["efectivo_esperado"] - FONDO_MINIMO, 0)))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def deposito(request, identificador):
    if not puede_abrir_caja(request.user) and not es_direccion_caja(request.user):
        raise PermissionDenied
    retiro_registrado = get_object_or_404(MovimientoCaja, identificador=identificador, tipo_retiro="DEPOSITO")
    if retiro_registrado.recibido_por_id != request.user.pk and not es_direccion_caja(request.user):
        raise PermissionDenied
    form = EvidenciaDepositoForm(request.POST if request.method == "POST" else None,
                                 initial={"token_operacion": _emitir_token(request, "DEPOSITO", retiro_registrado.jornada)} if request.method == "GET" else None)
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "DEPOSITO", retiro_registrado.jornada):
            form.add_error(None, "Actualiza el formulario de depósito.")
        if form.is_valid():
            try:
                registrar_evidencia_deposito(actor=request.user, movimiento=identificador, **form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Evidencia bancaria registrada.")
                if es_direccion_caja(request.user) or retiro_registrado.jornada.fecha_operativa == timezone.localdate():
                    return redirect("pagos:caja_reporte", pk=retiro_registrado.jornada_id)
                return redirect("pagos:caja_estado")
    return render(request, "pagos/caja/accion.html", _context(request, jornada=retiro_registrado.jornada,
                  retiro_registrado=retiro_registrado,
                  form=form, titulo="Registrar evidencia del depósito", boton="Confirmar evidencia"))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def fondo_excepcional(request):
    if not es_direccion_caja(request.user):
        raise PermissionDenied
    anterior, propuesto = fondo_apertura_propuesto()
    if anterior is None:
        return redirect("pagos:caja_abrir")
    form = AutorizacionFondoForm(request.POST if request.method == "POST" else None,
                                initial={"token_operacion": _emitir_token(request, "FONDO_EXCEPCIONAL")} if request.method == "GET" else None)
    if request.method == "POST":
        _validar_envio(request, form)
        if not _token_valido(request, request.POST.get("token_operacion"), "FONDO_EXCEPCIONAL"):
            form.add_error(None, "Actualiza el formulario de excepción.")
        if form.is_valid():
            try:
                autorizar_fondo_excepcional(actor=request.user, **form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error.messages)
            else:
                messages.success(request, "Fondo excepcional autorizado y auditado.")
                return redirect("pagos:caja_estado")
    return render(request, "pagos/caja/accion.html", _context(request, form=form,
                  titulo="Autorizar fondo excepcional", boton="Autorizar fondo", fondo_propuesto=propuesto))


@active_login_required
@never_cache
@require_GET
def reporte(request, pk):
    _exigir_consulta(request.user)
    jornada = _jornada(request, pk)
    if not es_direccion_caja(request.user) and jornada.estado == JornadaCaja.Estado.CERRADA and jornada.fecha_operativa != timezone.localdate():
        return _redirigir_a_cierre_propio(request, jornada)
    resumen = resumen_jornada(actor=request.user, jornada=jornada)
    consulta_global = es_direccion_caja(request.user)
    cortes = CorteCaja.objects.filter(jornada=jornada).select_related("registrado_por").order_by("fecha", "pk")
    retiros = MovimientoCaja.objects.filter(jornada=jornada).exclude(tipo_retiro="").select_related("recibido_por", "evidencia_deposito").order_by("fecha", "pk")
    solicitudes = SolicitudCierreCaja.objects.filter(jornada=jornada).select_related("solicitado_por", "decidido_por", "arqueo").order_by("fecha_solicitud")
    if not consulta_global:
        cortes = cortes.filter(registrado_por=request.user)
        retiros = retiros.filter(recibido_por=request.user)
        solicitudes = solicitudes.filter(solicitado_por=request.user)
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
        arqueos=_arqueos(jornada) if consulta_global else _arqueos(jornada).filter(contado_por=request.user),
        operaciones_caja=operaciones,
        custodia_inicial=EventoCustodiaCaja.objects.filter(jornada=jornada, tipo="INICIALIZACION").select_related("responsable", "registrado_por").first() if es_direccion_caja(request.user) else None,
        cortes=cortes, retiros=retiros, solicitudes_cierre=solicitudes,
    ))


@active_login_required
@never_cache
@require_GET
def imprimir_corte(request, pk, identificador):
    _exigir_consulta(request.user)
    jornada = _jornada(request, pk)
    corte = get_object_or_404(CorteCaja.objects.select_related("registrado_por"), jornada=jornada,
                              identificador=identificador)
    if not (es_direccion_caja(request.user) or
            corte.registrado_por_id == request.user.pk and jornada.fecha_operativa == timezone.localdate()):
        raise PermissionDenied
    return render(request, "pagos/caja/documento.html", {
        "titulo": "Corte de Caja General", "jornada": jornada,
        "fecha_documento": corte.fecha, "referencia": corte.identificador,
        "saldo_anterior": corte.saldo_anterior, "ingresos": corte.ingresos_periodo,
        "retiros": corte.retiros_periodo, "saldo_final": corte.efectivo_esperado,
        "total_contado": corte.total_contado, "diferencia": corte.diferencia,
        "grupos_denominaciones": corte.grupos_denominaciones,
        "responsable": corte.registrado_por, "supervisor": None,
        "observaciones": corte.observaciones,
    })


@active_login_required
@never_cache
@require_GET
def imprimir_cierre(request, pk):
    if not es_direccion_caja(request.user):
        raise PermissionDenied
    jornada = _jornada(request, pk)
    if jornada.estado != JornadaCaja.Estado.CERRADA or not jornada.arqueo_cierre_id:
        raise PermissionDenied
    arqueo = ArqueoCaja.objects.select_related("contado_por").prefetch_related("denominaciones").get(
        pk=jornada.arqueo_cierre_id)
    return render(request, "pagos/caja/documento.html", {
        "titulo": "Cierre de Caja General", "jornada": jornada,
        "fecha_documento": jornada.fecha_cierre, "referencia": jornada.identificador,
        "saldo_anterior": arqueo.fondo_inicial, "ingresos": arqueo.ingresos_brutos,
        "retiros": arqueo.retiros_total, "saldo_final": arqueo.efectivo_esperado,
        "total_contado": arqueo.total_contado, "diferencia": arqueo.diferencia,
        "grupos_denominaciones": arqueo.grupos_denominaciones,
        "responsable": arqueo.contado_por, "supervisor": jornada.cerrada_por,
        "observaciones": arqueo.observaciones,
    })


@active_login_required
@never_cache
@require_GET
def reporte_intervalo(request):
    if not es_direccion_caja(request.user):
        raise PermissionDenied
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
