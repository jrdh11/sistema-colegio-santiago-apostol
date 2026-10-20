"""Custodia física separada de los permisos para aprobar cierres o cobrar."""

from .caja_policy import es_direccion_caja, puede_arqueo, puede_consultar_caja
from .policy import puede_registrar_cobro, puede_registrar_mensualidad


def puede_control_caja(actor):
    return bool(es_direccion_caja(actor) or puede_arqueo(actor))


def puede_operar_custodia(actor):
    return bool(puede_registrar_cobro(actor) or puede_registrar_mensualidad(actor))


def puede_inicializar_custodia(actor):
    return es_direccion_caja(actor)


def puede_cancelar_entrega(actor, operacion):
    return bool(es_direccion_caja(actor) or (
        puede_operar_custodia(actor) and operacion.iniciado_por_id == actor.pk
    ))


def puede_ver_operacion(actor, operacion):
    return bool(puede_consultar_caja(actor) and (
        es_direccion_caja(actor) or actor.pk in (operacion.iniciado_por_id, operacion.receptor_id)
    ))
