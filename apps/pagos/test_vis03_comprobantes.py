"""Presentación compartida de comprobantes con datos exclusivamente ficticios."""

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import SimpleTestCase


class ComprobantesMembreteTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        estudiante = SimpleNamespace(nombre_completo="Estudiante Ficticio", codigo_personal="FICTICIO-001")
        oferta = SimpleNamespace(
            nivel=SimpleNamespace(nombre="Primaria"), grado=SimpleNamespace(nombre="Primero"),
            carrera_id=None,
        )
        cls.inscripcion = SimpleNamespace(
            estudiante=estudiante, ciclo_escolar=SimpleNamespace(anio=2027),
            oferta=oferta, fecha_formalizacion=datetime(2027, 1, 10),
        )
        cls.pago = SimpleNamespace(
            referencia="FICTICIO-REC-001", monto=Decimal("365.00"), saldo_restante=Decimal("0.00"),
            fecha_confirmacion=datetime(2027, 1, 10, 9, 15), recibido_por=SimpleNamespace(username="cajero_ficticio"),
        )

    def renderizar(self, plantilla, copia_familia, **extra):
        return render_to_string(plantilla, {
            "inscripcion": self.inscripcion, "pago": self.pago,
            "copia_titulo": "Estudiante" if copia_familia else "Colegio",
            "copia_familia": copia_familia, "copia_id": "copia-ficticia",
            "direccion_sistema": "https://sistema.example.invalid/",
            "recibo": {"detalle": {"total": Decimal("365.00")}},
            "conceptos_mensuales": [], "referencia": self.pago.referencia,
            "conceptos": [{"meses": [1], "periodo": "Enero", "total": Decimal("240.00")}],
            "pagos": [self.pago], "total": Decimal("240.00"),
            **extra,
        })

    def test_inscripcion_membrete_url_credenciales_y_reimpresion(self):
        plantilla = "pagos/includes/copia_recepcion.html"
        credenciales = {"estudiante": {"usuario": "est_ficticio", "clave": "Abc123xy"}}
        estudiante = self.renderizar(plantilla, True, credenciales=credenciales)
        colegio = self.renderizar(plantilla, False, credenciales=credenciales)
        reimpresion = self.renderizar(plantilla, True, credenciales=None)
        for html in (estudiante, colegio, reimpresion):
            for texto in ("Colegio Santiago Apóstol", "2ª. Ave. 3-15", "7760-0199 / 7760-0425",
                          "cosantatejutla2014@gmail.com", "5606-2969", "Comprobante de inscripción",
                          "FICTICIO-REC-001", "Q365.00", "PREPRIMARIA · PRIMARIA · BÁSICO · DIVERSIFICADO"):
                self.assertIn(texto, html)
        self.assertIn("pre03-acceso-sistema", estudiante)
        self.assertIn("https://sistema.example.invalid/", estudiante)
        self.assertLess(estudiante.index("pre03-acceso-sistema"), estudiante.index("pre03-pie-institucional"))
        self.assertNotIn("pre03-acceso-sistema", colegio)
        self.assertIn("Atendido por", colegio)
        self.assertNotIn("Atendido por", estudiante)
        self.assertIn("Abc123xy", estudiante)
        self.assertNotIn("Abc123xy", colegio)
        self.assertNotIn("Abc123xy", reimpresion)

    def test_mensualidades_individual_y_lote_comparten_membrete_sin_url(self):
        for copia_familia in (True, False):
            with self.subTest(copia_familia=copia_familia):
                html = self.renderizar("pagos/mensualidades/includes/copia_lote.html", copia_familia)
                self.assertIn("Colegio Santiago Apóstol", html)
                self.assertIn("2ª. Ave. 3-15", html)
                self.assertIn("5606-2969", html)
                self.assertIn("Comprobante de recepción", html)
                self.assertNotIn("Comprobante de inscripción", html)
                self.assertIn("Mensualidad Enero", html)
                self.assertIn("Q240.00", html)
                self.assertIn("pre03-pie-institucional", html)
                self.assertNotIn("pre03-acceso-sistema", html)
                self.assertEqual("Atendido por" in html, not copia_familia)

    def test_variante_no_cambia_otros_documentos(self):
        html = render_to_string("includes/encabezado_institucional.html", {"subtitulo": "Reporte"})
        self.assertIn("Colegio Santiago Apóstol", html)
        self.assertNotIn("institution-receipt-contact", html)
