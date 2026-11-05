"""Seis escenarios de matriz, archivo e historial con datos temporales."""
from io import StringIO
from unittest.mock import patch
import uuid
from datetime import date
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.exceptions import ValidationError, PermissionDenied
from django.test import Client
from django.urls import reverse
from django.db import connection
from django.test.utils import CaptureQueriesContext
from apps.core.role_catalog import DIRECTION, SECRETARIAT, ACADEMIC_COORDINATION
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.inscripciones.models import Inscripcion
from apps.academico.models import OfertaAcademica
from apps.pagos.models import PagoInscripcion
from apps.pagos.caja_models import MovimientoCaja
from .models import TipoDocumento, RequisitoDocumental, ListaDocumental, DocumentoInscripcion, HistorialDocumento
from .services import _requisitos_aplicables, registrar_estado_documento, resumen_documentacion, configurar_requisito
from .matriz_2027 import resolver_aplicabilidad
from .revision import previsualizar_revision, actualizar_lista
from .testing import sembrar_matriz_inicial

NAC = "certificado-nacimiento-estudiante"
CERT = "certificacion-estudios-anteriores"
COD = "codigo-personal"
SEXTO = "diploma-sexto-primaria"
BASICO = "diploma-tercero-basico"


class MatrizDoc02Tests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for nombre,rol in (("direccion",DIRECTION),("secretaria",SECRETARIAT),("coordinacion",ACADEMIC_COORDINATION)):
            u=get_user_model().objects.create_user(username="doc02_ficticio_"+nombre)
            u.groups.add(Group.objects.get(name=rol));setattr(cls,nombre,u)

    def instalar(self,**kwargs):
        call_command("configurar_documentos_2027",actor_id=self.direccion.pk,stdout=StringIO(),**kwargs)

    def escenario(self,oferta,tipo="NUEVO_ESTUDIOS",**extra):
        datos=dict(oferta=oferta,ciclo_escolar=oferta.ciclo_escolar,tipo_ingreso=tipo,
            estudia_en_colegio=tipo=="REINGRESO",curso_grado_anterior=None,curso_preparatoria=None,dispone_codigo_personal=None)
        datos.update(extra);i=Inscripcion(**datos)
        return {r.tipo_documento.codigo:resolver_aplicabilidad(i,r)[0] for r in _requisitos_aplicables(i)}

    def test_preprimaria_modalidades_y_condiciones_desconocidas(self):
        self.instalar()
        ofertas=OfertaAcademica.objects.filter(nivel__codigo="preprimaria")
        for oferta in ofertas:
            for tipo in ("PRIMER_INGRESO","NUEVO_ESTUDIOS","TRASLADO","REINGRESO","PENDIENTE"):
                with self.subTest(grado=oferta.grado.codigo,tipo=tipo):
                    estados=self.escenario(oferta,tipo)
                    self.assertEqual(estados[NAC],"POR_DEFINIR" if tipo=="PENDIENTE" else "EXIGIDO")
                    if oferta.grado.codigo!="prekinder":
                        self.assertEqual(estados[CERT],"POR_DEFINIR")
                        self.assertEqual(estados[COD],"POR_DEFINIR")
                        conocido=self.escenario(oferta,tipo if tipo!="PENDIENTE" else "NUEVO_ESTUDIOS",curso_grado_anterior=True,dispone_codigo_personal=True)
                        if tipo!="PRIMER_INGRESO":
                            self.assertEqual(conocido[CERT],"CONDICIONAL")
                            self.assertEqual(conocido[COD],"CONDICIONAL")
                    else:
                        self.assertEqual(set(estados),{NAC})

    def test_primero_primaria_no_infiere_antecedentes(self):
        self.instalar()
        self.assertEqual(self.escenario(self.primaria,"PRIMER_INGRESO"),{NAC:"EXIGIDO",CERT:"POR_DEFINIR",COD:"POR_DEFINIR"})
        self.assertEqual(self.escenario(self.primaria,"PRIMER_INGRESO",curso_grado_anterior=False,curso_preparatoria=False),{NAC:"EXIGIDO",CERT:"NO_APLICA",COD:"NO_APLICA"})
        for grado in (None,False,True):
            for prepa in (None,False,True):
                for codigo in (None,False,True):
                    estados=self.escenario(self.primaria,curso_grado_anterior=grado,curso_preparatoria=prepa,dispone_codigo_personal=codigo)
                    self.assertEqual(estados[CERT],"POR_DEFINIR" if grado is None else "CONDICIONAL" if grado else "NO_APLICA")
                    esperado="NO_APLICA" if prepa is False or codigo is False else "CONDICIONAL" if prepa is True and codigo is True else "POR_DEFINIR"
                    self.assertEqual(estados[COD],esperado)
        i=self.registrar(self.primaria,estudia_en_colegio="",establecimiento_origen="Centro ficticio",tipo_establecimiento="PRIVADO")
        doc=DocumentoInscripcion.objects.get(lista__inscripcion=i,tipo_documento__codigo=COD)
        with self.assertRaises(ValidationError):
            registrar_estado_documento(actor=self.secretaria,documento=doc,estado="RECIBIDO",token_operacion=uuid.uuid4(),version_revisada=1)
        self.assertFalse(resumen_documentacion(actor=self.secretaria,inscripcion=i)["completa"])

    def test_segundo_a_sexto_primaria_exigidos_sin_duplicacion(self):
        self.instalar()
        ofertas=OfertaAcademica.objects.filter(nivel__codigo="primaria",grado__ordinal__gte=2)
        self.assertEqual(ofertas.count(),5)
        for oferta in ofertas:
            for tipo in ("NUEVO_ESTUDIOS","TRASLADO","REINGRESO"):
                for bandera in (None,True,False):
                    estados=self.escenario(oferta,tipo,curso_grado_anterior=bandera,dispone_codigo_personal=bandera)
                    self.assertEqual(estados,{NAC:"EXIGIDO",CERT:"EXIGIDO",COD:"EXIGIDO"})

    def test_basico_diversificado_diplomas_y_23_ofertas(self):
        self.instalar()
        ofertas=OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027)
        self.assertEqual(ofertas.count(),23)
        carreras=set()
        for oferta in ofertas:
            for tipo in ("PRIMER_INGRESO","NUEVO_ESTUDIOS","REINGRESO","TRASLADO","PENDIENTE"):
                estados=self.escenario(oferta,tipo)
                self.assertNotIn("diploma-nivel-anterior",estados)
                self.assertNotIn("dpi-encargado",estados)
                self.assertNotIn("contrato-firmado",estados)
                if oferta.nivel.codigo in ("basico","diversificado"):
                    esperados={NAC,CERT,COD,SEXTO}
                    if oferta.nivel.codigo=="diversificado":
                        esperados.add(BASICO);carreras.add(oferta.carrera_id)
                    self.assertEqual(set(estados),esperados)
                    if tipo in ("NUEVO_ESTUDIOS","REINGRESO","TRASLADO"):
                        self.assertEqual(set(estados.values()),{"EXIGIDO"})
        self.assertEqual(len(carreras),4)

    def test_reingreso_archivo_responsable_fecha_historial_y_permisos(self):
        self.instalar()
        i=self.registrar()
        lista=ListaDocumental.objects.get(inscripcion=i)
        self.assertEqual(lista.finalidad,"ARCHIVO")
        d=lista.documentos.get()
        self.assertEqual(d.estado,"PENDIENTE")
        with self.assertRaises(ValidationError):
            registrar_estado_documento(actor=self.secretaria,documento=d,estado="RECIBIDO",token_operacion=uuid.uuid4(),version_revisada=1)
        h,_=registrar_estado_documento(actor=self.secretaria,documento=d,estado="NO_LOCALIZADO",observaciones="Revisión física sintética",token_operacion=uuid.uuid4(),version_revisada=1)
        self.assertIsNotNone(h.fecha);self.assertEqual(h.actor,self.secretaria)
        self.assertFalse(resumen_documentacion(actor=self.secretaria,inscripcion=i)["completa"])
        d.refresh_from_db()
        registrar_estado_documento(actor=self.secretaria,documento=d,estado="VERIFICADO",token_operacion=uuid.uuid4(),version_revisada=d.version)
        d.refresh_from_db()
        self.assertEqual(d.verificado_por,self.secretaria);self.assertIsNotNone(d.fecha_recepcion)
        with self.assertRaises(PermissionDenied):
            registrar_estado_documento(actor=self.secretaria,documento=d,estado="NO_LOCALIZADO",observaciones="Revisión",token_operacion=uuid.uuid4(),version_revisada=d.version)
        self.assertTrue(resumen_documentacion(actor=self.secretaria,inscripcion=i)["completa"])
        from apps.inscripciones.reportes import FiltrosReporteForm, consulta_reporte
        reporte=consulta_reporte(actor=self.secretaria,filtros=FiltrosReporteForm({})).get(pk=i.pk)
        self.assertEqual(reporte.estado_documental,"COMPLETA")
        from django.db import models
        models.QuerySet(model=Inscripcion).filter(pk=i.pk).update(curso_preparatoria=True)
        self.assertEqual(consulta_reporte(actor=self.secretaria,filtros=FiltrosReporteForm({})).get(pk=i.pk).estado_documental,"PENDIENTE")
        models.QuerySet(model=Inscripcion).filter(pk=i.pk).update(curso_preparatoria=None)

        self.client.force_login(self.secretaria)
        self.assertContains(self.client.get(reverse("documentacion:panel",args=[i.pk])),"Confirma los documentos que están físicamente en poder del colegio")
        self.assertContains(self.client.get(reverse("inscripciones:ficha",args=[i.pk])),"Verificado en archivo")
        self.assertEqual(self.client.get(reverse("documentacion:revisar_lista",args=[i.pk])).status_code,403)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.direccion)
        self.assertEqual(csrf.post(reverse("documentacion:revisar_lista",args=[i.pk]),{}).status_code,403)

    def test_tenencia_neutral_cumple_reingreso_sin_reescribir_estados_historicos(self):
        self.instalar()
        inscripcion = self.registrar()
        documento = ListaDocumental.objects.get(inscripcion=inscripcion).documentos.get()
        historial, _ = registrar_estado_documento(
            actor=self.secretaria, documento=documento, estado="EN_PODER_COLEGIO",
            token_operacion=uuid.uuid4(), version_revisada=documento.version,
        )
        documento.refresh_from_db()
        self.assertEqual((documento.estado, historial.estado_posterior, historial.actor_id),
            ("EN_PODER_COLEGIO", "EN_PODER_COLEGIO", self.secretaria.pk))
        self.assertIsNotNone(historial.fecha)
        self.assertTrue(resumen_documentacion(actor=self.secretaria, inscripcion=inscripcion)["completa"])
        from apps.inscripciones.reportes import FiltrosReporteForm, consulta_reporte
        reporte = consulta_reporte(actor=self.secretaria, filtros=FiltrosReporteForm({})).get(pk=inscripcion.pk)
        self.assertEqual(reporte.estado_documental, "COMPLETA")
        self.client.force_login(self.secretaria)
        self.assertContains(self.client.get(reverse("inscripciones:ficha", args=[inscripcion.pk])),
            "En poder del colegio")

    def test_versionado_evidencia_no_inferencia_y_cero_efectos_financieros(self):
        sembrar_matriz_inicial(self.direccion)
        i=self.registrar(self.primaria,nombres="Histórico ficticio",estudia_en_colegio="",establecimiento_origen="Centro ficticio",tipo_establecimiento="PRIVADO",curso_grado_anterior="2",curso_preparatoria="2",dispone_codigo_personal="2")
        anterior=ListaDocumental.objects.get(inscripcion=i)
        d=anterior.documentos.get(tipo_documento__codigo=NAC)
        registrar_estado_documento(actor=self.secretaria,documento=d,estado="RECIBIDO",token_operacion=uuid.uuid4(),version_revisada=1)
        evidencia=list(DocumentoInscripcion.objects.filter(lista=anterior).values())
        financiero=(list(PagoInscripcion.objects.values()),list(MovimientoCaja.objects.values()),list(Inscripcion.objects.values()))
        with CaptureQueriesContext(connection) as q:
            self.instalar(actualizar_matriz=True,motivo="Matriz autorizada ficticia",dry_run=True)
        self.assertFalse([x for x in q if x["sql"].lstrip().split()[0].upper() in {"INSERT","UPDATE","DELETE","BEGIN","SAVEPOINT"}])
        self.instalar(actualizar_matriz=True,motivo="Matriz autorizada ficticia")
        self.assertEqual(list(DocumentoInscripcion.objects.filter(lista=anterior).values()),evidencia)
        self.assertEqual(ListaDocumental.objects.count(),1)
        plan=previsualizar_revision(actor=self.coordinacion,inscripcion=i)
        with self.assertRaises(PermissionDenied):
            actualizar_lista(actor=self.secretaria,inscripcion=i,huella=plan["huella"],motivo="No autorizado",confirmado=True,token_operacion=uuid.uuid4())
        token=uuid.uuid4()
        nueva,creada=actualizar_lista(actor=self.direccion,inscripcion=i,huella=plan["huella"],motivo="Revisión individual sintética",confirmado=True,token_operacion=token)
        self.assertTrue(creada)
        self.assertEqual(actualizar_lista(actor=self.direccion,inscripcion=i,huella=plan["huella"],motivo="Revisión individual sintética",confirmado=True,token_operacion=token),(nueva,False))
        self.assertEqual(nueva.version,2)
        self.assertEqual(list(DocumentoInscripcion.objects.filter(lista=anterior).values()),evidencia)
        copiado=nueva.documentos.get(tipo_documento__codigo=NAC);d.refresh_from_db()
        self.assertEqual((copiado.estado,copiado.fecha_recepcion,copiado.verificado_por_id),("RECIBIDO",d.fecha_recepcion,d.verificado_por_id))
        self.assertEqual(copiado.evidencia_anterior,d)
        with self.assertRaises(ValidationError):
            registrar_estado_documento(actor=self.direccion,documento=d,estado="OBSERVADO",observaciones="No editar histórico",token_operacion=uuid.uuid4(),version_revisada=d.version)
        self.assertEqual((list(PagoInscripcion.objects.values()),list(MovimientoCaja.objects.values()),list(Inscripcion.objects.values())),financiero)
        self.client.force_login(self.direccion)
        self.assertContains(self.client.get(reverse("documentacion:panel",args=[i.pk])+"?version=1"),"Histórica")
        self.assertEqual(self.client.get(reverse("documentacion:revisar_lista",args=[i.pk])).status_code,200)
        with self.assertRaises(ValidationError):
            actualizar_lista(actor=self.direccion,inscripcion=i,huella=plan["huella"],motivo="Intención diferente",confirmado=True,token_operacion=token)
        # Recepción anterior de un reingreso no se transforma en verificación nueva.
        from django.db import models
        models.QuerySet(model=Inscripcion).filter(pk=i.pk).update(tipo_ingreso="REINGRESO",estudia_en_colegio=True,establecimiento_origen="Colegio Santiago Apóstol")
        i.refresh_from_db()
        plan=previsualizar_revision(actor=self.direccion,inscripcion=i)
        archivo,_=actualizar_lista(actor=self.direccion,inscripcion=i,huella=plan["huella"],motivo="Procedencia ya corregida en fixture",confirmado=True,token_operacion=uuid.uuid4())
        self.assertFalse(archivo.documentos.exclude(estado="PENDIENTE").exists())
        self.assertFalse(resumen_documentacion(actor=self.direccion,inscripcion=i)["completa"])
        models.QuerySet(model=Inscripcion).filter(pk=i.pk).update(tipo_ingreso="PENDIENTE")
        with self.assertRaises(ValidationError):
            previsualizar_revision(actor=self.direccion,inscripcion=i)
