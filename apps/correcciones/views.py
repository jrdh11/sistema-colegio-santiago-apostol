"""Consultas privadas y acciones POST; nunca existe una vista de edición directa."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required, has_institutional_permission, institutional_permission_required
from apps.inscripciones.models import Inscripcion

from .catalog import CAMPOS_CORREGIBLES
from .forms import ObservacionesForm, RechazoForm, SolicitudCorreccionForm, nombre_campo, presentar_valor
from .models import Notificacion, SolicitudCorreccion
from .policy import es_autoridad, puede_resolver, puede_solicitar, puede_ver_solicitud
from .services import aprobar_solicitud, crear_solicitud, rechazar_solicitud


def _context(request, **extra):
    return {
        **dashboard_context(request), "modulo_actual": "correcciones",
        "puede_solicitar": puede_solicitar(request.user),
        "puede_consultar_correcciones": has_institutional_permission(
            request.user, "usuarios.consultar_inscripciones",
        ),
        "puede_autorizar": es_autoridad(request.user), **extra,
    }


def _pagination_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    return query.urlencode()


def _inscripcion(pk):
    return get_object_or_404(Inscripcion.objects.select_related(
        "estudiante", "ciclo_escolar", "oferta__jornada", "oferta__nivel",
        "oferta__grado", "oferta__carrera", "tarifa",
    ), pk=pk)


def _solicitudes_visibles(actor):
    solicitudes = SolicitudCorreccion.objects.select_related(
        "solicitante", "resuelto_por", "inscripcion__estudiante", "inscripcion__ciclo_escolar",
    )
    return solicitudes if es_autoridad(actor) else solicitudes.filter(solicitante=actor)


def _solicitud(request, identificador):
    solicitud = get_object_or_404(_solicitudes_visibles(request.user), identificador=identificador)
    if not puede_ver_solicitud(request.user, solicitud):
        raise PermissionDenied
    return solicitud


def _cambios(solicitud):
    return [
        {
            "etiqueta": CAMPOS_CORREGIBLES[clave].etiqueta,
            "grupo": CAMPOS_CORREGIBLES[clave].grupo,
            "anterior": presentar_valor(clave, solicitud.valores_anteriores[clave]),
            "propuesto": presentar_valor(clave, propuesto),
        }
        for clave, propuesto in solicitud.valores_propuestos.items()
    ]


def _errores_formulario(form, error):
    if hasattr(error, "message_dict"):
        for clave, errores in error.message_dict.items():
            nombre = nombre_campo(clave)
            form.add_error(nombre if nombre in form.fields else None, errores)
    else:
        form.add_error(None, error)
    form.preparar_campos()


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_GET
def bandeja(request):
    estado = request.GET.get("estado", SolicitudCorreccion.Estado.PENDIENTE)
    solicitudes = _solicitudes_visibles(request.user)
    if estado:
        if estado in SolicitudCorreccion.Estado.values:
            solicitudes = solicitudes.filter(estado=estado)
        else:
            solicitudes = solicitudes.none()
    page_obj = Paginator(solicitudes, 25).get_page(request.GET.get("page"))
    for solicitud in page_obj:
        solicitud.url_detalle = reverse("correcciones:detalle", kwargs={
            "identificador": solicitud.identificador,
        })
    return render(request, "correcciones/bandeja.html", _context(
        request, page_obj=page_obj, estado=estado,
        estados=SolicitudCorreccion.Estado.choices, pagination_query=_pagination_query(request),
    ))


@institutional_permission_required("usuarios.consultar_inscripciones")
@institutional_permission_required("usuarios.solicitar_correcciones_inscripcion")
@never_cache
@sensitive_post_parameters()
@require_http_methods(("GET", "POST"))
def solicitar(request, pk):
    if not puede_solicitar(request.user):
        raise PermissionDenied
    inscripcion = _inscripcion(pk)
    form = SolicitudCorreccionForm(
        request.POST if request.method == "POST" else None, inscripcion=inscripcion,
    )
    if request.method == "POST" and form.is_valid():
        try:
            solicitud = crear_solicitud(
                actor=request.user, inscripcion=inscripcion,
                propuestas=form.propuestas, motivo=form.cleaned_data["motivo"],
            )
        except ValidationError as error:
            _errores_formulario(form, error)
        else:
            messages.success(request, "Solicitud de corrección enviada.")
            return redirect("correcciones:detalle", identificador=solicitud.identificador)
    form.preparar_campos()
    return render(request, "correcciones/solicitar.html", _context(
        request, inscripcion=inscripcion, form=form, secciones=form.secciones,
    ))


def _render_detalle(request, solicitud, form_aprobar=None, form_rechazar=None, status=200):
    return render(request, "correcciones/detalle.html", _context(
        request, solicitud=solicitud, inscripcion=solicitud.inscripcion,
        cambios=_cambios(solicitud),
        puede_resolver=solicitud.estado == SolicitudCorreccion.Estado.PENDIENTE
        and puede_resolver(request.user, solicitud),
        form_aprobar=form_aprobar or ObservacionesForm(auto_id="id_aprobar_%s"),
        form_rechazar=form_rechazar or RechazoForm(auto_id="id_rechazar_%s"),
    ), status=status)


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_GET
def detalle(request, identificador):
    return _render_detalle(request, _solicitud(request, identificador))


@institutional_permission_required("usuarios.consultar_inscripciones")
@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@sensitive_post_parameters()
@require_POST
def aprobar(request, identificador):
    solicitud = _solicitud(request, identificador)
    if not puede_resolver(request.user, solicitud):
        raise PermissionDenied
    form = ObservacionesForm(request.POST, auto_id="id_aprobar_%s")
    if form.is_valid():
        try:
            solicitud = aprobar_solicitud(
                actor=request.user, solicitud=solicitud,
                observaciones=form.cleaned_data["observaciones"],
            )
        except ValidationError as error:
            _errores_formulario(form, error)
        else:
            if solicitud.estado == SolicitudCorreccion.Estado.OBSOLETA:
                messages.warning(request, "La solicitud quedó obsoleta; los datos originales cambiaron.")
            else:
                messages.success(request, "Corrección aprobada y aplicada.")
            return redirect("correcciones:detalle", identificador=solicitud.identificador)
    form.preparar_campos()
    return _render_detalle(request, solicitud, form_aprobar=form)


@institutional_permission_required("usuarios.consultar_inscripciones")
@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@sensitive_post_parameters()
@require_POST
def rechazar(request, identificador):
    solicitud = _solicitud(request, identificador)
    if not puede_resolver(request.user, solicitud):
        raise PermissionDenied
    form = RechazoForm(request.POST, auto_id="id_rechazar_%s")
    if form.is_valid():
        try:
            solicitud = rechazar_solicitud(
                actor=request.user, solicitud=solicitud,
                observaciones=form.cleaned_data["observaciones"],
            )
        except ValidationError as error:
            _errores_formulario(form, error)
        else:
            messages.success(request, "Solicitud de corrección rechazada.")
            return redirect("correcciones:detalle", identificador=solicitud.identificador)
    form.preparar_campos()
    return _render_detalle(request, solicitud, form_rechazar=form)


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_GET
def historial(request, pk):
    inscripcion = _inscripcion(pk)
    solicitudes = SolicitudCorreccion.objects.filter(inscripcion=inscripcion).select_related(
        "solicitante", "resuelto_por", "inscripcion__estudiante", "inscripcion__ciclo_escolar",
    )
    page_obj = Paginator(solicitudes, 25).get_page(request.GET.get("page"))
    for solicitud in page_obj:
        solicitud.cambios_presentados = _cambios(solicitud)
        solicitud.url_detalle = reverse("correcciones:detalle", kwargs={
            "identificador": solicitud.identificador,
        }) if puede_ver_solicitud(request.user, solicitud) else None
    return render(request, "correcciones/historial.html", _context(
        request, inscripcion=inscripcion, page_obj=page_obj,
        es_historial=True, pagination_query=_pagination_query(request),
    ))


@active_login_required
@never_cache
@require_GET
def notificaciones(request):
    avisos = Notificacion.objects.filter(destinatario=request.user).select_related(
        "solicitud__solicitante", "solicitud__inscripcion",
    )
    page_obj = Paginator(avisos, 25).get_page(request.GET.get("page"))
    for aviso in page_obj:
        aviso.url_solicitud = reverse("correcciones:detalle", kwargs={
            "identificador": aviso.solicitud.identificador,
        }) if puede_ver_solicitud(request.user, aviso.solicitud) else None
    return render(request, "correcciones/notificaciones.html", _context(
        request, modulo_actual="notificaciones", page_obj=page_obj,
        pagination_query=_pagination_query(request),
    ))


@active_login_required
@never_cache
@require_POST
def leer_notificacion(request, pk):
    if set(request.POST) - {"csrfmiddlewaretoken"}:
        raise PermissionDenied
    aviso = get_object_or_404(Notificacion, pk=pk, destinatario=request.user)
    if not aviso.leida:
        aviso.leida = True
        aviso.save(update_fields=("leida",))
    return redirect("correcciones:notificaciones")
