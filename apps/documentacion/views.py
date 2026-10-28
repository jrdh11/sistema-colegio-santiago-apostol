"""Consulta y recepción documental privada; toda escritura usa servicios auditados."""

import time
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import OperationalError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required
from apps.inscripciones.models import Inscripcion

from .catalogo_2027 import AVISO_CATALOGO_2027, AVISO_ENTREGA_POSTERIOR
from .forms import (
    EditarTipoDocumentoForm, EstadoDocumentoForm, PrepararListaForm,
    RequisitoForm, TipoDocumentoForm,
)
from .models import DocumentoInscripcion, RequisitoDocumental, TipoDocumento
from .policy import (
    puede_configurar_requisitos, puede_consultar_documentacion,
    puede_corregir_documentacion, puede_registrar_documentacion,
)
from .services import (
    actualizar_tipo_documento, configurar_requisito, crear_tipo_documento,
    preparar_documentacion, registrar_estado_documento, resumen_documentacion,
)


SESSION_TOKENS = "csa_documentacion_tokens"
TOKEN_LIFETIME = 2 * 60 * 60


def _exigir(permitido):
    if not permitido:
        raise PermissionDenied


def _contexto(request, **extra):
    en_expediente = request.resolver_match.url_name in {"panel", "preparar", "registrar_documento", "historial", "revisar_lista"}
    return {
        **dashboard_context(request), "modulo_actual": "inscripciones" if en_expediente else "documentacion",
        "puede_configurar": puede_configurar_requisitos(request.user),
        "aviso_catalogo_2027": AVISO_CATALOGO_2027,
        "aviso_entrega_posterior": AVISO_ENTREGA_POSTERIOR, **extra,
    }


def _token(request, accion, objetivo=""):
    ahora = time.time()
    recientes = {
        clave: valor for clave, valor in request.session.get(SESSION_TOKENS, {}).items()
        if valor.get("actor") == request.user.pk and 0 <= ahora - valor.get("fecha", 0) <= TOKEN_LIFETIME
    }
    recientes = dict(sorted(recientes.items(), key=lambda item: item[1]["fecha"])[-15:])
    nuevo = str(uuid.uuid4())
    recientes[nuevo] = {"actor": request.user.pk, "accion": accion, "objetivo": str(objetivo), "fecha": ahora}
    request.session[SESSION_TOKENS] = recientes
    return nuevo


def _validar_envio(request, form, accion, objetivo=""):
    valido = form.is_valid()
    if request.FILES:
        form.add_error(None, "Esta sección registra documentos físicos; no admite archivos digitales.")
        valido = False
    token = form.cleaned_data.get("token_operacion")
    registro = request.session.get(SESSION_TOKENS, {}).get(str(token), {})
    if token and not (
        registro.get("actor") == request.user.pk and registro.get("accion") == accion
        and registro.get("objetivo") == str(objetivo)
        and 0 <= time.time() - registro.get("fecha", 0) <= TOKEN_LIFETIME
    ):
        form.add_error(None, "El formulario venció o no corresponde a esta operación. Abre nuevamente la página.")
        valido = False
    return valido


def _error(form, error):
    if isinstance(error, OperationalError):
        form.add_error(None, "El registro está ocupado. Intenta de nuevo conservando este formulario.")
    elif hasattr(error, "message_dict"):
        for campo, errores in error.message_dict.items():
            for mensaje in errores:
                form.add_error(campo if campo in form.fields else None, mensaje)
    else:
        for mensaje in error.messages:
            form.add_error(None, mensaje)


def _inscripcion(pk):
    return get_object_or_404(Inscripcion.objects.select_related(
        "estudiante", "ciclo_escolar", "oferta__nivel", "oferta__carrera", "oferta__grado",
    ), pk=pk)


def _documento(identificador):
    return get_object_or_404(DocumentoInscripcion.objects.select_related(
        "lista__inscripcion__estudiante", "lista__inscripcion__ciclo_escolar",
        "requisito", "tipo_documento", "verificado_por",
    ), identificador=identificador)


def _ambitos(actor):
    return [valor for valor, _ in TipoDocumento.Ambito.choices if puede_configurar_requisitos(actor, valor)]


def _reglas(actor):
    return RequisitoDocumental.objects.select_related(
        "tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado", "creado_por",
    ).filter(tipo_documento__ambito__in=_ambitos(actor))


@never_cache
@active_login_required
@require_GET
def panel(request, pk):
    _exigir(puede_consultar_documentacion(request.user))
    inscripcion = _inscripcion(pk)
    resumen = resumen_documentacion(actor=request.user, inscripcion=inscripcion, version=int(request.GET["version"]) if request.GET.get("version", "").isdigit() else None)
    for documento in resumen["documentos"]:
        documento.puede_registrar = resumen["puede_registrar"] and documento.aplicabilidad not in ("POR_DEFINIR", "NO_APLICA")
    form = PrepararListaForm(initial={"token_operacion": _token(request, "preparar", pk)}) if resumen["puede_preparar"] else None
    return render(request, "documentacion/panel.html", _contexto(request, inscripcion=inscripcion, resumen=resumen, form=form))


@never_cache
@active_login_required
@require_POST
@sensitive_post_parameters()
def preparar(request, pk):
    _exigir(puede_registrar_documentacion(request.user))
    inscripcion = _inscripcion(pk)
    form = PrepararListaForm(request.POST)
    if _validar_envio(request, form, "preparar", pk):
        try:
            lista, creada = preparar_documentacion(actor=request.user, inscripcion=inscripcion, token_operacion=form.cleaned_data["token_operacion"])
        except (ValidationError, OperationalError) as error:
            _error(form, error)
        else:
            messages.success(request, "Lista documental preparada." if lista.configurada else "Requisitos pendientes de configuración")
            return redirect("documentacion:panel", pk=pk)
    form.preparar_campos()
    resumen = resumen_documentacion(actor=request.user, inscripcion=inscripcion)
    return render(request, "documentacion/panel.html", _contexto(request, inscripcion=inscripcion, resumen=resumen, form=form))


@never_cache
@active_login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def registrar_documento(request, identificador):
    _exigir(puede_registrar_documentacion(request.user))
    documento = _documento(identificador)
    inicial = {
        "token_operacion": _token(request, "estado", identificador) if request.method == "GET" else None,
        "version_revisada": documento.version, "estado": documento.estado,
        "observaciones": documento.observaciones,
    }
    form = EstadoDocumentoForm(request.POST if request.method == "POST" else None, actor=request.user, documento=documento, initial=inicial)
    if request.method == "POST" and _validar_envio(request, form, "estado", identificador):
        try:
            registrar_estado_documento(
                actor=request.user, documento=documento, **form.cleaned_data,
            )
        except (ValidationError, OperationalError) as error:
            _error(form, error)
        else:
            messages.success(request, "Registro documental actualizado.")
            return redirect("documentacion:panel", pk=documento.lista.inscripcion_id)
    form.preparar_campos()
    return render(request, "documentacion/registrar.html", _contexto(request, documento=documento, inscripcion=documento.lista.inscripcion, form=form))


@never_cache
@active_login_required
@require_GET
def historial(request, identificador):
    _exigir(puede_consultar_documentacion(request.user))
    documento = _documento(identificador)
    pagina = Paginator(documento.historial.select_related("actor", "verificado_por_anterior", "verificado_por_posterior"), 25).get_page(request.GET.get("page"))
    return render(request, "documentacion/historial.html", _contexto(request, documento=documento, inscripcion=documento.lista.inscripcion, page_obj=pagina))


@never_cache
@active_login_required
@require_GET
def catalogo(request):
    _exigir(puede_configurar_requisitos(request.user))
    tipos = TipoDocumento.objects.filter(ambito__in=_ambitos(request.user))
    return render(request, "documentacion/catalogo.html", _contexto(request, page_obj=Paginator(tipos, 25).get_page(request.GET.get("page"))))


@never_cache
@active_login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def tipo_nuevo(request):
    _exigir(puede_configurar_requisitos(request.user))
    form = TipoDocumentoForm(request.POST if request.method == "POST" else None, actor=request.user, initial={"token_operacion": _token(request, "tipo") if request.method == "GET" else None})
    if request.method == "POST" and _validar_envio(request, form, "tipo"):
        datos = {campo: form.cleaned_data[campo] for campo in ("codigo", "nombre", "descripcion", "ambito", "orden", "activo")}
        try:
            crear_tipo_documento(actor=request.user, datos=datos, token_operacion=form.cleaned_data["token_operacion"])
        except (ValidationError, OperationalError) as error:
            _error(form, error)
        else:
            messages.success(request, "Tipo de documento creado.")
            return redirect("documentacion:catalogo")
    form.preparar_campos()
    return render(request, "documentacion/tipo_form.html", _contexto(request, form=form))


@never_cache
@active_login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def tipo_editar(request, identificador):
    _exigir(puede_configurar_requisitos(request.user))
    tipo = get_object_or_404(TipoDocumento.objects.filter(ambito__in=_ambitos(request.user)), identificador=identificador)
    inicial = {campo: getattr(tipo, campo) for campo in ("nombre", "descripcion", "orden", "activo")}
    inicial["version_revisada"] = tipo.version
    inicial["token_operacion"] = _token(request, "tipo_editar", identificador) if request.method == "GET" else None
    form = EditarTipoDocumentoForm(request.POST if request.method == "POST" else None, initial=inicial)
    if request.method == "POST" and _validar_envio(request, form, "tipo_editar", identificador):
        try:
            actualizar_tipo_documento(
                actor=request.user, tipo=tipo,
                datos={campo: form.cleaned_data[campo] for campo in ("nombre", "descripcion", "orden", "activo")},
                token_operacion=form.cleaned_data["token_operacion"], motivo=form.cleaned_data["motivo"],
                version_revisada=form.cleaned_data["version_revisada"],
            )
        except (ValidationError, OperationalError) as error:
            _error(form, error)
        else:
            messages.success(request, "Tipo de documento actualizado; los expedientes conservan su información histórica.")
            return redirect("documentacion:catalogo")
    form.preparar_campos()
    return render(request, "documentacion/tipo_form.html", _contexto(request, form=form, tipo=tipo))


@never_cache
@active_login_required
@require_GET
def requisitos(request):
    _exigir(puede_configurar_requisitos(request.user))
    reglas = _reglas(request.user).filter(siguiente__isnull=True)
    return render(request, "documentacion/requisitos.html", _contexto(request, page_obj=Paginator(reglas, 25).get_page(request.GET.get("page"))))


def _requisito_form(request, requisito=None):
    accion, objetivo = ("requisito_versionar", requisito.identificador) if requisito else ("requisito", "")
    inicial = {campo: getattr(requisito, campo) for campo in ("tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado", "condicion", "obligatorio", "vigente")} if requisito else {}
    inicial["token_operacion"] = _token(request, accion, objetivo) if request.method == "GET" else None
    form = RequisitoForm(request.POST if request.method == "POST" else None, actor=request.user, requisito=requisito, initial=inicial)
    if request.method == "POST" and _validar_envio(request, form, accion, objetivo):
        try:
            configurar_requisito(
                actor=request.user, requisito=requisito,
                datos={campo: form.cleaned_data[campo] for campo in ("tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado", "condicion", "obligatorio", "vigente")},
                token_operacion=form.cleaned_data["token_operacion"], motivo=form.cleaned_data.get("motivo", ""),
            )
        except (ValidationError, OperationalError) as error:
            _error(form, error)
        else:
            messages.success(request, "Requisito documental configurado; las listas existentes conservan su versión.")
            return redirect("documentacion:requisitos")
    form.preparar_campos()
    return render(request, "documentacion/requisito_form.html", _contexto(request, form=form, requisito=requisito))


@never_cache
@active_login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def requisito_nuevo(request):
    _exigir(puede_configurar_requisitos(request.user))
    return _requisito_form(request)


@never_cache
@active_login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def requisito_versionar(request, identificador):
    _exigir(puede_configurar_requisitos(request.user))
    requisito = get_object_or_404(_reglas(request.user), identificador=identificador)
    return _requisito_form(request, requisito)


@never_cache
@active_login_required
@require_GET
def requisito_historial(request, identificador):
    _exigir(puede_configurar_requisitos(request.user))
    requisito = get_object_or_404(_reglas(request.user), identificador=identificador)
    versiones = _reglas(request.user).filter(clave=requisito.clave).order_by("-version")
    return render(request, "documentacion/requisito_historial.html", _contexto(request, requisito=requisito, page_obj=Paginator(versiones, 25).get_page(request.GET.get("page"))))


@never_cache
@active_login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def revisar_lista(request, pk):
    from .revision import previsualizar_revision, actualizar_lista
    from .forms import RevisionListaForm
    _exigir(puede_corregir_documentacion(request.user))
    inscripcion = _inscripcion(pk)
    plan = None
    bloqueo = ""
    try:
        plan = previsualizar_revision(actor=request.user, inscripcion=inscripcion)
    except ValidationError as error:
        bloqueo = " ".join(error.messages)
    form = RevisionListaForm(request.POST if request.method == "POST" else None, initial={
        "token_operacion": _token(request,"revision",pk) if request.method == "GET" else None,
        "huella": plan["huella"] if plan else "",
    })
    if request.method == "POST" and _validar_envio(request,form,"revision",pk):
        try:
            actualizar_lista(actor=request.user,inscripcion=inscripcion,**form.cleaned_data)
        except (ValidationError, OperationalError) as error:
            _error(form,error)
        else:
            messages.success(request,"Nueva versión de lista creada; evidencia anterior conservada.")
            return redirect("documentacion:panel",pk=pk)
    form.preparar_campos()
    return render(request,"documentacion/revisar_lista.html",_contexto(request,inscripcion=inscripcion,plan=plan,bloqueo=bloqueo,form=form))
