"""Verifica la configuración con entornos y archivos ficticios aislados."""

import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase


class VariablesEntornoTests(SimpleTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="csa-settings-test-")
        self.addCleanup(temporary.cleanup)
        self.base_dir = Path(temporary.name)
        self.settings_path = self.base_dir / "config" / "settings.py"
        self.settings_path.parent.mkdir()
        shutil.copyfile(Path(__file__).with_name("settings.py"), self.settings_path)
        self.clave_ficticia = "clave-exclusiva-de-pruebas-" + "x" * 60

    def cargar_settings(self, variables=None, contenido_env=None):
        """Carga una copia de settings sin acceder al .env ni a SQLite del proyecto."""
        if contenido_env is not None:
            (self.base_dir / ".env").write_text(contenido_env, encoding="utf-8")
        spec = importlib.util.spec_from_file_location(
            "csa_settings_prueba", self.settings_path
        )
        settings = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, variables or {}, clear=True):
            spec.loader.exec_module(settings)
        return settings

    def test_carga_el_archivo_env_local(self):
        settings = self.cargar_settings(
            contenido_env=(
                f"DJANGO_SECRET_KEY={self.clave_ficticia}\n"
                "DJANGO_DEBUG=True\n"
                "DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1\n"
            )
        )
        self.assertEqual(settings.SECRET_KEY, self.clave_ficticia)
        self.assertTrue(settings.DEBUG)
        self.assertEqual(settings.ALLOWED_HOSTS, ["localhost", "127.0.0.1"])

    def test_el_entorno_tiene_prioridad_sobre_env(self):
        settings = self.cargar_settings(
            variables={
                "DJANGO_SECRET_KEY": self.clave_ficticia,
                "DJANGO_DEBUG": "False",
                "DJANGO_ALLOWED_HOSTS": "colegio.example",
            },
            contenido_env=(
                "DJANGO_SECRET_KEY=otra-clave-ficticia-solo-pruebas\n"
                "DJANGO_DEBUG=True\n"
                "DJANGO_ALLOWED_HOSTS=localhost\n"
            ),
        )
        self.assertEqual(settings.SECRET_KEY, self.clave_ficticia)
        self.assertFalse(settings.DEBUG)
        self.assertEqual(settings.ALLOWED_HOSTS, ["colegio.example"])

    def test_los_valores_por_defecto_permiten_hosts_locales(self):
        settings = self.cargar_settings(
            variables={"DJANGO_SECRET_KEY": self.clave_ficticia}
        )
        self.assertFalse(settings.DEBUG)
        self.assertEqual(settings.ALLOWED_HOSTS, ["localhost", "127.0.0.1", "[::1]"])

    def test_rechaza_una_clave_ausente_o_vacia(self):
        for variables in ({}, {"DJANGO_SECRET_KEY": "   "}):
            with self.subTest(variables=variables):
                with self.assertRaisesMessage(ImproperlyConfigured, "DJANGO_SECRET_KEY"):
                    self.cargar_settings(variables=variables)

    def test_rechaza_el_marcador_de_env_example(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "DJANGO_SECRET_KEY"):
            self.cargar_settings(
                variables={
                    "DJANGO_SECRET_KEY": "REEMPLAZAR_CON_UNA_CLAVE_GENERADA_LOCALMENTE"
                }
            )

    def test_interpreta_booleanos_explicitos(self):
        for value, expected in (
            ("true", True),
            ("1", True),
            ("YES", True),
            (" on ", True),
            ("false", False),
            ("0", False),
            ("NO", False),
            (" off ", False),
        ):
            with self.subTest(value=value):
                settings = self.cargar_settings(
                    variables={
                        "DJANGO_SECRET_KEY": self.clave_ficticia,
                        "DJANGO_DEBUG": value,
                    }
                )
                self.assertIs(settings.DEBUG, expected)

    def test_rechaza_un_booleano_invalido(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "DJANGO_DEBUG"):
            self.cargar_settings(
                variables={
                    "DJANGO_SECRET_KEY": self.clave_ficticia,
                    "DJANGO_DEBUG": "activado",
                }
            )

    def test_normaliza_la_lista_de_hosts(self):
        for value, expected in (
            (" localhost, 127.0.0.1 , , [::1], ", ["localhost", "127.0.0.1", "[::1]"]),
            ("", []),
        ):
            with self.subTest(value=value):
                settings = self.cargar_settings(
                    variables={
                        "DJANGO_SECRET_KEY": self.clave_ficticia,
                        "DJANGO_ALLOWED_HOSTS": value,
                    }
                )
                self.assertEqual(settings.ALLOWED_HOSTS, expected)
