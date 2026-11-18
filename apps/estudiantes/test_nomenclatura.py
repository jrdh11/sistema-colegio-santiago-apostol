"""Abreviaturas documentales sin acceder a bases institucionales."""

from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from .nomenclatura import GRADOS, nombre_documento_estudiante


def inscripcion_ficticia(nivel, grado, carrera=None, *, codigo="1234567890123", apellido="De la Cruz"):
    estudiante = SimpleNamespace(nombres="José Ricardo", primer_apellido=apellido,
        codigo_personal=codigo, apellidos_pendientes_revision=False)
    oferta = SimpleNamespace(nivel=SimpleNamespace(codigo=nivel), grado=SimpleNamespace(codigo=grado),
        carrera_id=1 if carrera else None, carrera=SimpleNamespace(codigo=carrera) if carrera else None)
    return SimpleNamespace(estudiante=estudiante, oferta=oferta)


class NomenclaturaDocumentalTests(SimpleTestCase):
    def test_todas_las_abreviaturas_y_apellido_compuesto(self):
        for nivel, grados in GRADOS.items():
            carreras = grados.items() if nivel == "diversificado" else ((None, grados),)
            for carrera, opciones in carreras:
                for grado, abreviatura in opciones.items():
                    with self.subTest(nivel=nivel, carrera=carrera, grado=grado):
                        inscripcion = inscripcion_ficticia(nivel, grado, carrera)
                        self.assertEqual(nombre_documento_estudiante(inscripcion),
                            f"Jose De la Cruz - 1234567890123 - {abreviatura}")

    def test_sin_codigo_apellido_verificado_o_grado_no_inventa_nombre(self):
        largo = inscripcion_ficticia("primaria", "primero", apellido="L" * 120,
                                     codigo="1" * 64)
        largo.estudiante.nombres = "J" * 120
        casos = (inscripcion_ficticia("primaria", "primero", codigo=""),
                 inscripcion_ficticia("primaria", "primero", apellido=""),
                 inscripcion_ficticia("primaria", "septimo"),
                 inscripcion_ficticia("diversificado", "cuarto", "carrera-desconocida"),
                 inscripcion_ficticia("primaria", "primero", codigo="12/34"), largo)
        for inscripcion in casos:
            with self.subTest(inscripcion=inscripcion), self.assertRaises(ValidationError):
                nombre_documento_estudiante(inscripcion)
