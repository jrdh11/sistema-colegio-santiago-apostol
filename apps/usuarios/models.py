
from django.contrib.auth.models import AbstractUser


class Usuario(AbstractUser):
    """
    Modelo de usuarios del Sistema de Gestión Escolar
    del Colegio Santiago Apóstol.

    Los roles y permisos institucionales se gestionarán
    mediante grupos y permisos de Django.
    """

    pass
