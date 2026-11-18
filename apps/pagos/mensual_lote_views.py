"""Selección y comprobante privado de mensualidades cobradas en una operación."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required
from apps.inscripciones.models import Inscripcion

from .mensual_forms import CobroLoteMensualForm
from .mensual_lote import (
    confirmar_lote, filas_cobrables, leer_revision, pagos_del_lote, preparar_lote,
    presentacion_comprobante,
)
from .mensual_policy import puede_consultar_mensualidades
from .policy import puede_registrar_mensualidad
from .recepcion_presentacion import direccion_sistema


def _context(request, **extra):
    return {**dashboard_context(request), "modulo_actual": "inscripciones", **extra}


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def cobrar(request, pk):
    if not puede_consultar_mensualidades(request.user) or not puede_registrar_mensualidad(request.user):
        raise PermissionDenied
    inscripcion = get_object_or_404(Inscripcion.objects.select_related(
        "estudiante", "ciclo_escolar", "oferta__nivel", "oferta__grado", "oferta__carrera",
    ), pk=pk)
    if inscripcion.estado != Inscripcion.Estado.INSCRITO:
        raise PermissionDenied
    filas = []
    form = None
    error = None
    try:
        disponibles = filas_cobrables(inscripcion)
    except ValidationError as exc:
        disponibles, error = [], " ".join(exc.messages)
    if request.method == "GET" and request.GET.getlist("mes"):
        try:
            ids = [int(value) for value in request.GET.getlist("mes")]
            revision, filas = preparar_lote(actor=request.user, inscripcion=inscripcion, ids=ids)
            form = CobroLoteMensualForm(initial={"revision": revision})
        except (ValueError, ValidationError) as exc:
            error = "La selección no es válida o cambió. Selecciona las mensualidades nuevamente."
    elif request.method == "POST":
        form = CobroLoteMensualForm(request.POST)
        form.is_valid()
        if request.FILES:
            form.add_error(None, "Este formulario no admite archivos.")
        if form.is_valid():
            try:
                token, _, _ = confirmar_lote(
                    actor=request.user, inscripcion=inscripcion,
                    revision=form.cleaned_data["revision"],
                    confirmado=form.cleaned_data["confirmar_cobro"],
                    confirmar_mora=form.cleaned_data["confirmar_mora"],
                    origen_pago=form.cleaned_data["origen_pago"],
                    tercero_financiador=form.cleaned_data["tercero_financiador"],
                    observaciones=form.cleaned_data["observaciones"],
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                return redirect("pagos:mensualidades_lote_comprobante", pk=pk, token=token)
        try:
            _, firmadas = leer_revision(request.POST.get("revision", ""), actor=request.user, inscripcion=inscripcion)
            filas = filas_cobrables(inscripcion, [fila[0] for fila in firmadas])
        except ValidationError:
            form = None
            error = "La revisión expiró o cambió. Selecciona las mensualidades nuevamente."
    total = sum((fila["total"] for fila in filas), start=0)
    return render(request, "pagos/mensualidades/lote.html", _context(
        request, inscripcion=inscripcion, disponibles=disponibles, filas=filas,
        total=total, form=form, error=error,
        requiere_mora=any(fila["resumen"]["elegible"] for fila in filas),
    ))


@active_login_required
@never_cache
@require_GET
def comprobante(request, pk, token):
    if not puede_consultar_mensualidades(request.user):
        raise PermissionDenied
    inscripcion = get_object_or_404(Inscripcion.objects.select_related(
        "estudiante", "ciclo_escolar", "oferta__nivel", "oferta__grado", "oferta__carrera",
    ), pk=pk)
    pagos = pagos_del_lote(inscripcion, token)
    if not pagos:
        raise PermissionDenied
    total = sum((pago.monto for pago in pagos), start=0)
    return render(request, "pagos/mensualidades/lote_comprobante.html", _context(
        request, inscripcion=inscripcion, pagos=pagos, total=total,
        pago=pagos[0], referencia=f"CSA-MC-{token.hex.upper()}",
        direccion_sistema=direccion_sistema(request),
        **presentacion_comprobante(pagos),
    ))
