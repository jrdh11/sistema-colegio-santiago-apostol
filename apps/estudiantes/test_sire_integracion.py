"""Precarga y sugerencias SIRE con identidades y base de datos ficticias."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.academico.models import OfertaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION
from apps.estudiantes.models import Estudiante, ImportacionSIRE, RegistroSIRE
from apps.estudiantes.sire import evaluar_filas, validar_seleccion
from apps.estudiantes.sire_grados import dividir_apellidos, nombre_presentacion, procedencia_y_sugerencia


class InterpretacionSIRETests(SimpleTestCase):
    def test_nombres_y_apellidos_compuestos(self):
        self.assertEqual(nombre_presentacion("MARÍA JOSÉ ÑÁÑEZ"), "María José Ñáñez")
        self.assertEqual(dividir_apellidos("LÓPEZ"), ("López", "", False))
        self.assertEqual(dividir_apellidos("LÓPEZ GARCÍA"), ("López", "García", False))
        self.assertEqual(dividir_apellidos("DE LEÓN GARCÍA"), ("De León García", "", True))

    def test_equivalencias_y_promociones_sin_inventar_carrera(self):
        casos = (
            ("Preprimaria", "PÁRVULOS 1", "", ("preprimaria", "prekinder", "preprimaria", "kinder")),
            ("Preprimaria", "PÁRVULOS 2", "", ("preprimaria", "kinder", "preprimaria", "preparatoria")),
            ("Preprimaria", "PÁRVULOS 3", "", ("preprimaria", "preparatoria", "primaria", "primero")),
            ("Primaria", "SEXTO", "", ("primaria", "sexto", "basico", "primero")),
            ("Básico", "TERCERO BASICO", "", ("basico", "tercero", None, None)),
            ("Diversificado", "CUARTO", "182 - PERITO CONTADOR CON ORIENTACIÓN EN COMPUTACIÓN",
             ("diversificado", "cuarto", "diversificado", "quinto")),
        )
        for nivel, grado, carrera, esperado in casos:
            with self.subTest(nivel=nivel, grado=grado):
                resultado = procedencia_y_sugerencia({"ciclo_procedencia": "2026", "nivel_2026": nivel,
                    "grado_2026": grado, "carrera_2026": carrera})
                self.assertEqual(tuple(resultado[k] for k in ("nivel_anterior", "grado_anterior", "nivel", "grado")), esperado)
        self.assertIsNone(procedencia_y_sugerencia({"ciclo_procedencia": "2026", "nivel_2026": "Diversificado",
            "grado_2026": "CUARTO", "carrera_2026": "999 - CARRERA DESCONOCIDA"}))


class PrecargaIntegradaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        call_command("configurar_oferta_2027", stdout=StringIO())
        cls.actor = get_user_model().objects.create_user(username="sire_integracion_ficticio")
        cls.actor.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))

    def crear_lote(self, datos):
        lote = ImportacionSIRE.objects.create(nombre_archivo="ficticio.pdf", sha256="f" * 64,
            creada_por=self.actor, estado="CONFIRMADA", correspondencia={k: i for i, k in enumerate(datos)},
            filas=[{"fila": 2, "valores": list(datos.values())}])
        registro = RegistroSIRE.objects.create(importacion=lote, fila=2, datos=datos,
            codigo_personal=datos["codigo_personal"])
        return lote, registro

    def test_busqueda_apellidos_cui_procedencia_y_oferta_activa(self):
        datos = {"nombres": "MARÍA JOSÉ", "apellidos_originales": "LÓPEZ GARCÍA",
            "fecha_nacimiento": "2018-01-02", "codigo_personal": "ABC1234", "cui_estudiante": "1234567890123",
            "sexo": "MUJER", "nivel_2026": "Primaria", "grado_2026": "PRIMERO",
            "ciclo_procedencia": "2026", "establecimiento_2026": "Colegio Santiago Apóstol"}
        _, registro = self.crear_lote(datos)
        self.client.force_login(self.actor)
        respuesta = self.client.get(reverse("inscripciones:buscar_sire"), {"q": "GARCÍA", "token": "ficticio"})
        self.assertEqual(respuesta.status_code, 200)
        encontrado = respuesta.json()["resultados"][0]
        self.assertEqual((encontrado["nombres"], encontrado["primer_apellido"], encontrado["segundo_apellido"]),
            ("María José", "López", "García"))
        self.assertTrue(encontrado["estudia_en_colegio"])
        self.assertEqual(encontrado["oferta_sugerida"], OfertaAcademica.objects.get(
            nivel__codigo="primaria", grado__codigo="segundo").pk)
        self.assertEqual(encontrado["cui"], datos["cui_estudiante"])
        self.assertEqual(validar_seleccion(actor=self.actor, seleccion=encontrado["seleccion"], token="ficticio",
            datos={"nombres": encontrado["nombres"], "primer_apellido": "López", "segundo_apellido": "García",
                "fecha_nacimiento": datos["fecha_nacimiento"], "codigo_personal": "ABC1234", "sexo": "MUJER",
                "cui": datos["cui_estudiante"]}), registro)
        with self.assertRaises(ValidationError):
            validar_seleccion(actor=self.actor, seleccion=encontrado["seleccion"], token="ficticio",
                datos={"nombres": "María José", "primer_apellido": "López", "segundo_apellido": "García",
                    "fecha_nacimiento": datos["fecha_nacimiento"], "codigo_personal": "ABC1234", "sexo": "MUJER",
                    "cui": "9999999999999"})

    def test_cui_opcional_unico_y_lote_duplicado(self):
        estudiante = Estudiante(nombres="Ana", apellidos="Ficticia", primer_apellido="Ficticia",
            apellidos_pendientes_revision=False, fecha_nacimiento="2019-01-01", sexo="MUJER",
            direccion="Dirección ficticia", cui="1234567890123")
        estudiante.full_clean(); estudiante.save()
        otro = Estudiante(nombres="Eva", apellidos="Ficticia", primer_apellido="Ficticia",
            apellidos_pendientes_revision=False, fecha_nacimiento="2019-01-01", sexo="MUJER",
            direccion="Dirección ficticia", cui="1234567890123")
        with self.assertRaises(ValidationError):
            otro.full_clean()
        otro.cui = ""; otro.full_clean()
        datos = {"nombres": "Eva", "apellidos_originales": "FICTICIA", "codigo_personal": "XYZ1234",
            "cui_estudiante": "1234567890123", "fecha_nacimiento": "2019-01-01"}
        lote, _ = self.crear_lote(datos)
        resultado = evaluar_filas(lote)
        self.assertTrue(resultado[0]["omitido"])
        self.assertTrue(any("CUI" in mensaje for mensaje in resultado[0]["incidencias"]))

    def test_tercero_basico_no_elige_carrera_y_procedencia_externa_no_se_marca(self):
        datos = {"nombres": "ELENA MARÍA", "apellidos_originales": "DE LEÓN GARCÍA",
            "fecha_nacimiento": "2011-01-02", "codigo_personal": "FIC9876", "sexo": "MUJER",
            "nivel_2026": "Básico", "grado_2026": "TERCERO BASICO", "ciclo_procedencia": "2026",
            "establecimiento_2026": "Otro colegio ficticio"}
        self.crear_lote(datos)
        self.client.force_login(self.actor)
        respuesta = self.client.get(reverse("inscripciones:buscar_sire"), {"q": "FIC9876", "token": "ficticio"})
        antecedente = respuesta.json()["resultados"][0]
        self.assertIsNone(antecedente["oferta_sugerida"])
        self.assertFalse(antecedente["estudia_en_colegio"])
        self.assertTrue(antecedente["revisar_apellidos"])
        self.assertEqual((antecedente["primer_apellido"], antecedente["segundo_apellido"]), ("De León García", ""))
        self.assertIsNotNone(validar_seleccion(actor=self.actor, seleccion=antecedente["seleccion"], token="ficticio",
            datos={"nombres": "Elena María", "primer_apellido": "De León", "segundo_apellido": "García",
                "fecha_nacimiento": "2011-01-02", "codigo_personal": "FIC9876", "sexo": "MUJER"}))
        with self.assertRaises(ValidationError):
            validar_seleccion(actor=self.actor, seleccion=antecedente["seleccion"], token="ficticio",
                datos={"nombres": "Elena María", "primer_apellido": "De León", "segundo_apellido": "Pérez",
                    "fecha_nacimiento": "2011-01-02", "codigo_personal": "FIC9876", "sexo": "MUJER"})

    def test_diversificado_sugiere_la_misma_carrera_solo_si_existe_oferta(self):
        datos = {"nombres": "MARTA FICTICIA", "apellidos_originales": "LÓPEZ GARCÍA",
            "fecha_nacimiento": "2009-03-04", "codigo_personal": "FIC2345", "sexo": "MUJER",
            "nivel_2026": "Diversificado", "grado_2026": "CUARTO",
            "carrera_2026": "269 - BACHILLERATO EN CIENCIAS Y LETRAS CON ORIENTACIÓN EN CIENCIAS BIOLÓGICAS",
            "ciclo_procedencia": "2026", "establecimiento_2026": "Colegio Santiago Apóstol"}
        self.crear_lote(datos)
        self.client.force_login(self.actor)
        antecedente = self.client.get(reverse("inscripciones:buscar_sire"),
            {"q": "FIC2345", "token": "ficticio"}).json()["resultados"][0]
        self.assertEqual(antecedente["oferta_sugerida"], OfertaAcademica.objects.get(
            nivel__codigo="diversificado", grado__codigo="quinto",
            carrera__codigo="bachillerato-biologicas").pk)
