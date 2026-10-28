import uuid
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.decorators.debug import sensitive_post_parameters
from apps.academico.models import CicloEscolar
from apps.core.permissions import active_login_required
from .mensual_models import Mensualidad
from .mensual_views import _context
from .mensual_services import confirmar_pago_mensualidad, resumen_mensualidad
from .mensual_policy import puede_consultar_mensualidades
from .policy import puede_registrar_mensualidad
from .mora_forms import ConfiguracionMoraForm, LiquidacionMoraForm
from .mora_services import (direccion_mora,configuracion_actual,configurar_mora,estimar_mora,materializar_mora,excepcionar)

@active_login_required
@never_cache
@require_http_methods(("GET","POST"))
@sensitive_post_parameters()
def configuracion(request, ciclo_id=None):
    if not direccion_mora(request.user):
        raise PermissionDenied
    ciclos=CicloEscolar.objects.order_by("-anio")
    ciclo=get_object_or_404(CicloEscolar,pk=ciclo_id) if ciclo_id else ciclos.first()
    actual=configuracion_actual(ciclo) if ciclo else None
    form=ConfiguracionMoraForm(request.POST if request.method=="POST" else None,
        initial={"version":actual.version if actual else 0,"habilitada":actual.habilitada if actual else False})
    if request.method=="POST" and ciclo and form.is_valid():
        try:
            dias=list(actual.inhabiles) if actual else []
            accion=form.cleaned_data["accion_calendario"]
            fecha=form.cleaned_data["fecha"]
            if accion and not fecha:
                raise ValidationError("Indica la fecha del calendario.")
            if accion=="AGREGAR":
                dias.append({"fecha":fecha.isoformat(),"motivo":form.cleaned_data["motivo_fecha"]})
            elif accion=="RETIRAR":
                if fecha.isoformat() not in {d["fecha"] for d in dias}:
                    raise ValidationError("La fecha no está registrada.")
                dias=[d for d in dias if d["fecha"]!=fecha.isoformat()]
            configurar_mora(actor=request.user,ciclo=ciclo,version=form.cleaned_data["version"],
                habilitada=form.cleaned_data["habilitada"],inhabiles=dias,motivo=form.cleaned_data["motivo"],confirmado=form.cleaned_data["confirmar"])
        except ValidationError as error:
            form.add_error(None,error)
        else:
            messages.success(request,"Configuración versionada; no se generaron cargos ni pagos.")
            return redirect("pagos:mora_configuracion_ciclo",ciclo_id=ciclo.pk)
    incidencias=[]
    if ciclo:
        for cuota in Mensualidad.objects.filter(ciclo_escolar=ciclo,habilitada=True).select_related("ciclo_escolar","inscripcion__estudiante"):
            detalle=estimar_mora(cuota)
            if detalle["incidencia"]:
                incidencias.append((cuota,detalle["incidencia"]))
    return render(request,"pagos/mora/configuracion.html",_context(request,form=form,ciclo=ciclo,ciclos=ciclos,
        actual=actual,historial=ciclo.configuraciones_mora.select_related("actor") if ciclo else [],incidencias=incidencias))

@active_login_required
@never_cache
@require_http_methods(("GET","POST"))
@sensitive_post_parameters()
def liquidacion(request,pk):
    if not puede_consultar_mensualidades(request.user):
        raise PermissionDenied
    cuenta=get_object_or_404(Mensualidad.objects.select_related("inscripcion","ciclo_escolar"),pk=pk)
    autoridad=direccion_mora(request.user)
    cajero=puede_registrar_mensualidad(request.user)
    puede_operar=autoridad or cajero
    form=LiquidacionMoraForm(request.POST if request.method=="POST" else None,initial={"token_operacion":uuid.uuid4()})
    form.fields["accion"].choices=[(c,t) for c,t in form.fields["accion"].choices if (c!="EXCEPTUAR" or autoridad) and (c!="COBRAR" or cajero)]
    if request.method=="POST":
        if not puede_operar:
            raise PermissionDenied
        if form.is_valid():
            try:
                datos=form.cleaned_data
                if datos["accion"]=="REGISTRAR":
                    materializar_mora(actor=request.user,cuenta=cuenta,confirmado=datos["confirmar"])
                elif datos["accion"]=="EXCEPTUAR":
                    excepcionar(actor=request.user,cuenta=cuenta,motivo=datos["motivo"],confirmado=datos["confirmar"])
                else:
                    if not datos["monto_mora"]:
                        raise ValidationError("Indica el efectivo recibido para el cargo.")
                    pago,_=confirmar_pago_mensualidad(actor=request.user,mensualidad=cuenta,monto="0.00",
                        monto_mora=datos["monto_mora"],confirmar_mora=datos["confirmar"],confirmado=datos["confirmar"],token_operacion=datos["token_operacion"])
                    return redirect("pagos:mensualidad_comprobante",identificador=pago.identificador)
            except ValidationError as error:
                form.add_error(None,error)
            else:
                messages.success(request,"Acción registrada con historial; no se recibió efectivo.")
                return redirect("pagos:mora_liquidacion",pk=pk)
    return render(request,"pagos/mora/liquidacion.html",_context(request,inscripcion=cuenta.inscripcion,
        mensualidad=cuenta,resumen=resumen_mensualidad(cuenta),form=form if puede_operar else None))
