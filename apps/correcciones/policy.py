"""Autoridad institucional real y separación entre solicitar y resolver."""

from apps.core.permissions import can_authorize_correction, has_institutional_permission
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION


def puede_solicitar(actor):
    return bool(
        has_institutional_permission(actor, "usuarios.consultar_inscripciones")
        and has_institutional_permission(actor, "usuarios.solicitar_correcciones_inscripcion")
    )


def es_autoridad(actor):
    return bool(
        has_institutional_permission(actor, "usuarios.consultar_inscripciones")
        and has_institutional_permission(actor, "usuarios.autorizar_correcciones_inscripcion")
        and actor.groups.filter(name__in=(DIRECTION, ACADEMIC_COORDINATION)).exists()
    )


def puede_ver_solicitud(actor, solicitud):
    return bool(
        has_institutional_permission(actor, "usuarios.consultar_inscripciones")
        and (solicitud.solicitante_id == actor.pk or es_autoridad(actor))
    )


def puede_resolver(actor, solicitud):
    return bool(
        es_autoridad(actor)
        and can_authorize_correction(actor, solicitud.solicitante)
        and (not solicitud.requiere_direccion or actor.groups.filter(name=DIRECTION).exists())
    )
