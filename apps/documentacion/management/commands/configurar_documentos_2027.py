"""Instala o actualiza explícitamente la matriz sin tocar listas aplicadas."""
import uuid
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import IntegrityError, OperationalError
from apps.documentacion.catalogo_2027 import DOCUMENTOS_2027
from apps.documentacion.inicial_2027 import seleccionar_autoridad
from apps.documentacion.matriz_2027 import construir_plan, RETIRADOS
from apps.documentacion.services import (
    _transaccion, crear_tipo_documento, actualizar_tipo_documento, configurar_requisito,
)
NAMESPACE = uuid.UUID("a50a6e21-207c-4b5f-9535-c50e6d5a1f10")


class Command(BaseCommand):
    help = "Matriz documental CSA-DOC-02: cinco tipos y reglas condicionales 2027; conserva las listas aplicadas."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--actor-id", type=int)
        parser.add_argument("--actualizar-matriz", action="store_true")
        parser.add_argument("--motivo", default="")
        parser.add_argument("--actualizar-diploma", action="store_true", help="Obsoleto: utilice --actualizar-matriz.")

    def handle(self, *args, **options):
        if options["actualizar_diploma"]:
            raise CommandError("La actualización parcial del diploma fue sustituida por --actualizar-matriz --motivo.")
        plan = construir_plan(actualizar=options["actualizar_matriz"])
        motivo = options["motivo"].strip()
        if plan["retirar"] and (not motivo or len(motivo)>2000):
            raise CommandError("La actualización explícita exige un motivo de hasta 2000 caracteres.")
        if plan["cambios"] or options["actor_id"] is not None:
            seleccionar_autoridad(options["actor_id"])
        inicial = plan
        if plan["cambios"] and not options["dry_run"]:
            try:
                with _transaccion():
                    actor = seleccionar_autoridad(options["actor_id"], bloquear=True)
                    plan = construir_plan(actualizar=options["actualizar_matriz"])
                    if plan["cambios"]:
                        motivo = motivo or "Configuración institucional inicial CSA-DOC-02 para 2027."
                        for r in plan["retirar"]:
                            configurar_requisito(actor=actor, requisito=r, datos={"vigente":False}, motivo=motivo,
                                token_operacion=uuid.uuid5(NAMESPACE,"retirar:"+str(r.identificador)))
                        tipos = plan["tipos"]
                        for d in DOCUMENTOS_2027:
                            t=tipos.get(d["codigo"])
                            if t is None:
                                t,_=crear_tipo_documento(actor=actor, datos=d, token_operacion=uuid.uuid5(NAMESPACE,"tipo:"+d["codigo"]))
                            elif t.nombre!=d["nombre"] or t.orden!=d["orden"]:
                                t,_=actualizar_tipo_documento(actor=actor,tipo=t,datos={"nombre":d["nombre"],"orden":d["orden"]},
                                    motivo=motivo,version_revisada=t.version,token_operacion=uuid.uuid5(NAMESPACE,"nombre:"+d["codigo"]))
                            tipos[d["codigo"]]=t
                        for codigo in RETIRADOS:
                            t=tipos.get(codigo)
                            if t and t.activo:
                                actualizar_tipo_documento(actor=actor,tipo=t,datos={"activo":False},motivo=motivo,
                                    version_revisada=t.version,token_operacion=uuid.uuid5(NAMESPACE,"inactivar:"+codigo))
                        for i,r in enumerate(plan["reglas"]):
                            configurar_requisito(actor=actor,datos={**r["datos"],"tipo_documento":tipos[r["codigo"]]},
                                motivo=motivo,token_operacion=uuid.uuid5(NAMESPACE,"regla:"+str(i)))
                        if construir_plan()["cambios"]:
                            raise CommandError("La comprobación final no coincide; se revierte la actualización.")
            except (ValidationError, PermissionDenied, IntegrityError, OperationalError) as error:
                raise CommandError("No se confirmó la matriz; no se conservaron cambios parciales. "+str(error)) from error
        if options["verbosity"]:
            self.stdout.write(("Simulación sin escrituras. " if options["dry_run"] else "Matriz verificada. ")+
                f"23 ofertas; 5 tipos vigentes; {len(inicial['reglas'])} reglas; {len(inicial['retirar'])} reglas anteriores por retirar mediante versión.")
            self.stdout.write("Listas aplicadas, recepciones, matrícula y finanzas sin cambios.")
            if not inicial["cambios"]:
                self.stdout.write("Sin cambios pendientes.")
