"""Reporte de encargados con expedientes ficticios y base de pruebas aislada."""

from io import BytesIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import models
from django.urls import reverse
from openpyxl import load_workbook

from apps.academico.models import CicloEscolar, OfertaAcademica, TarifaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.estudiantes.models import Encargado, EstudianteEncargado
from apps.pagos.testing_historico import inscripcion_historica_de_modelo

from .test_http import RegistroHTTPBase


class ReportesEncargadosTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        usuario = get_user_model()
        for nombre, grupo in (("coordinacion", ACADEMIC_COORDINATION), ("direccion", DIRECTION),
                              ("secretaria", SECRETARIAT)):
            actor = usuario.objects.create_user(username=f"encargados_ficticio_{nombre}")
            actor.groups.add(Group.objects.get(name=grupo))
            setattr(cls, nombre, actor)

    def test_filtros_relaciones_y_conteo_de_personas(self):
        primera = self.registrar(nombres="Alumna primera ficticia")
        segunda = self.registrar(self.primaria, nombres="Alumno segundo ficticio",
                                encargado_nombres="Otro encargado")
        principal = primera.estudiante.encargados.get(principal=True)
        EstudianteEncargado.objects.create(
            estudiante=segunda.estudiante, encargado=principal.encargado,
            parentesco=EstudianteEncargado.Parentesco.MADRE,
        )
        ciclo_posterior = CicloEscolar.objects.create(anio=2028)
        datos_oferta = {campo.attname: getattr(self.oferta, campo.attname)
                        for campo in self.oferta._meta.fields if not campo.primary_key}
        datos_oferta["ciclo_escolar_id"] = ciclo_posterior.pk
        oferta_posterior = OfertaAcademica.objects.create(**datos_oferta)
        tarifa_posterior = TarifaAcademica.objects.create(
            oferta=oferta_posterior, revision=1, inscripcion="250.00", mensualidad="140.00")
        inscripcion_historica_de_modelo(
            estudiante=primera.estudiante, ciclo_escolar=ciclo_posterior,
            oferta=oferta_posterior, registrado_por=self.registrador,
            estudia_en_colegio=True, tarifa=tarifa_posterior,
            costo_inscripcion=tarifa_posterior.inscripcion,
            costo_mensualidad=tarifa_posterior.mensualidad,
        )
        self.client.force_login(self.coordinacion)
        url = reverse("inscripciones:reportes_encargados")
        pagina = self.client.get(url)
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(pagina.context["page_obj"].paginator.per_page, 25)
        self.assertEqual(pagina.context["total_encargados"], 2)
        self.assertEqual(len(pagina.context["filas"]), 3)
        self.assertEqual(self.client.get(url, {"ciclo_escolar": ciclo_posterior.pk}).context["total_encargados"], 1)
        self.assertContains(pagina, "Padres y encargados")
        self.assertEqual(self.client.get(url, {"grado": self.primaria.grado_id}).context["total_encargados"], 2)
        self.assertEqual(self.client.get(url, {"grado": self.oferta.grado_id}).context["total_encargados"], 1)
        filtros = {"q": principal.encargado.nombre_completo, "telefono": principal.encargado.telefono,
                   "parentesco": "MADRE", "nivel": self.primaria.nivel_id,
                   "grado": self.primaria.grado_id, "jornada": self.primaria.jornada_id}
        filtrada = self.client.get(url, filtros)
        self.assertEqual(filtrada.context["total_encargados"], 1)
        self.assertEqual(len(filtrada.context["filas"]), 1)
        self.assertEqual(filtrada.context["filas"][0][3], segunda.estudiante.nombre_completo)

    def test_excel_respeta_filtros_y_permisos(self):
        registro = self.registrar(nombres="Alumno para Excel")
        self.registrar(self.primaria, nombres="Alumno excluido")
        encargado = registro.estudiante.encargados.get(principal=True).encargado
        models.QuerySet(model=Encargado).filter(pk=encargado.pk).update(nombre_completo='=HYPERLINK("https://invalid.example","prueba")')
        consulta = reverse("inscripciones:reportes_encargados")
        excel = reverse("inscripciones:reportes_encargados_excel")
        self.client.force_login(self.coordinacion)
        parametros = {"grado": registro.oferta.grado_id, "telefono": "55551234"}
        respuesta = self.client.get(excel, parametros)
        self.assertEqual(respuesta.status_code, 200)
        hoja = load_workbook(BytesIO(respuesta.content)).active
        self.assertEqual(hoja.max_row, 6)
        self.assertEqual(hoja["B6"].data_type, "s")
        self.assertEqual(hoja["B6"].value, "55551234")
        self.assertEqual(hoja["A6"].data_type, "s")
        self.assertTrue(hoja["A6"].value.startswith("=HYPERLINK"))
        self.assertNotIn("CUI", str(list(hoja.values)))
        self.assertNotIn("Alumno excluido", str(list(hoja.values)))
        for actor in (self.secretaria, self.lector, self.ordinario, self.tecnico):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(consulta).status_code, 403)
            self.assertEqual(self.client.get(excel).status_code, 403)
        self.assertEqual(self.client.post(consulta).status_code, 405)
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(consulta).status_code, 200)
        permiso = Permission.objects.get(content_type__app_label="usuarios", codename="consultar_inscripciones")
        Group.objects.get(name=DIRECTION).permissions.remove(permiso)
        self.assertEqual(self.client.get(consulta).status_code, 403)
        self.assertEqual(self.client.get(excel).status_code, 403)
