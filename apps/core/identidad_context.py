"""Identidad disponible en login, navegación y documentos de todos los módulos."""

from .identidad_policy import puede_configurar_identidad
from .identidad_services import obtener_identidad


def identidad_institucional(request):
    return {
        "identidad": obtener_identidad(),
        "puede_configurar_identidad": puede_configurar_identidad(getattr(request, "user", None)),
    }
