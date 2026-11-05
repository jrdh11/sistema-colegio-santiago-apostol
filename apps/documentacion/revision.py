"""Revisión individual confirmada; las listas anteriores permanecen inmutables."""
import hashlib
import json
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import models
from django.utils import timezone
from apps.correcciones.models import SolicitudCorreccion
from apps.inscripciones.ingreso import validar_procedencia
from .models import ListaDocumental, DocumentoInscripcion
from .policy import puede_corregir_documentacion
from .services import _actor, _transaccion, _inscripcion, _contexto, _requisitos_aplicables, _token, _texto
from .matriz_2027 import resolver_aplicabilidad


def _plan(inscripcion):
    if inscripcion.estado == "ANULADO" or inscripcion.tipo_ingreso == "PENDIENTE":
        raise ValidationError("Revisa la procedencia mediante corrección autorizada antes de actualizar esta lista.")
    validar_procedencia(inscripcion)
    if SolicitudCorreccion.objects.filter(inscripcion=inscripcion,estado="PENDIENTE").exists():
        raise ValidationError("Resuelve la corrección pendiente antes de revisar la lista documental.")
    lista=ListaDocumental.objects.filter(inscripcion=inscripcion,vigente=True).first()
    if not lista or not lista.configurada:
        raise ValidationError("Primero prepara la lista documental.")
    requisitos=_requisitos_aplicables(inscripcion)
    if not requisitos or any(r.criterio=="LEGADO" for r in requisitos):
        raise ValidationError("La nueva matriz todavía no está configurada para esta inscripción.")
    if len({r.tipo_documento_id for r in requisitos}) != len(requisitos):
        raise ValidationError("Hay requisitos superpuestos.")
    anteriores={d.tipo_documento_id:d for d in lista.documentos.all()}
    finalidad="ARCHIVO" if inscripcion.tipo_ingreso=="REINGRESO" else "ENTREGA"
    filas=[]
    for r in requisitos:
        aplicabilidad,razon=resolver_aplicabilidad(inscripcion,r)
        if aplicabilidad=="POR_DEFINIR" and "Revisar antecedentes para este grado" in razon:
            raise ValidationError(razon)
        previo=anteriores.get(r.tipo_documento_id)
        if previo is None and finalidad == "ARCHIVO":
            previo=DocumentoInscripcion.objects.filter(lista__inscripcion__estudiante_id=inscripcion.estudiante_id,
                tipo_documento_id=r.tipo_documento_id, estado__in=("RECIBIDO","VERIFICADO","EN_PODER_COLEGIO")).order_by("-fecha_recepcion","-pk").first()
        conserva=bool(previo and previo.lista_id==lista.pk and lista.finalidad==finalidad and aplicabilidad not in ("POR_DEFINIR","NO_APLICA")
                      and previo.aplicabilidad not in ("POR_DEFINIR","NO_APLICA"))
        filas.append({"requisito":r,"aplicabilidad":aplicabilidad,"razon":razon,"anterior":previo,
            "conserva":conserva,"nombre":r.tipo_documento.nombre,
            "antes":previo.get_estado_display() if previo else "No figuraba",
            "despues":previo.get_estado_display() if conserva else "Pendiente de verificar" if finalidad=="ARCHIVO" else "Pendiente",
        })
    retirados=[d for k,d in anteriores.items() if k not in {r.tipo_documento_id for r in requisitos}]
    contexto=_contexto(inscripcion,antecedentes=True)
    evidencia={"lista":lista.pk,"contexto":contexto,"finalidad":finalidad,
        "anteriores":[(d.pk,d.version,d.estado,d.aplicabilidad,d.observaciones) for d in anteriores.values()],
        "nuevos":[(f["requisito"].pk,f["requisito"].version,f["nombre"],f["aplicabilidad"],f["requisito"].tipo_documento.version,
                   (f["anterior"].pk,f["anterior"].version) if f["anterior"] else None) for f in filas]}
    huella=hashlib.sha256(json.dumps(evidencia,sort_keys=True,default=str).encode()).hexdigest()
    return {"lista":lista,"filas":filas,"retirados":retirados,"finalidad":finalidad,"contexto":contexto,"huella":huella}


def previsualizar_revision(*,actor,inscripcion):
    from django.contrib.auth import get_user_model
    actual=get_user_model().objects.get(pk=actor.pk)
    if not puede_corregir_documentacion(actual):
        raise PermissionDenied
    return _plan(_inscripcion(inscripcion,bloquear=False))


def actualizar_lista(*,actor,inscripcion,huella,motivo,confirmado,token_operacion):
    token=_token(token_operacion)
    motivo=_texto(motivo,obligatorio=True)
    if confirmado is not True:
        raise ValidationError("Confirma expresamente la revisión.")
    with _transaccion(getattr(inscripcion,"pk",inscripcion)):
        actor=_actor(actor,puede_corregir_documentacion)
        actual=_inscripcion(inscripcion)
        previa=ListaDocumental.objects.filter(token_preparacion=token).first()
        if previa:
            if previa.preparada_por_id!=actor.pk:
                raise PermissionDenied
            if (previa.inscripcion_id,previa.huella_revision,previa.motivo)!=(actual.pk,huella,motivo):
                raise ValidationError("La operación se utilizó con otra intención.")
            return previa,False
        plan=_plan(actual)
        if huella!=plan["huella"]:
            raise ValidationError("La lista, los antecedentes o la matriz cambiaron. Revisa nuevamente las diferencias.")
        anterior=plan["lista"]
        if not plan["retirados"] and anterior.finalidad==plan["finalidad"] and all(
            f["anterior"] and f["anterior"].requisito_id==f["requisito"].pk
            and f["anterior"].aplicabilidad==f["aplicabilidad"]
            and (f["anterior"].nombre_snapshot,f["anterior"].descripcion_snapshot,f["anterior"].orden_snapshot)==
                (f["requisito"].tipo_documento.nombre,f["requisito"].tipo_documento.descripcion,f["requisito"].tipo_documento.orden)
            for f in plan["filas"]
        ) and all(anterior.snapshot_configuracion.get(k)==v for k,v in plan["contexto"].items()):
            raise ValidationError("No hay diferencias que actualizar.")
        snapshot={**plan["contexto"],"requisitos":[{"id":f["requisito"].pk,"clave":str(f["requisito"].clave),"version":f["requisito"].version} for f in plan["filas"]]}
        models.QuerySet(model=ListaDocumental).filter(pk=anterior.pk,vigente=True).update(vigente=False)
        lista=ListaDocumental.objects.create(inscripcion=actual,version=anterior.version+1,anterior=anterior,
            motivo=motivo,finalidad=plan["finalidad"],huella_revision=huella,creada_por=actor,
            snapshot=snapshot,configurada=True,snapshot_configuracion=snapshot,
            preparada_por=actor,fecha_configuracion=timezone.now(),token_preparacion=token)
        for f in plan["filas"]:
            r=f["requisito"];t=r.tipo_documento;prev=f["anterior"]
            doc=DocumentoInscripcion.objects.create(lista=lista,requisito=r,tipo_documento=t,
                nombre_snapshot=t.nombre,descripcion_snapshot=t.descripcion,ambito_snapshot=t.ambito,
                obligatorio=r.obligatorio,orden_snapshot=t.orden,aplicabilidad=f["aplicabilidad"],
                motivo_aplicabilidad=f["razon"],evidencia_anterior=prev)
            if f["conserva"]:
                # Conserva evidencia existente; nunca inventa una nueva recepción/verificación.
                models.QuerySet(model=DocumentoInscripcion).filter(pk=doc.pk).update(
                    estado=prev.estado,fecha_recepcion=prev.fecha_recepcion,
                    verificado_por_id=prev.verificado_por_id,observaciones=prev.observaciones)
        return lista,True
