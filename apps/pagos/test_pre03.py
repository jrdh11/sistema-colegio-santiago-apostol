"""Regresión del agrupamiento visual, sin modificar operaciones financieras."""

from decimal import Decimal

from django.test import SimpleTestCase

from .recepcion_presentacion import conceptos_mensuales


class ComprobanteMediaCartaTests(SimpleTestCase):
    def test_agrupa_solo_meses_compatibles_y_muestra_huecos(self):
        nombres = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre")

        def detalle(meses, *, descuento="0.00", mora="0.00", recibido="165.00"):
            return {"mensualidades": [{"mes": numero, "nombre": nombres[numero - 1],
                "tarifa": "165.00", "descuento": descuento, "principal": "165.00",
                "mora": mora, "recibido": recibido} for numero in meses]}

        for cantidad in (1, 2, 5, 10):
            grupos = conceptos_mensuales(detalle(range(1, cantidad + 1)))
            self.assertEqual(len(grupos), 1)
            self.assertEqual(grupos[0]["total"], Decimal(165 * cantidad))
            self.assertEqual(grupos[0]["periodo"], "Enero" if cantidad == 1 else f"Enero–{nombres[cantidad - 1]}")
        self.assertEqual(conceptos_mensuales(detalle((1, 3, 5)))[0]["periodo"], "Enero, Marzo, Mayo")
        mixtas = detalle((1, 2))["mensualidades"] + detalle((3,), descuento="25.00", recibido="140.00")["mensualidades"]
        grupos = conceptos_mensuales({"mensualidades": mixtas})
        self.assertEqual([g["total"] for g in grupos], [Decimal("330.00"), Decimal("140.00")])
