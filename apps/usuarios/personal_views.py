"""Interfaz institucional privada, separada de Django Admin técnico."""

from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required

from .caja import DelegacionCierreCaja, HabilitacionCaja, tiene_habilitacion_caja, ultima_habilitacion_caja
from .evento_permisos import DelegacionPermisoEvento, PERMISOS_EVENTO
from .personal_forms import ConfirmarCajaForm, ConfirmarCredencialesForm, CrearPersonalForm, DelegarCierreForm, DelegarEventoForm, EstadoPersonalForm, PermisosUnificadosForm
from .personal_permissions import administrador_tecnico, exigir_consulta_permisos, guardar_permisos, lista_permisos
from .personal_policy import (
    exigir_administracion_personal, exigir_habilitacion_caja, personal_autorizado,
    puede_administrar_personal, puede_delegar_cierre, puede_delegar_evento, puede_habilitar_caja, rol_personal,
)
from .personal_services import (
    cambiar_estado_personal, crear_personal, delegar_cierre_personal, delegar_evento_personal,
    habilitar_caja_personal, restablecer_credenciales_personal,
)


def _personal_required(operacion):
    def decorator(view):
        @active_login_required
        @wraps(view)
        def guarded(request, *args, **kwargs):
            exigir_administracion_personal(request.user, operacion)
            return view(request, *args, **kwargs)
        return guarded
    return decorator


def _context(request, **extra):
    return {**dashboard_context(request), "personal_actual": True, **extra}


def _cuenta(request, pk, operacion):
    cuenta = get_object_or_404(get_user_model(), pk=pk)
    exigir_administracion_personal(request.user, operacion, cuenta)
    return cuenta


def _detalle_context(request, cuenta, form_estado=None, form_caja=None, form_caja_mensualidad=None,
                     form_caja_evento=None, form_supervision=None, form_evento=None, form_permisos=None):
    grupos_permisos, editables, version = lista_permisos(request.user, cuenta)
    caja_habilitada = tiene_habilitacion_caja(cuenta)
    caja_mensualidad_habilitada = tiene_habilitacion_caja(cuenta, HabilitacionCaja.TipoCobro.MENSUALIDAD)
    ultima_evento = ultima_habilitacion_caja(cuenta,"EVENTO")
    ultima_caja = ultima_habilitacion_caja(cuenta)
    ultima_mensualidad = ultima_habilitacion_caja(cuenta, HabilitacionCaja.TipoCobro.MENSUALIDAD)
    delegacion_eventos = puede_delegar_evento(request.user, cuenta)
    codigos_individuales = set()
    historial_eventos = {}
    if delegacion_eventos:
        codigos_individuales = set(cuenta.user_permissions.filter(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename__in=[codigo for codigo, _ in PERMISOS_EVENTO],
        ).values_list("codename", flat=True))
        for evidencia in DelegacionPermisoEvento.objects.filter(usuario=cuenta).select_related("autorizado_por"):
            historial_eventos.setdefault(evidencia.codigo, evidencia)
    permisos_evento = [
        {"codigo": codigo, "etiqueta": etiqueta, "habilitado": codigo in codigos_individuales,
         "ultima": historial_eventos.get(codigo)}
        for codigo, etiqueta in PERMISOS_EVENTO
    ] if delegacion_eventos else []
    return _context(
        request, cuenta=cuenta, rol_cuenta=rol_personal(cuenta),
        grupos_permisos=grupos_permisos, puede_guardar_permisos=bool(editables),
        form_permisos=form_permisos or PermisosUnificadosForm(editables=editables, version=version),
        puede_delegar_cierre=puede_delegar_cierre(request.user, cuenta),
        puede_delegar_evento=delegacion_eventos,
        permisos_evento=permisos_evento,
        form_evento=form_evento or DelegarEventoForm(),
        supervision_habilitada=cuenta.user_permissions.filter(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename="aprobar_cierre_caja",
        ).exists(),
        ultima_delegacion_cierre=DelegacionCierreCaja.objects.filter(usuario=cuenta).first(),
        form_supervision=form_supervision or DelegarCierreForm(),
        form_estado=form_estado or EstadoPersonalForm(actor=request.user, cuenta=cuenta),
        puede_gestionar_estado=puede_administrar_personal(request.user, "estado", cuenta),
        puede_restablecer=puede_administrar_personal(request.user, "credenciales", cuenta),
        caja_evento_habilitada=tiene_habilitacion_caja(cuenta,"EVENTO"),
        form_caja_evento=form_caja_evento or ConfirmarCajaForm(habilitada=tiene_habilitacion_caja(cuenta,"EVENTO"),tipo_cobro="EVENTO",permite_anulaciones=bool(ultima_evento and ultima_evento.habilitada and ultima_evento.permite_anulaciones)),
        ultima_autorizacion_caja_evento=ultima_evento,
        caja_habilitada=caja_habilitada,
        ultima_autorizacion_caja=ultima_caja,
        puede_habilitar_caja=puede_habilitar_caja(request.user, cuenta),
        form_caja=form_caja or ConfirmarCajaForm(
            habilitada=caja_habilitada,
            permite_anulaciones=bool(ultima_caja and ultima_caja.habilitada and ultima_caja.permite_anulaciones),
        ),
        caja_mensualidad_habilitada=caja_mensualidad_habilitada,
        ultima_autorizacion_caja_mensualidad=ultima_mensualidad,
        form_caja_mensualidad=form_caja_mensualidad or ConfirmarCajaForm(
            habilitada=caja_mensualidad_habilitada, tipo_cobro=HabilitacionCaja.TipoCobro.MENSUALIDAD,
            permite_anulaciones=bool(ultima_mensualidad and ultima_mensualidad.habilitada and ultima_mensualidad.permite_anulaciones),
        ),
    )


@sensitive_variables()
def _respuesta_credenciales(request, cuenta, password, *, nuevas):
    # El secreto solo existe en esta respuesta: nunca en mensajes, sesiones o URLs.
    response = render(request, "usuarios/personal/credenciales.html", _context(
        request, cuenta=cuenta, temporal_password=password, credenciales_nuevas=nuevas,
    ))
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@_personal_required("consultar")
@never_cache
@require_http_methods(("GET",))
def listado(request):
    q = request.GET.get("q", "").strip()[:150]
    cuentas = personal_autorizado(request.user)
    for parte in q.split():
        cuentas = cuentas.filter(
            Q(first_name__icontains=parte) | Q(last_name__icontains=parte) | Q(username__icontains=parte),
        )
    page_obj = Paginator(cuentas, 25).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "usuarios/personal/listado.html", _context(
        request, page_obj=page_obj, q=q, pagination_query=query.urlencode(),
        puede_crear=puede_administrar_personal(request.user, "crear"),
    ))


@_personal_required("crear")
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
@sensitive_variables("password")
def crear(request):
    form = CrearPersonalForm(request.POST if request.method == "POST" else None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            cuenta, password = crear_personal(actor=request.user, datos=form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            return _respuesta_credenciales(request, cuenta, password, nuevas=True)
    return render(request, "usuarios/personal/crear.html", _context(request, form=form))


@_personal_required("consultar")
@never_cache
@require_http_methods(("GET",))
def detalle(request, pk):
    cuenta = _cuenta(request, pk, "consultar")
    return render(request, "usuarios/personal/detalle.html", _detalle_context(request, cuenta))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def permisos(request, pk):
    cuenta = get_object_or_404(get_user_model(), pk=pk)
    exigir_consulta_permisos(request.user, cuenta)
    grupos, editables, version = lista_permisos(request.user, cuenta)
    form = PermisosUnificadosForm(request.POST if request.method == "POST" else None,
                                  editables=editables, version=version)
    if request.method == "POST" and form.is_valid():
        try:
            guardar_permisos(actor=request.user, objetivo_pk=cuenta.pk,
                             seleccion=form.cleaned_data["permisos"],
                             version=form.cleaned_data["version"])
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Permisos individuales actualizados.")
            return redirect("personal:permisos" if administrador_tecnico(request.user) else "personal:detalle",
                            pk=cuenta.pk)
    if administrador_tecnico(request.user):
        return render(request, "usuarios/personal/permisos.html", _context(
            request, cuenta=cuenta, grupos_permisos=grupos, form_permisos=form,
            puede_guardar_permisos=bool(editables), acceso_tecnico=True,
        ), status=400 if form.errors else 200)
    return render(request, "usuarios/personal/detalle.html",
                  _detalle_context(request, cuenta, form_permisos=form),
                  status=400 if form.errors else 200)


@_personal_required("estado")
@never_cache
@require_http_methods(("POST",))
@sensitive_post_parameters()
def estado(request, pk):
    cuenta = _cuenta(request, pk, "estado")
    form = EstadoPersonalForm(request.POST, actor=request.user, cuenta=cuenta)
    if form.is_valid():
        try:
            cambiar_estado_personal(actor=request.user, objetivo_pk=cuenta.pk, activo=form.cleaned_data["is_active"])
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Estado de la cuenta actualizado.")
            return redirect("personal:detalle", pk=cuenta.pk)
    return render(request, "usuarios/personal/detalle.html", _detalle_context(request, cuenta, form), status=400)


@_personal_required("credenciales")
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
@sensitive_variables("password")
def restablecer(request, pk):
    cuenta = _cuenta(request, pk, "credenciales")
    form = ConfirmarCredencialesForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            cuenta, password = restablecer_credenciales_personal(actor=request.user, objetivo_pk=cuenta.pk)
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            return _respuesta_credenciales(request, cuenta, password, nuevas=False)
    return render(request, "usuarios/personal/restablecer.html", _context(request, cuenta=cuenta, form=form))


@_personal_required("consultar")
@never_cache
@require_http_methods(("POST",))
@sensitive_post_parameters()
def caja(request, pk):
    return _cambiar_caja(request, pk, HabilitacionCaja.TipoCobro.INSCRIPCION)


def _cambiar_caja(request, pk, tipo_cobro):
    cuenta = _cuenta(request, pk, "consultar")
    exigir_habilitacion_caja(request.user, cuenta)
    form = ConfirmarCajaForm(
        request.POST, habilitada=tiene_habilitacion_caja(cuenta, tipo_cobro), tipo_cobro=tipo_cobro,
    )
    if form.is_valid():
        try:
            habilitar_caja_personal(
                actor=request.user, objetivo_pk=cuenta.pk,
                habilitada=form.cleaned_data["habilitada"],
                tipo_cobro=tipo_cobro,
                permitir_anulaciones=form.cleaned_data["permitir_anulaciones"],
            )
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            nombre = dict(HabilitacionCaja.TipoCobro.choices)[tipo_cobro]
            messages.success(request, (
                f"Autorización de caja de {nombre} guardada." if form.cleaned_data["habilitada"]
                else f"Autorización de cobro de {nombre} revocada."
            ))
            return redirect("personal:detalle", pk=cuenta.pk)
    formulario = "form_caja_evento" if tipo_cobro == "EVENTO" else ("form_caja_mensualidad" if tipo_cobro == HabilitacionCaja.TipoCobro.MENSUALIDAD else "form_caja")
    return render(request, "usuarios/personal/detalle.html", _detalle_context(
        request, cuenta, **{formulario: form},
    ), status=400)


@_personal_required("consultar")
@never_cache
@require_http_methods(("POST",))
@sensitive_post_parameters()
def caja_mensualidad(request, pk):
    return _cambiar_caja(request, pk, HabilitacionCaja.TipoCobro.MENSUALIDAD)


@_personal_required("consultar")
@never_cache
@require_http_methods(("POST",))
@sensitive_post_parameters()
def caja_evento(request, pk):
    return _cambiar_caja(request, pk, "EVENTO")


@_personal_required("consultar")
@never_cache
@require_http_methods(("POST",))
@sensitive_post_parameters()
def supervision_cierre(request, pk):
    cuenta = _cuenta(request, pk, "consultar")
    if not puede_delegar_cierre(request.user, cuenta):
        raise PermissionDenied
    form = DelegarCierreForm(request.POST)
    if form.is_valid():
        try:
            habilitada = form.cleaned_data["accion"] == "HABILITAR"
            delegar_cierre_personal(actor=request.user, objetivo_pk=cuenta.pk,
                                    habilitada=habilitada)
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Supervisión de cierres habilitada." if habilitada else
                             "Supervisión de cierres revocada.")
            return redirect("personal:detalle", pk=cuenta.pk)
    return render(request, "usuarios/personal/detalle.html", _detalle_context(
        request, cuenta, form_supervision=form,
    ), status=400)


@_personal_required("consultar")
@never_cache
@require_http_methods(("POST",))
@sensitive_post_parameters()
def eventos(request, pk):
    cuenta = _cuenta(request, pk, "consultar")
    if not puede_delegar_evento(request.user, cuenta):
        raise PermissionDenied
    form = DelegarEventoForm(request.POST)
    if form.is_valid():
        try:
            habilitada = form.cleaned_data["accion"] == "HABILITAR"
            delegar_evento_personal(
                actor=request.user, objetivo_pk=cuenta.pk,
                codigo=form.cleaned_data["codigo"], habilitada=habilitada,
            )
        except ValidationError as error:
            form.add_error(None, error.messages)
        else:
            messages.success(request, "Permiso de cuota extraordinaria actualizado.")
            return redirect("personal:detalle", pk=cuenta.pk)
    return render(request, "usuarios/personal/detalle.html", _detalle_context(
        request, cuenta, form_evento=form,
    ), status=400)
