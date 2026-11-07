"""Configuración del VPS verificada sin conectarse a bases institucionales."""

import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from django.test import SimpleTestCase

from config.logging import PrivacidadProduccionFilter


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = (
    "import json; import config.settings_production as s; "
    "print(json.dumps({'debug':s.DEBUG,'key':s.SECRET_KEY,'db':s.DATABASES['default']['ENGINE'],"
    "'hosts':s.ALLOWED_HOSTS,'csrf':s.CSRF_TRUSTED_ORIGINS,'static':str(s.STATIC_ROOT),"
    "'media':str(s.MEDIA_ROOT),'cookies':[s.SESSION_COOKIE_SECURE,s.CSRF_COOKIE_SECURE],"
    "'proxy':s.SECURE_PROXY_SSL_HEADER,'hsts':s.SECURE_HSTS_SECONDS}))"
)


class ProduccionSettingsTests(SimpleTestCase):
    def entorno(self, temporal):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("DJANGO_", "CSA_"))}
        env.update({
            "DJANGO_SETTINGS_MODULE": "config.settings_production",
            "DJANGO_PROD_SECRET_KEY": "QA-exclusiva-0123456789-abcdefghijklmnopqrstuvwxyz-ABCDEF",
            "DJANGO_DEBUG": "False",
            "DJANGO_ALLOWED_HOSTS": "sistema.cosanta.edu.gt",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://sistema.cosanta.edu.gt",
            "CSA_DB_NAME": "csa_pruebas", "CSA_DB_USER": "csa_pruebas",
            "CSA_DB_PASSWORD": "clave_ficticia", "CSA_DB_HOST": "127.0.0.1",
            "CSA_DB_PORT": "5432", "CSA_STATIC_ROOT": str(Path(temporal) / "publico"),
            "CSA_PRIVATE_MEDIA_ROOT": str(Path(temporal) / "privado"),
        })
        return env

    def cargar(self, env):
        return subprocess.run(
            [sys.executable, "-c", SCRIPT], cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=15, check=False,
        )

    def test_configuracion_segura_y_redaccion_de_logs(self):
        with tempfile.TemporaryDirectory(prefix="csa-prod-config-") as temporal:
            env = self.entorno(temporal)
            env["DJANGO_SECRET_KEY"] = "clave-distinta-de-desarrollo"
            result = self.cargar(env)
            self.assertEqual(result.returncode, 0, result.stderr)
            config = json.loads(result.stdout)
            self.assertFalse(config["debug"])
            self.assertEqual(config["key"], env["DJANGO_PROD_SECRET_KEY"])
            self.assertEqual(config["db"], "django.db.backends.postgresql")
            self.assertEqual(config["hosts"], ["sistema.cosanta.edu.gt"])
            self.assertEqual(config["csrf"], ["https://sistema.cosanta.edu.gt"])
            self.assertEqual(config["cookies"], [True, True])
            self.assertEqual(config["proxy"], ["HTTP_X_FORWARDED_PROTO", "https"])
            self.assertEqual(config["hsts"], 300)
            self.assertNotEqual(config["static"], config["media"])
        record = logging.LogRecord("django.request", logging.ERROR, "/privado", 1,
                                   "ruta /estudiantes/123/foto/?q=secreto", (), None)
        record.status_code = 500
        PrivacidadProduccionFilter().filter(record)
        self.assertEqual(record.getMessage(), "Incidente HTTP 500")
        self.assertIsNone(record.exc_info)

    def test_rechaza_claves_dominios_origenes_y_rutas_invalidas(self):
        with tempfile.TemporaryDirectory(prefix="csa-prod-rechazos-") as temporal:
            base = self.entorno(temporal)
            cases = (
                ({"DJANGO_PROD_SECRET_KEY": "REEMPLAZAR_CLAVE"}, "DJANGO_PROD_SECRET_KEY"),
                ({"DJANGO_PROD_SECRET_KEY": base["DJANGO_PROD_SECRET_KEY"],
                  "DJANGO_SECRET_KEY": base["DJANGO_PROD_SECRET_KEY"]}, "DJANGO_PROD_SECRET_KEY"),
                ({"DJANGO_DEBUG": "True"}, "DJANGO_DEBUG"),
                ({"DJANGO_ALLOWED_HOSTS": "*.cosanta.edu.gt"}, "DJANGO_ALLOWED_HOSTS"),
                ({"DJANGO_CSRF_TRUSTED_ORIGINS": "http://sistema.cosanta.edu.gt"}, "DJANGO_CSRF_TRUSTED_ORIGINS"),
                ({"CSA_DB_PASSWORD": "REEMPLAZAR_CLAVE"}, "CSA_DB_PASSWORD"),
                ({"CSA_DB_PORT": "99999"}, "CSA_DB_PORT"),
                ({"CSA_PRIVATE_MEDIA_ROOT": str(ROOT / "media")}, "CSA_PRIVATE_MEDIA_ROOT"),
                ({"CSA_PRIVATE_MEDIA_ROOT": Path(temporal).anchor}, "CSA_PRIVATE_MEDIA_ROOT"),
            )
            for changes, name in cases:
                with self.subTest(name=name, changes=changes):
                    result = self.cargar({**base, **changes})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(name, result.stderr)
