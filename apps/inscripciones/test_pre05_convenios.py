"""Convenios y horarios sobre matrícula y actores ficticios, solo en DB de pruebas."""

from datetime import date, time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zipfile import ZipFile
from io import BytesIO
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, SimpleTestCase
from django.urls import reverse

from apps.academico.horarios import guardar_horario, horario_vigente
from apps.academico.models import CambioHorarioAcademico, HORARIOS_INICIALES_2027, TarifaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.estudiantes.models import Encargado, Estudiante
from apps.pagos.testing import asegurar_caja_general_pruebas, asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .convenios import _datos, emitir_convenio, registrar_cui_existente
from .convenios_documento import preparar_docx, validar_importes_modelo
from .models import ConvenioEscolar, Inscripcion
from .test_http import RegistroHTTPBase


class RedaccionConvenio2027Tests(SimpleTestCase):
    def test_grado_por_nivel_y_horario_predeterminado_diversificado(self):
        self.assertEqual(HORARIOS_INICIALES_2027["diversificado"], (time(13, 20), time(18)))
        encargados = MagicMock()
        encargados.select_related.return_value.filter.return_value.first.return_value = SimpleNamespace(
            encargado_id=1, encargado=SimpleNamespace(cui="1234567890123", nombre_completo="Encargado Ficticio"))
        estudiante = SimpleNamespace(nombre_completo="Estudiante Ficticio", encargados=encargados)
        ciclo = SimpleNamespace(anio=2027)
        with patch("apps.inscripciones.convenios.PagoInscripcion.objects.filter") as pagos, \
                patch("apps.academico.horarios.HorarioAcademico.objects.filter") as horarios:
            pagos.return_value.exists.return_value = True
            horarios.return_value.first.return_value = None
            for nivel_codigo in HORARIOS_INICIALES_2027:
                with self.subTest(nivel=nivel_codigo):
                    oferta = SimpleNamespace(nivel=SimpleNamespace(codigo=nivel_codigo),
                        grado=SimpleNamespace(nombre="Cuarto"), carrera_id=None, carrera=None)
                    if nivel_codigo == "diversificado":
                        oferta.carrera_id = 1
                        oferta.carrera = SimpleNamespace(nombre="Perito Contador")
                    inscripcion = SimpleNamespace(ciclo_escolar=ciclo, estado=Inscripcion.Estado.INSCRITO,
                        estudiante=estudiante, oferta=oferta)
                    datos = _datos(inscripcion)
                    esperado = "Cuarto de la carrera Perito Contador" if nivel_codigo == "diversificado" else "Cuarto"
                    self.assertEqual(datos["grado_carrera"], esperado)
                    self.assertEqual((datos["entrada"], datos["salida"]), HORARIOS_INICIALES_2027[nivel_codigo])
                    if nivel_codigo == "diversificado":
                        docx, _ = preparar_docx(nivel_codigo=nivel_codigo, fecha=date(2027, 1, 15),
                            encargado="Encargado Ficticio", cui="1234567890123",
                            estudiante="Estudiante Ficticio", grado=datos["grado_carrera"],
                            horario=(datos["entrada"], datos["salida"]))
                        with ZipFile(BytesIO(docx)) as archivo:
                            raiz = ElementTree.fromstring(archivo.read("word/document.xml"))
                        texto = "".join(n.text or "" for n in raiz.iter()
                                        if n.tag == "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")
                        self.assertIn("grado de Cuarto de la carrera Perito Contador", texto)
            horarios.return_value.first.return_value = SimpleNamespace(entrada=time(13, 25), salida=time(18))
            datos_con_horario = _datos(inscripcion)
            self.assertEqual((datos_con_horario["entrada"], datos_con_horario["salida"]),
                             (time(13, 25), time(18)))


class ConveniosYHorariosFicticiosTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        asegurar_caja_general_pruebas()
        usuarios = get_user_model()
        cls.direccion = usuarios.objects.create_user(username="pre05_direccion_ficticia")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.coordinacion = usuarios.objects.create_user(username="pre05_coordinacion_ficticia")
        cls.coordinacion.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))
        cls.cajero = usuarios.objects.create_user(username="pre05_secretaria_ficticia")
        cls.cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.cajero.pk,
                               habilitada=True, tipo_cobro="INSCRIPCION")

    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.cajero)
        asegurar_jornada_pruebas(actor=self.cajero)
        TarifaAcademica.objects.filter(pk=self.oferta.tarifa_vigente.pk).update(
            inscripcion=Decimal("265.00"), mensualidad=Decimal("155.00"))

    def _inscribir(self, *, cui="1234567890123"):
        pagina = self.client.get(reverse("inscripciones:nueva"))
        datos = self.datos(encargado_cui=cui)
        datos.update(token_registro=pagina.context["form"]["token_registro"].value(),
            revision_cobro=pagina.context["firma_revision"], accion_registro="PAGO",
            modalidad_pago="TOTAL", confirmar_cobro="on",
            csrfmiddlewaretoken=self.client.cookies["csrftoken"].value)
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertIn(respuesta.status_code, (200, 302))
        return Inscripcion.objects.get()

    def test_cuatro_modelos_preservan_texto_y_corrigen_solo_diversificado(self):
        tarifas = {"preprimaria": ("265.00", "155.00"), "primaria": ("275.00", "165.00"),
                   "basico": ("290.00", "215.00"), "diversificado": ("390.00", "365.00")}
        for nivel, horario in HORARIOS_INICIALES_2027.items():
            with self.subTest(nivel=nivel):
                docx, huella = preparar_docx(nivel_codigo=nivel, fecha=date(2026, 11, 10),
                    encargado="Ana María de la Cruz", cui="1234567890123",
                    estudiante="Luis José de la Cruz", grado="Cuarto de Prueba", horario=horario)
                self.assertEqual(len(huella), 64)
                validar_importes_modelo(docx, inscripcion=Decimal(tarifas[nivel][0]),
                                        mensualidad=Decimal(tarifas[nivel][1]))
                if nivel == "diversificado":
                    for mensualidad in (Decimal("240.00"), Decimal("265.00")):
                        validar_importes_modelo(docx, inscripcion=Decimal("365.00"),
                                                mensualidad=mensualidad)
                    with self.assertRaises(ValidationError):
                        validar_importes_modelo(docx, inscripcion=Decimal("365.00"),
                                                mensualidad=Decimal("365.00"))
                with ZipFile(BytesIO(docx)) as archivo:
                    xml = archivo.read("word/document.xml").decode("utf-8")
                if nivel in ("primaria", "basico"):
                    raiz = ElementTree.fromstring(xml)
                    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                    texto = "".join(n.text or "" for n in raiz.findall(".//w:t", ns))
                    self.assertIn("QUINTA.\u00a0Actividades\u00a0religiosas.\u00a0La asistencia", texto)
                self.assertIn("Ana María de la Cruz", xml)
                self.assertIn("1234567890123", xml)
                self.assertIn("Luis José de la Cruz", xml)
                self.assertIn(horario[0].strftime("%H:%M"), xml)
                if nivel == "diversificado":
                    self.assertIn("NIVEL DIVERSIFICADO AÑO ESCOLAR 2027", xml)
                    self.assertNotIn("medio, ciclo básico", xml)
                    for carrera in ("Perito Contador con Orientación en Computación",
                                    "Perito en Administración de Empresas con Orientación en Computación",
                                    "Magisterio Infantil Intercultural",
                                    "Bachillerato en Ciencias Biológicas"):
                        self.assertIn(carrera, xml)
                    for carrera_excluida in ("Secretariado Bilingüe", "Bachillerato en Computación",
                                             "Diseño Gráfico", "Mecánica Automotriz"):
                        self.assertNotIn(carrera_excluida, xml)

    def test_horario_autoridad_version_historial_y_rechazo_directo(self):
        url = reverse("inscripciones:horarios")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.direccion)
        pagina = self.client.get(url)
        self.assertEqual(pagina.status_code, 200)
        fila = next(f for f in pagina.context["filas"] if f["nivel"].codigo == "preprimaria")
        version = fila["form"].initial["version"]
        datos = {"nivel": fila["nivel"].pk, "version": version, "entrada": "08:00",
                 "salida": "12:00", "motivo": "Ajuste académico ficticio",
                 "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value}
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(horario_vigente(pagina.context["ciclo"], fila["nivel"]), (time(8), time(12)))
        self.assertEqual(CambioHorarioAcademico.objects.count(), 1)
        cambio = CambioHorarioAcademico.objects.get()
        self.assertEqual((cambio.anterior_entrada, cambio.nueva_entrada), (time(7, 50), time(8)))
        self.assertEqual(self.client.post(url, datos).status_code, 200)
        self.assertEqual(CambioHorarioAcademico.objects.count(), 1)
        self.client.force_login(self.cajero)
        self.assertEqual(self.client.post(url, datos).status_code, 403)
        with self.assertRaises(PermissionDenied):
            guardar_horario(actor=self.cajero, ciclo=pagina.context["ciclo"], nivel=fila["nivel"],
                entrada=time(8, 10), salida=time(12), motivo="Intento", version=version)

    def test_cui_compartido_no_se_inventa_y_convenio_se_reimprime_inmutable(self):
        inscripcion = self._inscribir()
        encargado = inscripcion.estudiante.encargado_principal.encargado

        # Representa en la base aislada un expediente anterior sin CUI.
        Encargado.objects.filter(pk=encargado.pk).update(cui=None)
        encargado.refresh_from_db()
        self.assertIsNone(encargado.cui)
        with self.assertRaises(ValidationError):
            emitir_convenio(actor=self.cajero, inscripcion_id=inscripcion.pk)
        with self.assertRaises(PermissionDenied):
            registrar_cui_existente(actor=self.cajero, encargado_id=encargado.pk, cui="1234567890123")
        registrar_cui_existente(actor=self.direccion, encargado_id=encargado.pk, cui="1234567890123")
        self.assertEqual(Encargado.objects.get(pk=encargado.pk).cui, "1234567890123")
        with patch("apps.inscripciones.convenios.convertir_pdf", return_value=b"%PDF-1.4 ficticio"):
            documento = emitir_convenio(actor=self.cajero, inscripcion_id=inscripcion.pk)
        self.assertEqual(ConvenioEscolar.objects.count(), 1)
        self.assertEqual(documento.entrada, time(7, 50))
        from django.core import signing
        from apps.academico.horarios import SALT, _version
        nivel = inscripcion.oferta.nivel
        ciclo = inscripcion.ciclo_escolar
        version = signing.dumps(_version(ciclo, nivel, None), salt=SALT)
        guardar_horario(actor=self.coordinacion, ciclo=ciclo, nivel=nivel,
            entrada=time(8, 5), salida=time(12), motivo="Cambio ficticio posterior",
            version=version)
        documento.refresh_from_db()
        self.assertEqual((documento.entrada, bytes(documento.pdf)), (time(7, 50), b"%PDF-1.4 ficticio"))
        self.assertEqual(emitir_convenio(actor=self.cajero, inscripcion_id=inscripcion.pk).pk, documento.pk)
        self.assertEqual(self.client.get(reverse("inscripciones:convenio_pdf", args=[documento.identificador])).content,
                         b"%PDF-1.4 ficticio")
        descarga = self.client.get(reverse("inscripciones:convenio_pdf", args=[documento.identificador]))
        self.assertIn(f"CSA-convenio-{documento.identificador}.pdf", descarga["Content-Disposition"])
        self.assertContains(self.client.get(reverse("inscripciones:convenio", args=[inscripcion.pk])),
                            "no tiene código personal")
        Estudiante.objects.filter(pk=inscripcion.estudiante_id).update(codigo_personal="1234567890123")
        descarga = self.client.get(reverse("inscripciones:convenio_pdf", args=[documento.identificador]))
        self.assertIn("Elena Prueba HTTP - 1234567890123 - pk.pdf", descarga["Content-Disposition"])
        self.client.force_login(self.tecnico)
        self.assertEqual(self.client.get(reverse("inscripciones:convenio_pdf", args=[documento.identificador])).status_code, 403)

    def test_pdf_fallido_no_crea_convenio_y_cui_no_se_duplica(self):
        inscripcion = self._inscribir()
        with patch("apps.inscripciones.convenios.convertir_pdf", side_effect=ValidationError("Conversión fallida")):
            with self.assertRaises(ValidationError):
                emitir_convenio(actor=self.cajero, inscripcion_id=inscripcion.pk)
            self.assertEqual(self.client.get(reverse("inscripciones:convenio", args=[inscripcion.pk])).status_code, 200)
            self.assertEqual(self.client.post(reverse("inscripciones:convenio", args=[inscripcion.pk]),
                {"csrfmiddlewaretoken": self.client.cookies["csrftoken"].value}).status_code, 200)
        self.assertFalse(ConvenioEscolar.objects.exists())
        otro = Encargado.objects.create(nombre_completo="Encargado ficticio distinto", telefono="55556789")
        with self.assertRaises(ValidationError):
            registrar_cui_existente(actor=self.direccion, encargado_id=otro.pk, cui="1234567890123")
