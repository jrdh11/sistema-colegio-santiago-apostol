"""Las rutas operativas retiradas no pueden afectar solicitudes históricas."""

import uuid

from django.test import SimpleTestCase
from django.urls import resolve, Resolver404, reverse


class RutasParcialidadesRetiradasTests(SimpleTestCase):
    def test_rutas_antiguas_no_resuelven(self):
        identificador = uuid.uuid4()
        rutas = (
            "/pagos/parcialidades/",
            f"/pagos/parcialidades/{identificador}/",
            f"/pagos/parcialidades/{identificador}/aprobar/",
            f"/pagos/parcialidades/{identificador}/rechazar/",
            f"/pagos/parcialidades/{identificador}/cobro/",
            "/pagos/mensualidad/1/parcial/",
        )
        for ruta in rutas:
            with self.subTest(ruta=ruta), self.assertRaises(Resolver404):
                resolve(ruta)
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.get(ruta).status_code, 404)
                self.assertEqual(self.client.post(ruta, {}).status_code, 404)

    def test_consultas_historicas_y_becas_siguen_resolviendo(self):
        self.assertEqual(resolve(reverse("pagos:mensualidad_historial", args=[1])).url_name, "mensualidad_historial")
        self.assertEqual(resolve(reverse("pagos:becas_panel", args=[1])).url_name, "becas_panel")
        self.assertEqual(resolve(reverse("pagos:beca_solicitar", args=[1])).url_name, "beca_solicitar")
        self.assertEqual(resolve(reverse("pagos:beca_externa_clasificar", args=[1])).url_name, "beca_externa_clasificar")
