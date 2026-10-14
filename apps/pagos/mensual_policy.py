"""Lectura, caja y autoridad real se comprueban también en cada servicio."""

from apps.core.permissions import has_institutional_permission

from .policy import puede_registrar_mensualidad


def puede_consultar_mensualidades(actor):
    return bool(
        has_institutional_permission(actor, "usuarios.consultar_inscripciones")
        and has_institutional_permission(actor, "usuarios.consultar_pagos")
    )


def puede_autorizar_parcialidad(actor):
    # La definición central exige Dirección y una asignación real del permiso;
    # el bypass nativo de un superusuario técnico no constituye autoridad.
    return bool(
        puede_consultar_mensualidades(actor)
        and has_institutional_permission(actor, "usuarios.aprobar_mensualidad_parcial")
    )


def puede_generar_mensualidades(actor):
    return bool(
        puede_consultar_mensualidades(actor)
        and (puede_registrar_mensualidad(actor) or puede_autorizar_parcialidad(actor))
    )


def puede_ver_solicitud(actor, solicitud):
    return bool(
        puede_consultar_mensualidades(actor)
        and (puede_autorizar_parcialidad(actor) or solicitud.solicitante_id == actor.pk)
    )
