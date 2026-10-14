"""Escrituras atómicas; las credenciales temporales nunca se almacenan en claro."""

import secrets
from contextlib import contextmanager

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, transaction
from django.views.decorators.debug import sensitive_variables

from .caja import CODIGOS_PERMISOS_CAJA, HabilitacionCaja, ultima_habilitacion_caja
from .personal_policy import exigir_administracion_personal, exigir_habilitacion_caja


CAMPOS_ALTA = frozenset({"first_name", "last_name", "username", "email", "rol", "is_active"})


@contextmanager
def _transaccion_personal():
    try:
        with transaction.atomic():
            yield
    except OperationalError as error:
        if connection.vendor != "sqlite" or not any(
            mensaje in str(error).lower()
            for mensaje in ("database is locked", "database table is locked")
        ):
            raise
        raise ValidationError(
            "Hay otra operación en curso. Espera unos segundos y vuelve a intentarlo."
        ) from error


def _actor_bloqueado(actor):
    if not getattr(actor, "pk", None):
        raise PermissionDenied
    actual = get_user_model().objects.select_for_update().filter(pk=actor.pk).first()
    if actual is None:
        raise PermissionDenied
    return actual


@sensitive_variables()
def _credencial_temporal(cuenta):
    password = secrets.token_urlsafe(24)
    validate_password(password, cuenta)
    cuenta.set_password(password)
    cuenta.debe_cambiar_password = True
    return password


@sensitive_variables()
def crear_personal(*, actor, datos):
    """Devuelve el secreto solo al llamador para la respuesta privada inmediata."""
    if set(datos) - CAMPOS_ALTA:
        raise ValidationError("La solicitud contiene campos no permitidos.")
    try:
        with _transaccion_personal():
            actor = _actor_bloqueado(actor)
            rol = datos.get("rol")
            exigir_administracion_personal(actor, "crear", rol=rol)
            if not rol:
                raise ValidationError("Selecciona un rol institucional permitido.")
            grupo = Group.objects.select_for_update().filter(name=rol).first()
            if grupo is None:
                raise ValidationError("El rol institucional no está configurado. Consulta con la administración técnica.")
            activo = datos.get("is_active", False)
            if not isinstance(activo, bool):
                raise ValidationError("El estado de la cuenta no es válido.")
            cuenta = get_user_model()(
                first_name=" ".join(str(datos.get("first_name", "")).split()),
                last_name=" ".join(str(datos.get("last_name", "")).split()),
                username=get_user_model().normalize_username(datos.get("username", "")),
                email=datos.get("email", ""), is_active=activo, is_staff=False, is_superuser=False,
            )
            if not cuenta.first_name or not cuenta.last_name:
                raise ValidationError("Los nombres y apellidos son obligatorios.")
            password = _credencial_temporal(cuenta)
            cuenta.full_clean()
            cuenta.save()
            cuenta.groups.add(grupo)
            return cuenta, password
    except IntegrityError as error:
        raise ValidationError("Este nombre de usuario ya está registrado. Revisa los datos antes de continuar.") from error


def cambiar_estado_personal(*, actor, objetivo_pk, activo):
    if not isinstance(activo, bool):
        raise ValidationError("El estado de la cuenta no es válido.")
    with _transaccion_personal():
        actor = _actor_bloqueado(actor)
        cuenta = get_user_model().objects.select_for_update().get(pk=objetivo_pk)
        exigir_administracion_personal(actor, "estado", cuenta, activo=activo)
        cuenta.is_active = activo
        cuenta.save(update_fields=("is_active",))
        return cuenta


@sensitive_variables()
def restablecer_credenciales_personal(*, actor, objetivo_pk):
    with _transaccion_personal():
        actor = _actor_bloqueado(actor)
        cuenta = get_user_model().objects.select_for_update().get(pk=objetivo_pk)
        exigir_administracion_personal(actor, "credenciales", cuenta)
        password = _credencial_temporal(cuenta)
        cuenta.save(update_fields=("password", "debe_cambiar_password"))
        return cuenta, password


def habilitar_caja_personal(*, actor, objetivo_pk, habilitada):
    """Concede/revoca únicamente el par de caja y conserva cada decisión de Dirección."""
    if not isinstance(habilitada, bool):
        raise ValidationError("La autorización de caja no es válida.")
    with _transaccion_personal():
        actor = _actor_bloqueado(actor)
        cuenta = get_user_model().objects.select_for_update().get(pk=objetivo_pk)
        exigir_habilitacion_caja(actor, cuenta)
        if habilitada and not cuenta.is_active:
            raise ValidationError("Activa la cuenta antes de habilitar el cobro de inscripción.")
        permisos = list(Permission.objects.filter(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename__in=CODIGOS_PERMISOS_CAJA,
        ))
        if len(permisos) != len(CODIGOS_PERMISOS_CAJA):
            raise ValidationError("Los permisos de caja no están configurados. Consulta con la administración técnica.")
        ultima = ultima_habilitacion_caja(cuenta)
        ids_actuales = set(cuenta.user_permissions.values_list("pk", flat=True))
        ids_permisos = {permiso.pk for permiso in permisos}
        if habilitada and ultima and ultima.habilitada and ids_actuales == ids_permisos:
            return cuenta, ultima
        if not habilitada and not ids_actuales and (ultima is None or not ultima.habilitada):
            return cuenta, ultima
        if habilitada:
            cuenta.user_permissions.add(*permisos)
        else:
            cuenta.user_permissions.remove(*permisos)
        evidencia = HabilitacionCaja.objects.create(
            usuario=cuenta, autorizado_por=actor, habilitada=habilitada,
        )
        return cuenta, evidencia
