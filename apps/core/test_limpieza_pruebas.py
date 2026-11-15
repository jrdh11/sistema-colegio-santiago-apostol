"""Guardas del procedimiento excepcional, sin conexión a csa_test."""

from django.core.management.base import CommandError
from django.test import SimpleTestCase

from .management.commands.limpiar_datos_prueba import (
    MODELOS_CONSERVADOS, modelos_operativos, ordenar_tablas, verificar_destino,
)


class LimpiezaPruebasTests(SimpleTestCase):
    def test_catalogo_no_incluye_usuarios_ni_configuracion(self):
        modelos = modelos_operativos()
        self.assertEqual(len(modelos), 55)
        self.assertFalse(set(modelos) & MODELOS_CONSERVADOS)
        self.assertIn("pagos.MovimientoCaja", modelos)
        self.assertIn("usuarios.CuentaEstudiante", modelos)
        self.assertNotIn("pagos.CajaInstitucional", modelos)
        self.assertNotIn("academico.TarifaAcademica", modelos)

    def test_rechaza_sqlite_antes_de_abrir_una_conexion(self):
        with self.assertRaisesMessage(CommandError, "solo admite PostgreSQL csa_test"):
            verificar_destino()

    def test_dependencias_no_diferibles_y_tablas_conservadas(self):
        relaciones = [("hija", "padre", False), ("ciclo_a", "ciclo_b", True), ("ciclo_b", "ciclo_a", True)]
        orden = ordenar_tablas({"padre", "hija", "ciclo_a", "ciclo_b"}, relaciones)
        self.assertLess(orden.index("hija"), orden.index("padre"))
        with self.assertRaisesMessage(CommandError, "tabla conservada"):
            ordenar_tablas({"padre"}, [("configuracion", "padre", True)])
        with self.assertRaisesMessage(CommandError, "tabla conservada"):
            ordenar_tablas({"padre"}, [("otro_esquema.auditoria", "padre", True)])
