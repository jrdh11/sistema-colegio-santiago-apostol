"""Precarga y sugerencias SIRE con identidades y base de datos ficticias."""

from io import BytesIO, StringIO
import hashlib

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.academico.models import Jornada, OfertaAcademica, TarifaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION
from apps.estudiantes.models import Estudiante, ImportacionSIRE, RegistroSIRE
from apps.estudiantes.sire import confirmar_importacion, evaluar_filas, validar_seleccion
from apps.estudiantes.sire_grados import dividir_apellidos, nombre_presentacion, procedencia_y_sugerencia


class InterpretacionSIRETests(SimpleTestCase):
    def test_nombres_y_apellidos_compuestos(self):
        self.assertEqual(nombre_presentacion("MARÍA JOSÉ ÑÁÑEZ"), "María José Ñáñez")
        self.assertEqual(dividir_apellidos("LÓPEZ"), ("López", "", False))
        self.assertEqual(dividir_apellidos("LÓPEZ GARCÍA"), ("López", "García", False))
        self.assertEqual(dividir_apellidos("DE LEÓN GARCÍA"), ("De León", "García", False))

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

    def test_duracion_real_de_carreras_y_fin_de_ciclo(self):
        carreras = (
            ("182 - PERITO CONTADOR CON ORIENTACIÓN EN COMPUTACIÓN", "perito-contador", True),
            ("064 - PERITO EN ADMINISTRACIÓN DE EMPRESAS CON ORIENTACIÓN EN COMPUTACIÓN", "perito-administracion", True),
            ("187 - MAGISTERIO INFANTIL INTERCULTURAL", "magisterio-infantil", True),
            ("269 - BACHILLERATO EN CIENCIAS Y LETRAS CON ORIENTACIÓN EN CIENCIAS BIOLÓGICAS", "bachillerato-biologicas", False),
        )
        for texto, codigo, tiene_sexto in carreras:
            with self.subTest(carrera=codigo):
                for grado, siguiente in (("CUARTO", "quinto"), ("QUINTO", "sexto" if tiene_sexto else None), ("SEXTO", None)):
                    resultado = procedencia_y_sugerencia({"ciclo_procedencia": "2026", "nivel_2026": "Diversificado",
                        "grado_2026": grado, "carrera_2026": texto})
                    self.assertEqual(resultado["carrera"], codigo)
                    self.assertEqual(resultado["grado"], siguiente)

    def test_equivalencias_de_niveles_completas(self):
        casos = (
            ("Preprimaria", "PÁRVULOS 1", "preprimaria", "kinder"),
            ("Preprimaria", "PÁRVULOS 2", "preprimaria", "preparatoria"),
            ("Preprimaria", "PÁRVULOS 3", "primaria", "primero"),
            *(("Primaria", grado, nivel, siguiente) for grado, nivel, siguiente in (
                ("PRIMERO", "primaria", "segundo"), ("SEGUNDO", "primaria", "tercero"),
                ("TERCERO", "primaria", "cuarto"), ("CUARTO", "primaria", "quinto"),
                ("QUINTO", "primaria", "sexto"), ("SEXTO", "basico", "primero"))),
            ("Básico", "PRIMERO", "basico", "segundo"),
            ("Básico", "SEGUNDO", "basico", "tercero"),
            ("Básico", "TERCERO", None, None),
        )
        for nivel, grado, destino, siguiente in casos:
            with self.subTest(nivel=nivel, grado=grado):
                resultado = procedencia_y_sugerencia({"ciclo_procedencia": "2026", "nivel_2026": nivel,
                    "grado_2026": grado})
                self.assertEqual((resultado["nivel"], resultado["grado"]), (destino, siguiente))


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

    def _xlsx_ficticio(self):
        from openpyxl import Workbook

        libro = Workbook()
        hoja = libro.active
        hoja.append(["Nombres", "Apellidos", "Código", "Fecha", "Sexo", "Nivel", "Grado", "Ciclo", "Establecimiento"])
        hoja.append(["MARTA", "LÓPEZ GARCÍA", "VIS001", "2018-03-04", "MUJER", "Primaria", "PRIMERO", "2026", "Escuela externa ficticia"])
        salida = BytesIO()
        libro.save(salida)
        return salida.getvalue()

    def test_recupera_borrador_propio_sin_releer_ni_duplicar_archivo(self):
        contenido = self._xlsx_ficticio()
        lote = ImportacionSIRE.objects.create(nombre_archivo="precarga-ficticia.xlsx",
            sha256=hashlib.sha256(contenido).hexdigest(), creada_por=self.actor,
            encabezados=["Nombres", "Apellidos"], filas=[{"fila": 2, "valores": ["MARTA", "LÓPEZ GARCÍA"]}],
            correspondencia={"nombres": 0, "apellidos_originales": 1})
        self.client.force_login(self.actor)
        url = reverse("inscripciones:importar_sire")
        self.assertNotContains(self.client.get(url), "Lotes anteriores de tu cuenta")
        respuesta = self.client.post(url, {"accion": "CARGAR", "archivo": SimpleUploadedFile("otra-copia.xlsx", contenido)})
        self.assertEqual(respuesta.context["lote"].pk, lote.pk)
        self.assertContains(respuesta, "Se recuperó el borrador existente")
        self.assertEqual(respuesta.context["total_filas"], 1)
        self.assertEqual(ImportacionSIRE.objects.count(), 1)

        ajeno = get_user_model().objects.create_user(username="sire_ajeno_ficticio")
        ajeno.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))
        self.client.force_login(ajeno)
        respuesta = self.client.post(url, {"accion": "CARGAR", "archivo": SimpleUploadedFile("copia.xlsx", contenido)})
        self.assertContains(respuesta, "No se pudo crear un lote con este archivo")
        self.assertNotContains(respuesta, "precarga-ficticia.xlsx")
        self.assertEqual(self.client.get(url, {"lote": lote.identificador}).status_code, 404)

    def test_confirmado_se_consulta_sin_duplicar_y_conserva_origen_xlsx(self):
        contenido = self._xlsx_ficticio()
        encabezados = ["Nombres", "Apellidos", "Código", "Fecha", "Sexo", "Nivel", "Grado", "Ciclo", "Establecimiento"]
        lote = ImportacionSIRE.objects.create(nombre_archivo="sire-ficticio.xlsx",
            sha256=hashlib.sha256(contenido).hexdigest(), creada_por=self.actor,
            encabezados=encabezados,
            filas=[{"fila": 2, "valores": ["MARTA", "LÓPEZ GARCÍA", "VIS001", "2018-03-04", "MUJER", "Primaria", "PRIMERO", "2026", "Escuela externa ficticia"]}],
            correspondencia={"nombres": 0, "apellidos_originales": 1, "codigo_personal": 2,
                "fecha_nacimiento": 3, "sexo": 4, "nivel_2026": 5, "grado_2026": 6,
                "ciclo_procedencia": 7, "establecimiento_2026": 8})
        confirmar_importacion(lote, self.actor)
        registro = RegistroSIRE.objects.get(importacion=lote)
        self.assertEqual(registro.datos["establecimiento_2026"], "Escuela externa ficticia")
        self.client.force_login(self.actor)
        url = reverse("inscripciones:importar_sire")
        respuesta = self.client.post(url, {"accion": "CARGAR", "archivo": SimpleUploadedFile("sire-ficticio.xlsx", contenido)})
        self.assertEqual(respuesta.context["lote"].pk, lote.pk)
        self.assertContains(respuesta, "El archivo ya fue confirmado")
        self.assertContains(respuesta, "Registros disponibles: 1")
        self.assertEqual(ImportacionSIRE.objects.count(), 1)
        encontrado = self.client.get(reverse("inscripciones:buscar_sire"),
            {"q": "VIS001", "token": "ficticio"}).json()["resultados"][0]
        self.assertEqual(encontrado["establecimiento_origen"], "Escuela externa ficticia")
        self.assertEqual(encontrado["tipo_establecimiento"], "")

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
        self.assertEqual(encontrado["establecimiento_origen"], "Colegio Santiago Apóstol")
        self.assertEqual(encontrado["tipo_establecimiento"], "PRIVADO")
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
        self.assertEqual(antecedente["establecimiento_origen"], "Otro colegio ficticio")
        self.assertEqual(antecedente["tipo_establecimiento"], "")
        self.assertEqual(antecedente["cui"], "")
        self.assertFalse(antecedente["revisar_apellidos"])
        self.assertEqual((antecedente["primer_apellido"], antecedente["segundo_apellido"]), ("De León", "García"))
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

    def test_sin_oferta_activa_exige_seleccion_manual(self):
        oferta = OfertaAcademica.objects.get(nivel__codigo="diversificado", grado__codigo="quinto",
            carrera__codigo="bachillerato-biologicas")
        oferta.disponible = False
        oferta.save(update_fields=["disponible"])
        self.crear_lote({"nombres": "MARTA FICTICIA", "apellidos_originales": "LÓPEZ GARCÍA",
            "fecha_nacimiento": "2009-03-04", "codigo_personal": "FIC2345", "sexo": "MUJER",
            "nivel_2026": "Diversificado", "grado_2026": "CUARTO",
            "carrera_2026": "269 - BACHILLERATO EN CIENCIAS Y LETRAS CON ORIENTACIÓN EN CIENCIAS BIOLÓGICAS",
            "ciclo_procedencia": "2026"})
        self.client.force_login(self.actor)
        antecedente = self.client.get(reverse("inscripciones:buscar_sire"),
            {"q": "FIC2345", "token": "ficticio"}).json()["resultados"][0]
        self.assertIsNone(antecedente["oferta_sugerida"])
        self.assertIn("No hay oferta activa", antecedente["recomendacion"])

    def test_varias_ofertas_no_preseleccionan_jornada(self):
        original = OfertaAcademica.objects.get(nivel__codigo="primaria", grado__codigo="segundo")
        jornada = Jornada.objects.create(codigo="alternativa", nombre="Alternativa", activo=True)
        original.nivel.jornadas_permitidas.add(jornada)
        adicional = OfertaAcademica.objects.create(ciclo_escolar=original.ciclo_escolar,
            jornada=jornada, nivel=original.nivel, grado=original.grado, disponible=True)
        TarifaAcademica.objects.create(oferta=adicional, inscripcion="260.00", mensualidad="150.00")
        self.crear_lote({"nombres": "MARTA FICTICIA", "apellidos_originales": "LÓPEZ GARCÍA",
            "fecha_nacimiento": "2018-03-04", "codigo_personal": "FIC2345", "sexo": "MUJER",
            "nivel_2026": "Primaria", "grado_2026": "PRIMERO", "ciclo_procedencia": "2026"})
        self.client.force_login(self.actor)
        antecedente = self.client.get(reverse("inscripciones:buscar_sire"),
            {"q": "FIC2345", "token": "ficticio"}).json()["resultados"][0]
        self.assertIsNone(antecedente["oferta_sugerida"])
        self.assertIn("varias ofertas", antecedente["recomendacion"])

    def test_carrera_desconocida_conserva_original_y_muestra_incidencia(self):
        datos = {"nombres": "MARTA FICTICIA", "apellidos_originales": "LÓPEZ GARCÍA",
            "fecha_nacimiento": "2009-03-04", "codigo_personal": "FIC2345", "sexo": "MUJER",
            "nivel_2026": "Diversificado", "grado_2026": "CUARTO",
            "carrera_2026": "999 - CARRERA FICTICIA DESCONOCIDA", "ciclo_procedencia": "2026"}
        lote, _ = self.crear_lote(datos)
        fila = evaluar_filas(lote)[0]
        self.assertEqual(fila["datos"]["carrera_2026"], datos["carrera_2026"])
        self.assertTrue(any("Carrera SIRE sin correspondencia" in aviso for aviso in fila["incidencias"]))
