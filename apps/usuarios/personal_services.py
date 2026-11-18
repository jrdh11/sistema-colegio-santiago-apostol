"""Escrituras atómicas; las credenciales temporales nunca se almacenan en claro."""

import secrets
from contextlib import contextmanager

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, transaction
from django.views.decorators.debug import sensitive_variables

from .caja import (
    CODIGO_PERMISO_ANULACION, DelegacionCierreCaja, HabilitacionCaja, codigos_permisos_caja,
    ultima_habilitacion_caja,
)
from .evento_permisos import CODIGOS_EVENTO, DelegacionPermisoEvento
from .personal_policy import (
    exigir_administracion_personal, exigir_delegacion_cierre,
    exigir_delegacion_evento, exigir_habilitacion_caja,
)


CAMPOS_ALTA = frozenset({"first_name", "last_name", "username", "email", "rol", "is_active"})
MAYUSCULAS_TEMPORALES = "ABCDEFGHJKMNPQRSTUVWXYZ"
MINUSCULAS_TEMPORALES = "abcdefghjkmnpqrstuvwxyz"
NUMEROS_TEMPORALES = "23456789"
CARACTERES_TEMPORALES = MAYUSCULAS_TEMPORALES + MINUSCULAS_TEMPORALES + NUMEROS_TEMPORALES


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
def _generar_password_temporal(cuenta):
    """Genera ocho caracteres seguros y compatibles con los validadores vigentes."""
    for _ in range(100):
        caracteres = [
            secrets.choice(MAYUSCULAS_TEMPORALES),
            secrets.choice(MINUSCULAS_TEMPORALES),
            secrets.choice(NUMEROS_TEMPORALES),
        ]
        caracteres.extend(secrets.choice(CARACTERES_TEMPORALES) for _ in range(5))
        secrets.SystemRandom().shuffle(caracteres)
        password = "".join(caracteres)
        try:
            validate_password(password, cuenta)
        except ValidationError:
            continue
        return password
    raise ValidationError("No se pudo generar una contraseña temporal válida. Inténtalo de nuevo.")


@sensitive_variables()
def _credencial_temporal(cuenta):
    password = _generar_password_temporal(cuenta)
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


def habilitar_caja_personal(
    *, actor, objetivo_pk, habilitada, tipo_cobro=HabilitacionCaja.TipoCobro.INSCRIPCION,
    permitir_anulaciones=None,
):
    """Concede/revoca solo una operación, preservando los permisos compartidos."""
    if not isinstance(habilitada, bool):
        raise ValidationError("La autorización de caja no es válida.")
    if permitir_anulaciones is not None and not isinstance(permitir_anulaciones, bool):
        raise ValidationError("La autorización de anulaciones no es válida.")
    if permitir_anulaciones is True and not habilitada:
        raise ValidationError("Las anulaciones requieren la habilitación de caja vigente.")
    codigos = codigos_permisos_caja(tipo_cobro)
    with _transaccion_personal():
        actor = _actor_bloqueado(actor)
        cuenta = get_user_model().objects.select_for_update().get(pk=objetivo_pk)
        exigir_habilitacion_caja(actor, cuenta)
        if habilitada and not cuenta.is_active:
            raise ValidationError("Activa la cuenta antes de habilitar una operación de caja.")
        decisiones = {
            tipo: ultima_habilitacion_caja(cuenta, tipo)
            for tipo in HabilitacionCaja.TipoCobro.values
        }
        ultima = decisiones[tipo_cobro]
        permite_anulaciones = bool(
            habilitada and (
                permitir_anulaciones if permitir_anulaciones is not None
                else ultima and ultima.habilitada and ultima.permite_anulaciones
            )
        )
        codigos_consultados = codigos | {CODIGO_PERMISO_ANULACION}
        permisos = {permiso.codename: permiso for permiso in Permission.objects.filter(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename__in=codigos_consultados,
        )}
        if len(permisos) != len(codigos_consultados):
            raise ValidationError("Los permisos de caja no están configurados. Consulta con la administración técnica.")
        ids_actuales = set(cuenta.user_permissions.values_list("pk", flat=True))
        otras_decisiones = [
            decision for tipo, decision in decisiones.items()
            if tipo != tipo_cobro and decision and decision.habilitada
        ]
        otros_codigos = frozenset().union(*(
            codigos_permisos_caja(decision.tipo_cobro) for decision in otras_decisiones
        ))
        agregar = set(codigos) if habilitada else set()
        retirar = set() if habilitada else set(codigos - otros_codigos)
        if permite_anulaciones:
            agregar.add(CODIGO_PERMISO_ANULACION)
        elif not any(decision.permite_anulaciones for decision in otras_decisiones):
            retirar.add(CODIGO_PERMISO_ANULACION)
        ids_agregar = {permisos[codigo].pk for codigo in agregar}
        ids_retirar = {permisos[codigo].pk for codigo in retirar}
        decision_igual = (
            ultima.habilitada == habilitada and ultima.permite_anulaciones == permite_anulaciones
            if ultima else not habilitada and not permite_anulaciones
        )
        if decision_igual and ids_agregar <= ids_actuales and not ids_actuales & ids_retirar:
            return cuenta, ultima
        cuenta.user_permissions.add(*ids_agregar)
        cuenta.user_permissions.remove(*ids_retirar)
        evidencia = HabilitacionCaja.objects.create(
            usuario=cuenta, autorizado_por=actor, habilitada=habilitada, tipo_cobro=tipo_cobro,
            permite_anulaciones=permite_anulaciones,
        )
        return cuenta, evidencia


def delegar_cierre_personal(*, actor, objetivo_pk, habilitada):
    if not isinstance(habilitada, bool):
        raise ValidationError("La decisión de supervisión no es válida.")
    with _transaccion_personal():
        actor = _actor_bloqueado(actor)
        cuenta = get_user_model().objects.select_for_update().filter(pk=objetivo_pk).first()
        if cuenta is None:
            raise ValidationError("La cuenta institucional no existe.")
        exigir_delegacion_cierre(actor, cuenta)
        permiso = Permission.objects.filter(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename="aprobar_cierre_caja",
        ).first()
        if permiso is None:
            raise ValidationError("El permiso de supervisión no está configurado.")
        actual = cuenta.user_permissions.filter(pk=permiso.pk).exists()
        if actual == habilitada:
            return cuenta, None
        if habilitada:
            cuenta.user_permissions.add(permiso)
        else:
            cuenta.user_permissions.remove(permiso)
        evidencia = DelegacionCierreCaja.objects.create(
            usuario=cuenta, autorizado_por=actor, habilitada=habilitada,
        )
        return cuenta, evidencia


def delegar_evento_personal(*, actor, objetivo_pk, codigo, habilitada):
    """Una autorización por operación, con comprobación de autoridad y auditoría atómicas."""
    if codigo not in CODIGOS_EVENTO or not isinstance(habilitada, bool):
        raise ValidationError("La autorización de eventos no es válida.")
    with _transaccion_personal():
        actor = _actor_bloqueado(actor)
        cuenta = get_user_model().objects.select_for_update().filter(pk=objetivo_pk).first()
        if cuenta is None:
            raise ValidationError("La cuenta institucional no existe.")
        exigir_delegacion_evento(actor, cuenta)
        permiso = Permission.objects.filter(
            content_type__app_label="usuarios", content_type__model="usuario", codename=codigo,
        ).first()
        if permiso is None:
            raise ValidationError("El permiso de eventos no está configurado.")
        # Las autorizaciones de grupo no pueden revocarse individualmente.
        if not habilitada and cuenta.groups.filter(permissions=permiso).exists():
            raise ValidationError("Este permiso proviene del grupo institucional; no puede revocarse aquí.")
        actual = cuenta.user_permissions.filter(pk=permiso.pk).exists()
        if actual == habilitada:
            return cuenta, None
        if habilitada:
            cuenta.user_permissions.add(permiso)
        else:
            cuenta.user_permissions.remove(permiso)
        evidencia = DelegacionPermisoEvento.objects.create(
            usuario=cuenta, autorizado_por=actor, codigo=codigo, habilitada=habilitada,
        )
        return cuenta, evidencia
