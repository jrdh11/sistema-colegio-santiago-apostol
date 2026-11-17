"""Seis verificaciones administrativas; todos los datos pertenecen a SQLite aislada."""

from io import BytesIO
from html.parser import HTMLParser
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.db import connection, models
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.academico.models import CicloEscolar, OfertaAcademica, TarifaAcademica
from apps.core.identidad_services import actualizar_identidad
from apps.core.models import ConfiguracionInstitucional
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.documentacion import tests as doc_utilidades
from apps.documentacion.models import DocumentoInscripcion, ListaDocumental
from apps.documentacion.services import resumen_documentacion
from apps.estudiantes.models import Estudiante
from apps.pagos.testing_historico import inscripcion_historica_de_modelo, pago_inscripcion_historico as confirmar_pago
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .models import Inscripcion
from .reportes import FiltrosReporteForm, consulta_reporte, exigir_reportes
from .test_http import RegistroHTTPBase, imagen_ficticia


class ReportesInscripcionesTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION), ("secretaria", SECRETARIAT), ("docente", TEACHER)):
            usuario = get_user_model().objects.create_user(username="reportes_ficticio_" + atributo)
            usuario.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, usuario)
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.secretaria.pk, habilitada=True)

    def cobrar(self, registro, monto="20.00"):
        asegurar_jornada_pruebas(actor=self.direccion)
        return confirmar_pago(actor=self.secretaria, inscripcion=registro, monto=monto, token_operacion=uuid.uuid4(), confirmado=True)[0]

    def regla(self, **cambios):
        tipo = doc_utilidades.DocumentacionTests.tipo(self)
        return doc_utilidades.DocumentacionTests.regla(self, tipo, **cambios)

    def recibir(self, registro):
        for documento in DocumentoInscripcion.objects.filter(lista__inscripcion=registro):
            doc_utilidades.DocumentacionTests.cambiar(self, documento)

    def reporte(self, **parametros):
        self.client.force_login(self.direccion)
        return self.client.get(reverse("inscripciones:reportes"), parametros)

    def test_totales_filtrados_y_matricula_exige_respaldo_sin_modificar_estados(self):
        a = self.registrar(nombres="Alumno uno ficticio")
        self.registrar(nombres="Alumno dos ficticio")
        self.registrar(self.primaria, nombres="Alumno tres ficticio")
        inconsistente = self.registrar(nombres="Revisión ficticia")
        self.cobrar(a)
        # Corrupción hipotética solo de fixture: el reporte debe advertir, jamás reparar.
        models.QuerySet(model=Inscripcion).filter(pk=inconsistente.pk).update(estado="INSCRITO", fecha_formalizacion=timezone.now(), formalizado_por=self.direccion)
        respuesta = self.reporte()
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["vista"], "resumen")
        self.assertEqual(respuesta.context["graficos"]["total"], 1)
        self.assertEqual(len(respuesta.context["graficos"]["graficos"]), 4)
        self.assertEqual(respuesta.context["graficos"]["graficos"][3]["filas"], [])
        self.assertFalse(any(fila["nombre"] == "Sin carrera" for grafico in respuesta.context["graficos"]["graficos"]
                             if grafico["titulo"] == "Carrera" for fila in grafico["filas"]))
        self.assertNotContains(respuesta, "Listado filtrado")
        self.assertNotContains(respuesta, '<option value="PREINSCRITO"')
        self.assertContains(self.reporte(vista="listado"), "Listado filtrado")
        resumen = respuesta.context["resumen"]
        self.assertEqual((resumen["estudiantes"], resumen["registros"], resumen["preinscritos"], resumen["inscritos"], resumen["revision"]), (4, 4, 2, 1, 1))
        for distribucion in resumen["distribuciones"]:
            self.assertEqual(sum(fila["total"] for fila in distribucion["filas"]), 4)
        self.assertContains(respuesta, "Revisar matrícula")
        self.assertEqual(self.reporte(estado="INSCRITO").context["resumen"]["registros"], 1)
        historicos = self.reporte(estado="PREINSCRITO")
        self.assertEqual(historicos.context["resumen"]["registros"], 2)
        self.assertContains(historicos, "Histórico sin formalizar")
        self.assertContains(respuesta, "registros históricos sin formalizar")
        self.client.force_login(self.direccion)
        listado = self.client.get(reverse("inscripciones:listado"), {"estado": "PREINSCRITO"})
        self.assertEqual(listado.status_code, 200)
        self.assertContains(listado, "Histórico sin formalizar")
        inconsistente.refresh_from_db()
        self.assertEqual(inconsistente.estado, "INSCRITO")

    def test_filtros_combinados_y_documentacion_conservan_semantica_existente(self):
        self.regla()
        pre = self.registrar(nombres="Preprimaria ficticia")
        primaria = self.registrar(self.primaria, nombres="Primaria ficticia")
        carrera = OfertaAcademica.objects.filter(carrera__isnull=False).first()
        diverso = self.registrar(carrera, nombres="Diversificado ficticio")
        self.recibir(primaria)
        self.recibir(diverso)
        filtros = dict(ciclo_escolar=primaria.ciclo_escolar_id, jornada=primaria.oferta.jornada_id, nivel=primaria.oferta.nivel_id, grado=primaria.oferta.grado_id, estado="PREINSCRITO", documentacion="COMPLETA", q="Primaria")
        respuesta = self.reporte(**filtros)
        self.assertEqual(respuesta.context["resumen"]["registros"], 1)
        self.assertEqual(respuesta.context["page_obj"].object_list[0].pk, primaria.pk)
        self.assertIn("documentacion=COMPLETA", respuesta.context["pagination_query"])
        self.assertEqual(self.reporte(carrera=carrera.carrera_id, documentacion="COMPLETA").context["resumen"]["registros"], 1)
        for registro in (pre, primaria, diverso):
            consulta = consulta_reporte(actor=self.direccion, filtros=FiltrosReporteForm({})).get(pk=registro.pk)
            self.assertEqual(consulta.estado_documental, resumen_documentacion(actor=self.direccion, inscripcion=registro)["estado"])
        models.QuerySet(model=ListaDocumental).filter(inscripcion=diverso).update(snapshot_configuracion={"oferta_id": 0})
        self.assertEqual(self.reporte(carrera=carrera.carrera_id, documentacion="PENDIENTE").context["resumen"]["registros"], 1)
        self.assertEqual(self.reporte(nivel="999999").context["resumen"]["registros"], 0)
        self.assertEqual(self.client.get(reverse("inscripciones:reportes_excel"), {"nivel": "999999"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("inscripciones:reportes_imprimir") + "?estado=INSCRITO&estado=PREINSCRITO").status_code, 400)

    def test_relaciones_no_multiplican_filas_y_ciclos_cuentan_estudiantes_unicos(self):
        for _ in range(3):
            self.regla()
        registro = self.registrar()
        self.cobrar(registro)
        self.cobrar(registro)
        respuesta = self.reporte()
        self.assertEqual((respuesta.context["resumen"]["registros"], respuesta.context["resumen"]["estudiantes"]), (1, 1))
        ciclo = CicloEscolar.objects.create(anio=2028)
        datos_oferta = {campo.attname: getattr(self.oferta, campo.attname) for campo in self.oferta._meta.fields if not campo.primary_key}
        datos_oferta["ciclo_escolar_id"] = ciclo.pk
        oferta = OfertaAcademica.objects.create(**datos_oferta)
        tarifa = TarifaAcademica.objects.create(oferta=oferta, revision=1, inscripcion="250.00", mensualidad="140.00")
        # Fixture histórico de otro ciclo: el registro público sigue limitado a 2027.
        inscripcion_historica_de_modelo(
            estudiante=registro.estudiante, ciclo_escolar=ciclo, oferta=oferta,
            registrado_por=self.registrador, estudia_en_colegio=True, tarifa=tarifa,
            costo_inscripcion=tarifa.inscripcion, costo_mensualidad=tarifa.mensualidad,
        )
        respuesta = self.reporte(ciclo_escolar="")
        self.assertEqual((respuesta.context["resumen"]["registros"], respuesta.context["resumen"]["estudiantes"]), (2, 1))
        self.assertEqual(len(respuesta.context["filas"]), 2)

    def test_excel_filtrado_acento_texto_literal_y_no_campos_privados(self):
        registro = self.registrar(nombres="Texto ficticio exportable")
        self.registrar(nombres="Excluido ficticio")
        models.QuerySet(model=Estudiante).filter(pk=registro.estudiante_id).update(nombres='=HYPERLINK("https://invalid.example","Ángela")')
        self.client.force_login(self.coordinacion)
        with CaptureQueriesContext(connection) as consultas:
            respuesta = self.client.get(reverse("inscripciones:reportes_excel"), {"q": "HYPERLINK"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("no-store", respuesta["Cache-Control"])
        hoja = load_workbook(BytesIO(respuesta.content)).active
        self.assertEqual(hoja.max_row, 8)
        self.assertEqual(hoja["B8"].data_type, "s")
        self.assertIn("Ángela", hoja["B8"].value)
        self.assertTrue(hoja["B8"].value.startswith("=HYPERLINK"))
        self.assertFalse(any(celda.data_type == "f" or celda.hyperlink for fila in hoja for celda in fila))
        self.assertEqual(hoja.freeze_panes, "C8")
        self.assertEqual(hoja["D3"].value, 1)
        self.assertEqual(hoja["C8"].data_type, "n")
        self.assertNotIn("Dirección ficticia exclusiva de pruebas", str(list(hoja.values)))
        self.assertFalse(any(item["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER")) for item in consultas.captured_queries))
        for texto in ("+SUM(1,2)", "-1+2", "@SUM(1,2)", "\t=1+1", "#DIV/0!"):
            with patch("apps.inscripciones.reportes_excel.fila_reporte", return_value=(texto,) * 9):
                contenido = self.client.get(reverse("inscripciones:reportes_excel"), {"q": "HYPERLINK"}).content
                self.assertTrue(all(celda.data_type == "s" for celda in load_workbook(BytesIO(contenido)).active[8]))

    def test_roles_consulta_exportacion_impresion_y_acceso_sin_sesion(self):
        rutas = ("reportes", "reportes_excel", "reportes_imprimir")
        for usuario in (self.direccion, self.coordinacion, self.secretaria):
            self.client.force_login(usuario)
            for ruta in rutas:
                self.assertEqual(self.client.get(reverse("inscripciones:" + ruta)).status_code, 200)
        permiso = Permission.objects.get(content_type__app_label="usuarios", codename="consultar_inscripciones")
        self.docente.user_permissions.add(permiso)
        for usuario in (self.docente, self.tecnico, self.lector, self.ordinario):
            self.client.force_login(usuario)
            for ruta in rutas:
                self.assertEqual(self.client.get(reverse("inscripciones:" + ruta)).status_code, 403)
        for ruta in rutas:
            self.assertEqual(Client().get(reverse("inscripciones:" + ruta)).status_code, 302)
        self.direccion.is_active = False
        self.direccion.save(update_fields=["is_active"])
        with self.assertRaises(PermissionDenied):
            exigir_reportes(self.direccion)
        self.client.force_login(self.secretaria)
        self.assertEqual(self.client.post(reverse("inscripciones:reportes_excel")).status_code, 405)

    def test_impresion_institucional_paginacion_y_busqueda_con_parametros(self):
        for indice in range(26):
            self.registrar(nombres=f"Impresa ficticia {indice}")
        actual = ConfiguracionInstitucional.objects.get(pk=1)
        actualizar_identidad(actor=self.direccion, logotipo=imagen_ficticia("logo-qa.png", "PNG"), revision_revisada=actual.revision, confirmar=True)
        self.client.force_login(self.direccion)
        respuesta = self.client.get(reverse("inscripciones:reportes"), {"q": "Impresa", "page": 2, "estado": "PREINSCRITO"})
        self.assertEqual(len(respuesta.context["filas"]), 1)
        self.assertEqual(respuesta.context["resumen"]["registros"], 26)
        self.assertIn("estado=PREINSCRITO", respuesta.context["pagination_query"])
        self.assertNotIn("page=", respuesta.context["pagination_query"])
        documento = self.client.get(reverse("inscripciones:reportes_imprimir"), {"q": "Impresa"})
        self.assertContains(documento, "Colegio Santiago Apóstol")
        self.assertContains(documento, "institution-document-logo", count=4)
        self.assertContains(documento, "Página 4 de 4")
        self.assertContains(documento, "2027")
        self.assertContains(documento, "26 registros")
        self.assertNotContains(documento, "Dirección ficticia exclusiva de pruebas")
        class IDs(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = []
            def handle_starttag(self, tag, attrs):
                self.ids.extend(valor for clave, valor in attrs if clave == "id")
        parser = IDs()
        parser.feed(documento.content.decode())
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        empty = self.client.get(reverse("inscripciones:reportes_excel"), {"q": "Sin coincidencias ficticias"})
        self.assertEqual(load_workbook(BytesIO(empty.content)).active["D3"].value, 0)
