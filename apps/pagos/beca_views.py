import uuid
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.debug import sensitive_post_parameters
from apps.core.permissions import active_login_required
from apps.inscripciones.models import Inscripcion
from .beca_models import BecaEstudiante
from .mensual_models import Mensualidad
from .mensual_views import _context
from .beca_forms import SolicitudBecaForm, ResolucionBecaForm, AplicarBecaForm
from .beca_services import (puede_consultar_becas, puede_solicitar_beca, puede_resolver_beca,
    solicitar_beca, resolver_beca, preview_aplicacion, aplicar_beca_existente,
    externa_activa, revision_clasificacion_externa, clasificar_externa)

def contexto_becas(actor, inscripcion):
    if not puede_consultar_becas(actor):
        return {}
    activa = externa_activa(inscripcion)
    historica = BecaEstudiante.objects.filter(inscripcion=inscripcion, tipo="EXTERNA",
        estado__in=("REGISTRADA", "APROBADA", "SOLICITADA")
        ).exclude(porcentaje__isnull=True, monto_fijo__isnull=True).order_by("pk").first()
    return {"becas_visibles": True, "becas": inscripcion.becas.select_related("registrado_por", "aprobado_por").prefetch_related("historial__actor"),
        "puede_solicitar_beca": puede_solicitar_beca(actor), "puede_resolver_beca": puede_resolver_beca(actor),
        "beca_externa_activa": activa,
        "beca_externa_historica": historica,
        "revision_beca_externa": revision_clasificacion_externa(actor=actor, inscripcion=inscripcion) if puede_solicitar_beca(actor) else ""}

@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def solicitar(request, pk):
    if not puede_solicitar_beca(request.user):
        raise PermissionDenied
    inscripcion = get_object_or_404(Inscripcion, pk=pk)
    form = SolicitudBecaForm(request.POST if request.method == "POST" else None,
        initial={"token_operacion": uuid.uuid4(), "tipo": "INTERNA", "modalidad": "PORCENTAJE",
            "mes_inicial": 1, "mes_final": 10})
    if request.method == "POST" and form.is_valid():
        try:
            solicitar_beca(actor=request.user, inscripcion=inscripcion, datos=form.cleaned_data, token_operacion=form.cleaned_data["token_operacion"])
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Solicitud de beca interna registrada para resolución de Dirección.")
            return redirect("pagos:becas_panel", pk=pk)
    return render(request, "pagos/becas/form.html", _context(request, inscripcion=inscripcion, form=form,
        titulo="Solicitar beca interna", formulario_interno=True))

@active_login_required
@never_cache
@require_POST
@sensitive_post_parameters()
def clasificacion_externa(request, pk):
    if not puede_solicitar_beca(request.user):
        raise PermissionDenied
    inscripcion = get_object_or_404(Inscripcion, pk=pk)
    if set(request.POST) != {"csrfmiddlewaretoken", "revision", "activar"} or any(
        len(request.POST.getlist(c)) != 1 for c in ("revision", "activar")
    ) or request.POST["activar"] not in ("1", "0"):
        return HttpResponseBadRequest("La acción sobre la beca externa no es válida.")
    try:
        clasificar_externa(actor=request.user, inscripcion=inscripcion,
            activa=request.POST["activar"] == "1", revision=request.POST["revision"])
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Beca externa actualizada en el historial.")
    return redirect("inscripciones:ficha", pk=pk)

@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def panel(request, pk):
    if not puede_consultar_becas(request.user):
        raise PermissionDenied
    inscripcion = get_object_or_404(Inscripcion, pk=pk)
    form = ResolucionBecaForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if not puede_resolver_beca(request.user):
            raise PermissionDenied
        # The selected scholarship travels in the URL query, not in editable financial fields.
        beca = get_object_or_404(BecaEstudiante, pk=request.GET.get("beca"), inscripcion=inscripcion)
        if form.is_valid():
            try:
                resolver_beca(actor=request.user, beca=beca, accion=form.cleaned_data["accion"], motivo=form.cleaned_data["motivo"])
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, "Resolución registrada; las cuotas existentes conservan su estado.")
                return redirect("pagos:becas_panel", pk=pk)
    return render(request, "pagos/becas/panel.html", _context(request, inscripcion=inscripcion,
        **contexto_becas(request.user, inscripcion), cuotas=inscripcion.mensualidades.all(), form=form))

@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def aplicar(request, beca_id, cuota_id):
    if not puede_resolver_beca(request.user):
        raise PermissionDenied
    beca = get_object_or_404(BecaEstudiante, pk=beca_id)
    cuota = get_object_or_404(Mensualidad, pk=cuota_id, inscripcion=beca.inscripcion)
    valores = None
    bloqueo = ""
    form = None
    try:
        valores, token = preview_aplicacion(actor=request.user, beca=beca, cuenta=cuota)
        form = AplicarBecaForm(request.POST if request.method == "POST" else None, initial={"token": token})
        if request.method == "POST" and form.is_valid():
            aplicar_beca_existente(actor=request.user, beca=beca, cuenta=cuota,
                token=form.cleaned_data["token"], motivo=form.cleaned_data["motivo"], confirmado=form.cleaned_data["confirmar"])
            messages.success(request, "Obligación revisada y auditada; no se registró efectivo.")
            return redirect("pagos:becas_panel", pk=beca.inscripcion_id)
    except ValidationError as error:
        bloqueo = " ".join(error.messages)
    return render(request, "pagos/becas/form.html", _context(request, inscripcion=beca.inscripcion,
        form=form, titulo="Revisión financiera de mensualidad", bloqueo=bloqueo, cuota=cuota, valores=valores))


@active_login_required
@never_cache
@require_http_methods(("GET", "POST"))
@sensitive_post_parameters()
def editar_externa(request, beca_id):
    from .beca_forms import EditarExternaForm
    from .beca_services import CAMPOS, revision_externa, modificar_externa
    if not puede_solicitar_beca(request.user):
        raise PermissionDenied
    beca = get_object_or_404(BecaEstudiante, pk=beca_id, tipo="EXTERNA")
    initial = {c: getattr(beca, c) for c in CAMPOS}
    initial.update(token_operacion=uuid.uuid4(), revision=revision_externa(beca))
    form = EditarExternaForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            modificar_externa(actor=request.user, beca=beca, datos=form.cleaned_data,
                revision=form.cleaned_data["revision"], confirmado=form.cleaned_data["confirmar"], finalizar=form.cleaned_data["finalizar"])
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Financiamiento externo actualizado con historial; saldos y pagos intactos.")
            return redirect("pagos:becas_panel", pk=beca.inscripcion_id)
    return render(request, "pagos/becas/form.html", _context(request, inscripcion=beca.inscripcion,
        form=form, titulo="Modificar financiamiento externo"))
