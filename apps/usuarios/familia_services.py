"""Cuentas de personas vinculadas a expedientes; secretos solo en memoria del POST."""

import re
import unicodedata

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.views.decorators.debug import sensitive_variables

from apps.core.permissions import has_institutional_permission
from apps.core.role_catalog import ROLE_PERMISSIONS, TEACHER
from apps.estudiantes.models import Encargado

from .models import CuentaEncargado, CuentaEstudiante, ConfirmacionNombreEncargado, ReasignacionCuentaEncargado
from .personal_services import _credencial_temporal


def _slug(valor):
    plano = unicodedata.normalize("NFKD", valor.casefold())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in plano if not unicodedata.combining(c)))


def base_usuario(nombres, primer_apellido):
    inicial = _slug(nombres.split()[0])[:1] if nombres.strip() else ""
    apellido = _slug(primer_apellido)
    if not inicial or not apellido:
        raise ValidationError("Confirma los nombres y el primer apellido antes de crear la cuenta.")
    return (inicial + apellido)[:130]


@sensitive_variables()
def _crear_cuenta(nombres, primer_apellido, apellidos):
    Usuario = get_user_model()
    base = base_usuario(nombres, primer_apellido)
    # El mutex institucional serializa las inscripciones. La restricción UNIQUE
    # del modelo de usuario protege también frente a otros creadores de cuentas.
    for numero in range(10000):
        sufijo = str(numero) if numero else ""
        username = base[:150 - len(sufijo)] + sufijo
        if Usuario.objects.filter(username=username).exists():
            continue
        cuenta = Usuario(username=username, first_name=nombres[:150],
                         last_name=apellidos[:150], is_active=True,
                         is_staff=False, is_superuser=False)
        secreto = _credencial_temporal(cuenta)
        cuenta.full_clean()
        try:
            # Nested savepoint keeps a concurrent UNIQUE failure recoverable.
            with transaction.atomic():
                cuenta.save()
            return cuenta, secreto
        except IntegrityError:
            continue
    raise ValidationError("No se pudo asignar un nombre de usuario único.")


@sensitive_variables()
def cuentas_de_inscripcion(*, inscripcion, actor):
    """Invocar dentro del cobro atómico, después de validar todos sus movimientos."""
    if not transaction.get_connection().in_atomic_block:
        raise ValidationError("La creación de cuentas requiere la transacción de inscripción.")
    estudiante = inscripcion.estudiante
    relacion = estudiante.encargado_principal
    if relacion is None:
        raise ValidationError("El estudiante necesita un encargado principal.")
    encargado = relacion.encargado
    entrega = {"estudiante": None, "encargado": None}
    if not CuentaEstudiante.objects.filter(estudiante=estudiante).exists():
        if not estudiante.primer_apellido or estudiante.apellidos_pendientes_revision:
            raise ValidationError("Confirma el primer apellido del expediente histórico antes de inscribirlo de nuevo.")
        cuenta, clave = _crear_cuenta(estudiante.nombres, estudiante.primer_apellido, estudiante.apellidos)
        CuentaEstudiante.objects.create(estudiante=estudiante, usuario=cuenta)
        entrega["estudiante"] = {"usuario": cuenta.username, "clave": clave}
    if not CuentaEncargado.objects.filter(encargado=encargado).exists():
        if not encargado.nombres or not encargado.primer_apellido:
            raise ValidationError("Confirma los nombres y apellidos del encargado registrado mediante la autoridad académica antes de inscribir.")
        cuenta, clave = _crear_cuenta(encargado.nombres, encargado.primer_apellido,
                                      encargado.apellidos or f"{encargado.primer_apellido} {encargado.segundo_apellido}".strip())
        CuentaEncargado.objects.create(encargado=encargado, usuario=cuenta, vinculada_por=actor)
        entrega["encargado"] = {"usuario": cuenta.username, "clave": clave}
    else:
        cuenta = CuentaEncargado.objects.select_related("usuario").get(encargado=encargado).usuario
        entrega["encargado"] = {"usuario": cuenta.username, "clave": None}
    return entrega


def confirmar_nombre_historico(*, actor, encargado, nombres, primer_apellido, segundo_apellido=""):
    if not has_institutional_permission(actor, "usuarios.autorizar_correcciones_inscripcion"):
        raise PermissionDenied
    nombres = " ".join(nombres.split())
    primero = " ".join(primer_apellido.split())
    segundo = " ".join(segundo_apellido.split())
    if not nombres or not primero:
        raise ValidationError("Confirma los nombres y el primer apellido de la persona.")
    if any(len(v) > 120 for v in (nombres, primero, segundo)):
        raise ValidationError("Un componente del nombre supera el límite permitido.")
    with transaction.atomic():
        encargado = Encargado.objects.select_for_update().get(pk=encargado.pk)
        if CuentaEncargado.objects.filter(encargado=encargado).exists():
            raise ValidationError("La cuenta familiar ya está vinculada. Utiliza el procedimiento de corrección autorizado.")
        Encargado.objects.filter(pk=encargado.pk).update(
            nombres=nombres, primer_apellido=primero, segundo_apellido=segundo,
            apellidos=f"{primero} {segundo}".strip(),
        )
        ConfirmacionNombreEncargado.objects.create(encargado=encargado, nombres=nombres,
            primer_apellido=primero, segundo_apellido=segundo,
            nombre_historico=encargado.nombre_completo, confirmado_por=actor)
        return encargado


def vincular_docente_encargado(*, actor, encargado, docente):
    """Vinculación explícita; nunca usa nombre, teléfono o apellidos para inferir identidad."""
    if not has_institutional_permission(actor, "usuarios.autorizar_correcciones_inscripcion"):
        raise PermissionDenied
    if (not docente.is_active or docente.is_staff or docente.is_superuser
            or not docente.groups.filter(name=TEACHER).exists()
            or docente.groups.filter(name__in=set(ROLE_PERMISSIONS) - {TEACHER}).exists()
            or CuentaEstudiante.objects.filter(usuario=docente).exists()):
        raise ValidationError("Selecciona una cuenta docente ordinaria activa.")
    with transaction.atomic():
        perfil = CuentaEncargado.objects.select_for_update().filter(encargado=encargado).first()
        if perfil and perfil.usuario_id == docente.pk:
            return perfil
        if CuentaEncargado.objects.filter(usuario=docente).exists():
            raise ValidationError("La cuenta docente ya tiene una identidad familiar vinculada.")
        if perfil is None:
            return CuentaEncargado.objects.create(encargado=encargado, usuario=docente, vinculada_por=actor)
        anterior = get_user_model().objects.select_for_update().get(pk=perfil.usuario_id)
        if anterior.groups.exists() or anterior.is_staff or anterior.is_superuser:
            raise ValidationError("La cuenta anterior tiene otro rol; requiere revisión administrativa.")
        anterior.is_active = False
        anterior.set_unusable_password()
        anterior.save(update_fields=("is_active", "password"))
        perfil.usuario = docente
        perfil.vinculada_por = actor
        perfil.save(update_fields=("usuario", "vinculada_por"))
        ReasignacionCuentaEncargado.objects.create(encargado=encargado,
            usuario_anterior=anterior, usuario_docente=docente, confirmado_por=actor)
        return perfil
