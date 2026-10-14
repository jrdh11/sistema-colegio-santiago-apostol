
from django.contrib.auth.models import AbstractUser
from django.db import models


class Usuario(AbstractUser):
    """
    Modelo de usuarios del Sistema de Gestión Escolar
    del Colegio Santiago Apóstol.

    Los roles y permisos institucionales se gestionarán
    mediante grupos y permisos de Django.
    """

    debe_cambiar_password = models.BooleanField(
        "debe cambiar la contraseña",
        default=False,
        help_text="Obliga a establecer una contraseña propia antes de acceder al sistema.",
    )


# Django descubre la evidencia de caja sin cambiar el modelo de identidad.
from .caja import HabilitacionCaja  # noqa: E402, F401
