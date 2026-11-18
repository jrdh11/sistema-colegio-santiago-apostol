"""Ajustes exclusivos del VPS; no carga el .env de desarrollo."""

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403,F401


def _required(name):
    value = os.environ.get(name, "").strip()
    if not value or value.startswith("REEMPLAZAR_"):
        raise ImproperlyConfigured(f"Configura {name} en el entorno de producción.")
    return value


def _absolute_directory(name):
    path = Path(_required(name))
    if not path.is_absolute():
        raise ImproperlyConfigured(f"{name} debe ser una ruta absoluta.")
    resolved = path.resolve(strict=False)
    if resolved == Path(resolved.anchor):
        raise ImproperlyConfigured(f"{name} no puede ser la raíz del sistema de archivos.")
    return resolved


if DEBUG:  # noqa: F405
    raise ImproperlyConfigured("DJANGO_DEBUG debe ser False en producción.")
DEBUG = False

if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith("django-insecure-"):  # noqa: F405
    raise ImproperlyConfigured("DJANGO_PROD_SECRET_KEY debe ser larga y aleatoria.")
if SECRET_KEY == os.environ.get("DJANGO_SECRET_KEY", "").strip():  # noqa: F405
    raise ImproperlyConfigured("DJANGO_PROD_SECRET_KEY debe ser distinta de la clave de desarrollo.")

_hosts_raw = _required("DJANGO_ALLOWED_HOSTS")
ALLOWED_HOSTS = [host.strip().lower() for host in _hosts_raw.split(",")]
_host_pattern = re.compile(r"(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\Z")
if (
    "sistema.cosanta.edu.gt" not in ALLOWED_HOSTS
    or len(set(ALLOWED_HOSTS)) != len(ALLOWED_HOSTS)
    or any(not _host_pattern.fullmatch(host) for host in ALLOWED_HOSTS)
):
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS requiere dominios explícitos e incluye sistema.cosanta.edu.gt.")

CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in _required("DJANGO_CSRF_TRUSTED_ORIGINS").split(",")]
for origin in CSRF_TRUSTED_ORIGINS:
    parsed = urlsplit(origin)
    try:
        valid = (
            parsed.scheme == "https" and parsed.hostname in ALLOWED_HOSTS
            and parsed.port is None and not parsed.path and not parsed.query and not parsed.fragment
            and parsed.netloc == parsed.hostname
        )
    except ValueError:
        valid = False
    if not valid:
        raise ImproperlyConfigured("DJANGO_CSRF_TRUSTED_ORIGINS solo admite HTTPS de dominios autorizados.")
if "https://sistema.cosanta.edu.gt" not in CSRF_TRUSTED_ORIGINS:
    raise ImproperlyConfigured("DJANGO_CSRF_TRUSTED_ORIGINS debe incluir el subdominio institucional.")

_db_port = _required("CSA_DB_PORT")
if not _db_port.isascii() or not _db_port.isdecimal() or not 1 <= int(_db_port) <= 65535:
    raise ImproperlyConfigured("CSA_DB_PORT debe ser un puerto válido.")
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _required("CSA_DB_NAME"),
        "USER": _required("CSA_DB_USER"),
        "PASSWORD": _required("CSA_DB_PASSWORD"),
        "HOST": _required("CSA_DB_HOST"),
        "PORT": int(_db_port),
        "CONN_MAX_AGE": 0,
    }
}

STATIC_URL = "/static/"
STATIC_ROOT = _absolute_directory("CSA_STATIC_ROOT")
MEDIA_ROOT = _absolute_directory("CSA_PRIVATE_MEDIA_ROOT")
if STATIC_ROOT == MEDIA_ROOT or STATIC_ROOT.is_relative_to(MEDIA_ROOT) or MEDIA_ROOT.is_relative_to(STATIC_ROOT):
    raise ImproperlyConfigured("STATIC_ROOT y MEDIA_ROOT deben estar separados.")
if STATIC_ROOT == BASE_DIR / "static" or STATIC_ROOT.is_relative_to(BASE_DIR / "static"):  # noqa: F405
    raise ImproperlyConfigured("CSA_STATIC_ROOT debe estar fuera de static/.")
if MEDIA_ROOT.is_relative_to(BASE_DIR):  # noqa: F405
    raise ImproperlyConfigured("CSA_PRIVATE_MEDIA_ROOT debe quedar fuera del código y de static/.")

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
SECURE_SSL_REDIRECT = True
# Solo con Caddy local que sobrescribe este encabezado y Gunicorn inaccesible desde Internet.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = False

_hsts = os.environ.get("CSA_HSTS_SECONDS", "300").strip()
if not _hsts.isascii() or not _hsts.isdecimal() or not 0 <= int(_hsts) <= 31536000:
    raise ImproperlyConfigured("CSA_HSTS_SECONDS debe estar entre 0 y 31536000.")
SECURE_HSTS_SECONDS = int(_hsts)
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False

# Journald recibe solo nivel y clase de incidente; nunca rutas, parámetros ni excepciones.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": True,
    "filters": {"privacidad": {"()": "config.logging.PrivacidadProduccionFilter"}},
    "formatters": {"breve": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {
        "stderr": {
            "class": "logging.StreamHandler", "level": "WARNING",
            "filters": ["privacidad"], "formatter": "breve",
        },
    },
    "root": {"handlers": ["stderr"], "level": "WARNING"},
    "loggers": {
        "django.request": {"handlers": ["stderr"], "level": "WARNING", "propagate": False},
        "django.security": {"handlers": ["stderr"], "level": "WARNING", "propagate": False},
    },
}
