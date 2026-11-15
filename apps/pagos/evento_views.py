import uuid
from django.contrib import messages
from django.core.exceptions import PermissionDenied,ValidationError
from django.db.models import Q
from django.shortcuts import render,redirect,get_object_or_404
from django.views.decorators.http import require_http_methods,require_POST
from django.views.decorators.cache import never_cache
from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required
from .evento_models import Evento,SolicitudEvento,PagoEvento
from .evento_forms import EventoForm,ConfirmacionForm,AccionForm,CobroEventoForm
from . import evento_services as svc,evento_policy as policy

def contexto(request,**kw):
    if not policy.consultar(request.user): raise PermissionDenied
    return {**dashboard_context(request),"modulo_actual":"estado-cuenta", "crear_eventos":policy.crear(request.user),"editar_eventos":policy.editar(request.user),"publicar_eventos":policy.publicar(request.user),"participar_eventos":policy.registrar_participacion(request.user),"cobrar_eventos":policy.cobrar(request.user),"direccion_eventos":policy.direccion(request.user),**kw}

@active_login_required
@never_cache
@require_http_methods(("GET",))
def listado(request):
    return render(request,"pagos/eventos/lista.html",contexto(request,eventos=Evento.objects.select_related("ciclo").order_by("-pk")))

@active_login_required
@never_cache
@require_http_methods(("GET","POST"))
def editar(request,pk=None):
    if not (policy.editar(request.user) if pk else policy.crear(request.user)):raise PermissionDenied
    e=get_object_or_404(Evento,pk=pk,estado="BORRADOR") if pk else None
    initial={k:getattr(e,k) for k in svc.CAMPOS} if e else {"voluntaria":True}
    if e:initial.update(version=e.version,ofertas=list(e.ofertas.all()))
    form=EventoForm(request.POST if request.method=="POST" else None,initial=initial)
    if request.method=="POST" and form.is_valid():
        try:e=svc.guardar(actor=request.user,datos=form.cleaned_data,ofertas=form.cleaned_data["ofertas"],evento=e,version=form.cleaned_data["version"])
        except ValidationError as error:form.add_error(None,error)
        else:return redirect("pagos:evento_detalle",pk=e.pk)
    return render(request,"pagos/eventos/form.html",contexto(request,form=form,titulo="Borrador de evento voluntario"))

@active_login_required
@never_cache
@require_http_methods(("GET",))
def detalle(request,pk):
    e=get_object_or_404(Evento,pk=pk)
    ctx=contexto(request)
    solicitudes=e.solicitudes.prefetch_related("participantes","pago").order_by("responsable")
    q=request.GET.get("q","").strip()[:150]
    if q:solicitudes=solicitudes.filter(Q(responsable__icontains=q)|Q(participantes__nombre__icontains=q)).distinct()
    return render(request,"pagos/eventos/detalle.html",{**ctx,"evento":e,"solicitudes":solicitudes,"reporte":svc.reporte(e),"q":q,"historial":e.historial.select_related("actor").order_by("-pk")})

@active_login_required
@never_cache
@require_http_methods(("GET","POST"))
def publicar(request,pk):
    if not policy.publicar(request.user):raise PermissionDenied
    e=get_object_or_404(Evento,pk=pk)
    vista=svc.preview(actor=request.user,evento=e)
    form=ConfirmacionForm(request.POST if request.method=="POST" else None,initial={"token":vista["token"]})
    if request.method=="POST" and form.is_valid():
        try:svc.publicar(actor=request.user,evento=e,token=form.cleaned_data["token"],confirmado=form.cleaned_data["confirmar"],agregar=e.estado=="PUBLICADO")
        except ValidationError as error:form.add_error(None,error)
        else:return redirect("pagos:evento_detalle",pk=e.pk)
    return render(request,"pagos/eventos/preview.html",contexto(request,evento=e,vista=vista,form=form))

@active_login_required
@never_cache
@require_POST
def accion(request,pk):
    if not policy.editar(request.user):raise PermissionDenied
    e=get_object_or_404(Evento,pk=pk);contexto(request)
    form=AccionForm(request.POST)
    if form.is_valid():
        try:svc.gestionar(actor=request.user,evento=e,accion=form.cleaned_data["accion"],motivo=form.cleaned_data["motivo"],fecha=form.cleaned_data["fecha"],version=form.cleaned_data["version"])
        except ValidationError as error:form.add_error(None,error)
        else:return redirect("pagos:evento_detalle",pk=pk)
    return render(request,"pagos/eventos/form.html",contexto(request,form=form,titulo="Revisar operación"),status=400)

@active_login_required
@never_cache
@require_POST
def participar(request,pk):
    if not policy.registrar_participacion(request.user):raise PermissionDenied
    s=get_object_or_404(SolicitudEvento,pk=pk);contexto(request)
    form=AccionForm(request.POST)
    if form.is_valid():
        try:svc.participacion(actor=request.user,solicitud=s,estado=form.cleaned_data["accion"],motivo=form.cleaned_data["motivo"])
        except ValidationError as error:form.add_error(None,error)
        else:return redirect("pagos:evento_detalle",pk=s.evento_id)
    return render(request,"pagos/eventos/form.html",contexto(request,form=form,titulo="Revisar participación"),status=400)

@active_login_required
@never_cache
@require_http_methods(("GET","POST"))
def cobrar(request,pk):
    if not policy.cobrar(request.user):raise PermissionDenied
    s=get_object_or_404(SolicitudEvento.objects.select_related("evento"),pk=pk)
    form=CobroEventoForm(request.POST if request.method=="POST" else None,initial={"token":uuid.uuid4()})
    if request.method=="POST" and form.is_valid():
        try:p,_=svc.cobrar(actor=request.user,solicitud=s,monto=s.monto,token=form.cleaned_data["token"],confirmado=form.cleaned_data["confirmar"])
        except ValidationError as error:form.add_error(None,error)
        else:return redirect("pagos:evento_comprobante",identificador=p.identificador)
    return render(request,"pagos/eventos/form.html",contexto(request,form=form,solicitud=s,titulo="Cobro completo de aporte voluntario"))

@active_login_required
@never_cache
@require_http_methods(("GET","POST"))
def comprobante(request,identificador):
    p=get_object_or_404(PagoEvento.objects.select_related("solicitud__evento","recibido_por","reversion","anulacion"),identificador=identificador)
    ctx=contexto(request)
    if request.method=="POST":
        form=AccionForm(request.POST)
        if form.is_valid():
            try:svc.anular(actor=request.user,pago=p,accion=form.cleaned_data["accion"],motivo=form.cleaned_data["motivo"])
            except ValidationError as error:form.add_error(None,error)
            else:return redirect("pagos:evento_comprobante",identificador=identificador)
        return render(request,"pagos/eventos/form.html",{**ctx,"form":form,"titulo":"Revisar anulación"},status=400)
    from apps.usuarios.caja import tiene_habilitacion_anulacion
    return render(request,"pagos/eventos/comprobante.html",{**ctx,"pago":p,"puede_anular_evento":tiene_habilitacion_anulacion(request.user,"EVENTO")})
