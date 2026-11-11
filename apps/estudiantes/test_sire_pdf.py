"""Regresiones de precarga PDF con identidades enteramente ficticias."""

from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION
from apps.estudiantes.models import Estudiante, ImportacionSIRE, RegistroSIRE
from apps.estudiantes.sire_pdf import CORRESPONDENCIA, ENCABEZADOS, _nombre_verificado
from apps.inscripciones.models import Inscripcion
from apps.pagos.models import PagoInscripcion
from apps.pagos.caja_models import MovimientoCaja


class PrecargaPDFSIREFicticiaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        cls.actor = get_user_model().objects.create_user(username="sire_pdf_ficticio")
        cls.actor.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))

    def test_pdf_reutiliza_vista_previa_confirmacion_y_duplicados(self):
        self.client.force_login(self.actor)
        url = reverse("inscripciones:importar_sire")
        def fila(numero, codigo):
            valores = ["Ana María", "De la Cruz Del Cid", "2019-01-02", codigo,
                       "MUJER", "Preprimaria", "PÁRVULOS 3", "", "2026", "1", str(numero), ""]
            return {"fila": numero + 1, "valores": valores}
        with patch("apps.estudiantes.sire.leer_pdf_sire", return_value=(list(ENCABEZADOS), [fila(1, "ABC1234"), fila(2, "ABC1234")])):
            respuesta = self.client.post(url, {"accion": "CARGAR", "archivo": SimpleUploadedFile(
                "sire-ficticio.pdf", b"%PDF-1.7 ficticio", content_type="application/pdf")})
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["pdf_fijo"])
        lote = ImportacionSIRE.objects.get()
        self.assertEqual(lote.correspondencia, CORRESPONDENCIA)
        self.assertEqual(RegistroSIRE.objects.count(), 0)
        self.assertEqual(self.client.post(url, {"lote": str(lote.identificador),
            "accion": "CONFIRMAR", "confirmar": "on"}).status_code, 200)
        lote.refresh_from_db()
        self.assertEqual((lote.importados, lote.omitidos, lote.errores), (1, 1, 1))
        self.assertEqual(RegistroSIRE.objects.count(), 1)
        self.client.post(url, {"lote": str(lote.identificador), "accion": "CONFIRMAR", "confirmar": "on"})
        self.assertEqual(RegistroSIRE.objects.count(), 1)
        self.assertFalse(Estudiante.objects.exists())
        self.assertFalse(Inscripcion.objects.exists())
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_nombres_partidos_y_codigo_pendiente_sin_division_inventada(self):
        apellido, nombre, codigo = _nombre_verificado(
            "De León De Paz", "Ana María Del", "ABC1234",
            "De León De Paz Ana María Del", ["Cid", "02/01/2019 Guatemalteca FEMENINO"],
            "02/01/2019", nombre_continuado="Cid")
        self.assertEqual((apellido, nombre, codigo), ("De León De Paz", "Ana María Del Cid", ""))
        apellido, nombre, codigo = _nombre_verificado(
            "López Ó", "Ana María", "ABC1234", "López", ["López", "Ana María 02/01/2019"],
            "02/01/2019", apellido_continuado="López")
        self.assertEqual((apellido, nombre, codigo), ("López López", "Ana María", ""))
        apellido, nombre, codigo = _nombre_verificado(
            "De la Cruz", "Ana María", "PEND500249", "", ["9", "De la Cruz Ana María 02/01/2019"],
            "02/01/2019")
        self.assertEqual((apellido, nombre, codigo), ("De la Cruz", "Ana María", "PEND5002499"))
        with self.assertRaises(ValidationError):
            _nombre_verificado("De la Cruz", "Ana María", "ABC1234",
                               "Otro apellido Ana María 02/01/2019", [], "02/01/2019")
