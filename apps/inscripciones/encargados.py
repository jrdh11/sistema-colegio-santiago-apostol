"""Selección autorizada de contactos existentes, sin editar datos compartidos."""

import hashlib
import json

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError

from apps.core.permissions import has_institutional_permission
from apps.estudiantes.models import Encargado


CAMPOS = ("nombre_completo", "nombres", "apellidos", "primer_apellido", "segundo_apellido", "telefono", "telefono_alternativo")
SALT = "inscripciones.encargado.seleccion.v1"


def autorizar_encargados(actor):
    actual = get_user_model().objects.filter(pk=getattr(actor, "pk", None)).first()
    if actual is None or not all(has_institutional_permission(actual, permiso) for permiso in (
        "usuarios.consultar_inscripciones", "usuarios.registrar_preinscripciones",
    )) or actual.is_superuser or actual.is_staff:
        raise PermissionDenied
    return actual


def puede_reutilizar_encargados(actor):
    try:
        autorizar_encargados(actor)
    except PermissionDenied:
        return False
    return True


def encargados_disponibles():
    # Solo contactos de expedientes institucionales; no contactos huérfanos.
    return Encargado.objects.filter(estudiantes__estudiante__inscripciones__isnull=False).distinct()


def _huella(encargado):
    return hashlib.sha256(json.dumps([getattr(encargado, c) for c in CAMPOS], ensure_ascii=False).encode()).hexdigest()


def seleccion_encargado(actor, encargado, token_registro):
    return signing.dumps({"actor": actor.pk, "encargado": encargado.pk,
                          "registro": str(token_registro), "huella": _huella(encargado)}, salt=SALT)


def validar_encargado(*, actor, seleccion, token_registro, datos):
    autorizar_encargados(actor)
    try:
        firmado = signing.loads(seleccion, salt=SALT, max_age=7200)
        if firmado["actor"] != actor.pk or firmado["registro"] != str(token_registro):
            raise ValueError
        encargado = encargados_disponibles().get(pk=firmado["encargado"])
        if firmado["huella"] != _huella(encargado):
            raise ValueError
    except (signing.BadSignature, KeyError, ValueError, TypeError, Encargado.DoesNotExist) as error:
        raise ValidationError({"encargado_seleccion": "Busca y selecciona nuevamente al encargado; la selección no es válida o sus datos cambiaron."}) from error
    campos = ("telefono", "telefono_alternativo")
    if any(" ".join(str(datos.get("encargado_" + c, "")).split()) != " ".join(getattr(encargado, c).split()) for c in campos) or (
        " ".join(str(datos.get("encargado_nombres", "")).split()) != (encargado.nombres or encargado.nombre_completo)
    ):
        raise ValidationError({"encargado_seleccion": "Los datos del encargado seleccionado son compartidos. Utiliza el procedimiento de corrección autorizado; no se modifican desde esta inscripción."})
    return encargado
