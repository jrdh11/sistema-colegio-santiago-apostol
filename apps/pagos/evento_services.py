"""Publicación y cobro explícitos; las consultas nunca crean invitaciones."""
from decimal import Decimal
from django.core import signing
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import models
from django.utils import timezone
from apps.inscripciones.models import Inscripcion
from apps.academico.models import OfertaAcademica
from apps.estudiantes.models import FamiliaEstudiante
from apps.usuarios.caja import tiene_habilitacion_anulacion
from .evento_models import Evento,SolicitudEvento,ParticipanteEvento,HistorialEvento,PagoEvento,AnulacionEvento,ReversionEvento
from . import evento_policy as policy
from .caja_services import _transaccion_caja, _actor_actual, jornada_para_cobro, registrar_movimiento_cobro
from .services import importe_validado, _token_validado
from .mensual_services import _texto

CAMPOS=("nombre","descripcion","ciclo","fecha_evento","fecha_limite","monto","modalidad","alcance","voluntaria","fundamento","observaciones")

def actualizar(obj,**campos):
    models.QuerySet(model=type(obj)).filter(pk=obj.pk).update(**campos);obj.refresh_from_db()

def auditar(e,actor,accion,motivo,datos=None):
    return HistorialEvento.objects.create(evento=e,actor=actor,accion=accion,motivo=motivo,datos=datos or {"evento":e.pk})

def motivo_valido(motivo): return _texto(motivo,2000,"Indica un motivo.",obligatorio=True)

def guardar(*,actor,datos,ofertas=(),evento=None,version=None):
    with _transaccion_caja():
        actor=_actor_actual(actor,policy.administrar)
        actual=Evento.objects.select_for_update().get(pk=evento.pk) if evento else None
        if actual and (actual.estado!="BORRADOR" or actual.version!=version): raise ValidationError("El borrador cambió o ya fue publicado.")
        valores={k:datos.get(k) for k in CAMPOS}
        valores["monto"]=importe_validado(valores["monto"])
        propuesta=Evento(**valores,creado_por=actor);propuesta.full_clean()
        ids=sorted({getattr(o,"pk",o) for o in ofertas})
        if valores["alcance"]=="GENERAL" and ids: raise ValidationError("El alcance general no lleva grados seleccionados.")
        if valores["alcance"]=="OFERTAS" and not ids: raise ValidationError("Selecciona ofertas académicas.")
        if OfertaAcademica.objects.filter(pk__in=ids,ciclo_escolar=propuesta.ciclo,disponible=True).count()!=len(ids): raise ValidationError("Selecciona ofertas vigentes del mismo ciclo.")
        if actual:
            actualizar(actual,**valores,version=actual.version+1)
        else:
            propuesta.save();actual=propuesta
        actual.ofertas.set(ids)
        auditar(actual,actor,"BORRADOR","Configuración del evento",{k:str(getattr(actual,k)) for k in CAMPOS}|{"ofertas":ids})
        return actual

def destinatarios(evento):
    filas=Inscripcion.objects.filter(ciclo_escolar=evento.ciclo,estado="INSCRITO",fecha_formalizacion__isnull=False,formalizado_por__isnull=False).select_related("estudiante","oferta").order_by("estudiante_id")
    if evento.alcance=="OFERTAS": filas=filas.filter(oferta__in=evento.ofertas.all())
    grupos={};conflictos=[];vistos=set()
    familias = {v.estudiante_id: v.familia for v in FamiliaEstudiante.objects.filter(ciclo=evento.ciclo).select_related("familia")} if evento.modalidad == "FAMILIA" else {}
    for ins in filas:
        # Formalización real vigente, sin inferirla de una etiqueta.
        from .models import PagoInscripcion
        if not PagoInscripcion.objects.filter(inscripcion=ins,estado="CONFIRMADO",reversion__isnull=True).exists(): continue
        if ins.estudiante_id in vistos:
            conflictos.append("Estudiante con más de una inscripción vigente: "+ins.estudiante.codigo_expediente);continue
        vistos.add(ins.estudiante_id)
        relacion=ins.estudiante.encargado_principal
        encargado=relacion.encargado if relacion else None
        if evento.modalidad=="ENCARGADO" and not encargado:
            conflictos.append("Falta encargado principal: "+ins.estudiante.codigo_expediente);continue
        if evento.modalidad == "FAMILIA" and ins.estudiante_id not in familias:
            conflictos.append("Falta familia explícita del ciclo: " + ins.estudiante.codigo_expediente);continue
        clave = familias[ins.estudiante_id].pk if evento.modalidad == "FAMILIA" else encargado.pk if evento.modalidad == "ENCARGADO" else ins.estudiante_id
        responsable = str(familias[ins.estudiante_id]) if evento.modalidad == "FAMILIA" else encargado.nombre_completo if evento.modalidad == "ENCARGADO" else ins.estudiante.nombre_completo
        grupo=grupos.setdefault(clave,{"clave":clave,"responsable":responsable,"estudiantes":[]})
        grupo["estudiantes"].append({"inscripcion":ins.pk,"estudiante":ins.estudiante_id,"nombre":ins.estudiante.nombre_completo,"oferta":str(ins.oferta),"oferta_id":ins.oferta_id,"encargado":encargado.pk if encargado else None,"familia":familias[ins.estudiante_id].pk if evento.modalidad == "FAMILIA" else None})
    existentes={p.estudiante_id:p for p in ParticipanteEvento.objects.filter(evento=evento).select_related("solicitud")}
    for g in grupos.values():
        for i in g["estudiantes"]:
            previo=existentes.get(i["estudiante"])
            if previo and evento.modalidad=="ENCARGADO" and previo.encargado_original_id!=i["encargado"]:
                conflictos.append("Cambió el encargado de un destinatario publicado; revisión institucional necesaria.")
            if previo and evento.modalidad=="FAMILIA" and previo.familia_original_id!=i["familia"]:
                conflictos.append("Cambió la familia del destinatario publicado; requiere revisión.")
        if evento.modalidad in ("ENCARGADO", "FAMILIA") and any(i["estudiante"] not in existentes for i in g["estudiantes"]):
            campo = "familia_id" if evento.modalidad == "FAMILIA" else "encargado_id"
            if SolicitudEvento.objects.filter(evento=evento,**{campo:g["clave"]},pago__isnull=False).exists():
                conflictos.append("Una solicitud pagada no admite nuevos destinatarios; conservar su evidencia.")
    return list(grupos.values()),conflictos

def preview(*,actor,evento):
    if not policy.administrar(actor): raise PermissionDenied
    grupos,conflictos=destinatarios(evento)
    datos={"evento":evento.pk,"version":evento.version,"grupos":grupos,"conflictos":conflictos}
    return {**datos,"estudiantes":sum(len(g["estudiantes"]) for g in grupos),"cantidad":len(grupos),"referencia":evento.monto*len(grupos),"token":signing.dumps(datos,salt="evento-publicacion")}

def publicar(*,actor,evento,token,confirmado,agregar=False):
    if confirmado is not True: raise ValidationError("Confirma destinatarios y naturaleza voluntaria.")
    try: esperado=signing.loads(token,salt="evento-publicacion",max_age=1800)
    except signing.BadSignature as e: raise ValidationError("La vista previa expiró.") from e
    with _transaccion_caja():
        actor=_actor_actual(actor,policy.administrar)
        e=Evento.objects.select_for_update().get(pk=evento.pk)
        accion="AGREGAR" if agregar else "PUBLICAR"
        if e.historial.filter(accion=accion,datos__token=token).exists(): return e
        if e.estado!=("PUBLICADO" if agregar else "BORRADOR"): raise ValidationError("El estado del evento no permite esta publicación.")
        if e.fecha_limite<timezone.localdate(): raise ValidationError("El plazo de aportación ya venció.")
        actual=preview(actor=actor,evento=e)
        if esperado!={k:actual[k] for k in ("evento","version","grupos","conflictos")}: raise ValidationError("Los destinatarios cambiaron; revisa otra vista previa.")
        if actual["conflictos"] or not actual["cantidad"]: raise ValidationError("Resuelve los conflictos y selecciona destinatarios elegibles.")
        creadas=[]
        for g in actual["grupos"]:
            campo="familia_id" if e.modalidad=="FAMILIA" else "encargado_id" if e.modalidad=="ENCARGADO" else "estudiante_id"
            solicitud=SolicitudEvento.objects.filter(evento=e,**{campo:g["clave"]}).first()
            if solicitud is None:
                solicitud=SolicitudEvento.objects.create(evento=e,**{campo:g["clave"]},responsable=g["responsable"],monto=e.monto)
                creadas.append(solicitud.pk)
            for i in g["estudiantes"]:
                if not ParticipanteEvento.objects.filter(evento=e,estudiante_id=i["estudiante"]).exists():
                    ParticipanteEvento.objects.create(evento=e,solicitud=solicitud,inscripcion_id=i["inscripcion"],estudiante_id=i["estudiante"],nombre=i["nombre"],oferta=i["oferta"],oferta_original_id=i["oferta_id"],encargado_original_id=i["encargado"],familia_original_id=i["familia"])
        actualizar(e,estado="PUBLICADO",version=e.version+1)
        auditar(e,actor,accion,"Confirmación de destinatarios voluntarios",{"token":token,"solicitudes":creadas,"destinatarios":esperado["grupos"]})
        return e

def gestionar(*,actor,evento,accion,motivo,fecha=None,version=None):
    motivo=motivo_valido(motivo)
    with _transaccion_caja():
        actor=_actor_actual(actor,policy.administrar);e=Evento.objects.select_for_update().get(pk=evento.pk)
        if e.version!=version: raise ValidationError("El evento cambió; actualiza la pantalla.")
        if accion=="AMPLIAR":
            if e.estado!="PUBLICADO" or not fecha or fecha<=e.fecha_limite or fecha.year!=e.ciclo.anio: raise ValidationError("Introduce una extensión posterior dentro del ciclo publicado.")
            anterior=str(e.fecha_limite);actualizar(e,fecha_limite=fecha,version=e.version+1)
            auditar(e,actor,accion,motivo,{"anterior":anterior,"nueva":str(fecha)})
        else:
            if accion not in ("CERRADO","CANCELADO") or e.estado not in ("BORRADOR","PUBLICADO"): raise ValidationError("Transición no permitida.")
            actualizar(e,estado=accion,version=e.version+1);auditar(e,actor,accion,motivo)
        return e

def participacion(*,actor,solicitud,estado,motivo):
    motivo=motivo_valido(motivo)
    with _transaccion_caja():
        actor=_actor_actual(actor,lambda u:policy.administrar(u) or policy.rol(u,("Secretaría",)))
        s=SolicitudEvento.objects.select_for_update().select_related("evento").get(pk=solicitud.pk)
        if s.evento.estado!="PUBLICADO" or hasattr(s,"pago") or estado not in ("ACEPTADA","NO_PARTICIPA"): raise ValidationError("No puede cambiarse esta participación.")
        if s.estado==estado:return s
        anterior=s.estado;actualizar(s,estado=estado)
        auditar(s.evento,actor,"PARTICIPACION",motivo,{"solicitud":s.pk,"anterior":anterior,"estado":estado});return s

def cobrar(*,actor,solicitud,monto,token,confirmado):
    if confirmado is not True: raise ValidationError("Confirma el efectivo realmente recibido.")
    importe=importe_validado(monto);token=_token_validado(token)
    with _transaccion_caja():
        actor=_actor_actual(actor,policy.cobrar)
        s=SolicitudEvento.objects.select_for_update().select_related("evento__ciclo").get(pk=solicitud.pk)
        previo=PagoEvento.objects.filter(token_operacion=token).first()
        if previo:
            if (previo.solicitud_id,previo.monto,previo.recibido_por_id)!=(s.pk,importe,actor.pk): raise ValidationError("Token utilizado con otra intención.")
            return previo,False
        if s.estado!="ACEPTADA" or s.evento.estado!="PUBLICADO" or hasattr(s,"pago"): raise ValidationError("Requiere invitación aceptada, publicada y sin pago previo.")
        if timezone.localdate()>s.evento.fecha_limite: raise ValidationError("Plazo vencido; Coordinación debe registrar una extensión explícita.")
        if importe!=s.monto: raise ValidationError("Solo se recibe el importe completo establecido.")
        fecha=timezone.now();jornada=jornada_para_cobro(actor=actor,fecha=fecha)
        snapshot={"evento":s.evento.nombre,"ciclo":s.evento.ciclo.anio,"responsable":s.responsable,"participantes":list(s.participantes.values("nombre","oferta","estudiante_id","encargado_original_id"))}
        p=PagoEvento.objects.create(solicitud=s,monto=importe,recibido_por=actor,fecha_confirmacion=fecha,token_operacion=token,snapshot=snapshot)
        registrar_movimiento_cobro(pago=p,jornada=jornada)
        actualizar(s,estado="PAGADA");auditar(s.evento,actor,"COBRO","Efectivo confirmado",{"pago":p.pk,"monto":str(importe)})
        return p,True

def anular(*,actor,pago,accion,motivo):
    motivo=motivo_valido(motivo)
    with _transaccion_caja():
        actor=_actor_actual(actor,policy.consultar);p=PagoEvento.objects.select_for_update().select_related("solicitud__evento").get(pk=pago.pk)
        a=AnulacionEvento.objects.filter(pago=p).first()
        if accion=="SOLICITAR":
            if not tiene_habilitacion_anulacion(actor,"EVENTO"): raise PermissionDenied
            if a:return a
            a=AnulacionEvento.objects.create(pago=p,solicitante=actor,motivo=motivo)
        elif accion in ("APROBAR","RECHAZAR"):
            from .anulacion_policy import puede_autorizar_anulacion
            if not policy.direccion(actor) or not puede_autorizar_anulacion(actor) or not a or a.solicitante_id==actor.pk: raise PermissionDenied
            if a.estado!="PENDIENTE":raise ValidationError("La anulación ya fue resuelta.")
            actualizar(a,autoridad=actor,estado="APROBADA" if accion=="APROBAR" else "RECHAZADA",fecha_resolucion=timezone.now())
        elif accion=="EJECUTAR":
            if not tiene_habilitacion_anulacion(actor,"EVENTO") or not a or a.solicitante_id!=actor.pk:raise PermissionDenied
            if a.estado=="EJECUTADA":return a
            if a.estado!="APROBADA":raise ValidationError("Requiere aprobación previa de Dirección.")
            ReversionEvento.objects.create(pago=p,solicitud=a,monto=p.monto,ejecutado_por=actor)
            actualizar(a,estado="EJECUTADA");actualizar(p.solicitud,estado="ANULADA")
        else: raise ValidationError("Acción desconocida.")
        auditar(p.solicitud.evento,actor,"ANULACION_"+accion,motivo,{"pago":p.pk,"anulacion":a.pk})
        return a

def reporte(evento):
    solicitudes=list(evento.solicitudes.all());pagos=list(PagoEvento.objects.filter(solicitud__evento=evento).select_related("recibido_por","reversion"))
    return {"solicitudes":len(solicitudes),"referencia":sum((s.monto for s in solicitudes),Decimal(0)),"aceptadas":sum(s.estado in ("ACEPTADA","PAGADA") for s in solicitudes),"no_participa":sum(s.estado=="NO_PARTICIPA" for s in solicitudes),"invitadas":sum(s.estado=="INVITADA" for s in solicitudes),"pagadas":sum(not hasattr(p,"reversion") for p in pagos),"recibido":sum((p.monto for p in pagos),Decimal(0)),"anulado":sum((p.monto for p in pagos if hasattr(p,"reversion")),Decimal(0)),"pagos":pagos}
