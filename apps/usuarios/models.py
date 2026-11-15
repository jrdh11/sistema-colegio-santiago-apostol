
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.conf import settings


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


class CuentaEstudiante(models.Model):
    """Vínculo estable entre una identidad académica y una cuenta de acceso."""

    estudiante = models.OneToOneField("estudiantes.Estudiante", on_delete=models.PROTECT, related_name="cuenta_acceso")
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="perfil_estudiante")
    creada_en = models.DateTimeField(auto_now_add=True)


class CuentaEncargado(models.Model):
    """Un usuario puede ser también docente; el vínculo requiere identidad verificada."""

    encargado = models.OneToOneField("estudiantes.Encargado", on_delete=models.PROTECT, related_name="cuenta_acceso")
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="perfil_encargado")
    vinculada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cuentas_familiares_vinculadas")
    creada_en = models.DateTimeField(auto_now_add=True)


class ConfirmacionNombreEncargado(models.Model):
    """Evidencia inmutable de la separación autorizada del nombre histórico."""

    encargado = models.ForeignKey("estudiantes.Encargado", on_delete=models.PROTECT, related_name="confirmaciones_nombre")
    nombres = models.CharField(max_length=120)
    primer_apellido = models.CharField(max_length=120)
    segundo_apellido = models.CharField(max_length=120, blank=True)
    nombre_historico = models.CharField(max_length=241)
    confirmado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    confirmado_en = models.DateTimeField(auto_now_add=True)


class ReasignacionCuentaEncargado(models.Model):
    """Conserva la cuenta familiar retirada al unificar con una cuenta docente."""

    encargado = models.ForeignKey("estudiantes.Encargado", on_delete=models.PROTECT)
    usuario_anterior = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reemplazos_familiares")
    usuario_docente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="vinculaciones_docentes")
    confirmado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reasignaciones_familiares_confirmadas")
    confirmado_en = models.DateTimeField(auto_now_add=True)


# Django descubre la evidencia de caja sin cambiar el modelo de identidad.
from .caja import DelegacionCierreCaja, HabilitacionCaja  # noqa: E402, F401
from .evento_permisos import DelegacionPermisoEvento  # noqa: E402, F401
