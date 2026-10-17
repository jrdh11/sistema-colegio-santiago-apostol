"""Avisos de presentación: no autorizan cobros ni sustituyen sus servicios."""

from django.utils import timezone

from apps.core.role_catalog import SECRETARIAT

from .caja_models import JornadaCaja
from .caja_policy import es_direccion_caja, puede_consultar_caja
from .policy import puede_registrar_cobro, puede_registrar_mensualidad


def contexto_operativo_cobros(actor):
    inscripcion = puede_registrar_cobro(actor)
    mensualidad = puede_registrar_mensualidad(actor)
    caja_abierta = bool(
        (inscripcion or mensualidad)
        and JornadaCaja.objects.filter(
            caja_id=1, caja__activa=True, estado=JornadaCaja.Estado.ABIERTA,
            fecha_operativa=timezone.localdate(),
        ).exists()
    )
    if es_direccion_caja(actor):
        orientacion = "Habilita a personal de Secretaría desde Administración de usuarios."
    elif actor.groups.filter(name=SECRETARIAT).exists():
        orientacion = "Solicita a Dirección la habilitación de Caja."
    else:
        orientacion = "Los cobros requieren personal de Secretaría habilitado por Dirección."

    def aviso(autorizado):
        if not autorizado:
            return "Tu cuenta no está autorizada para recibir cobros."
        if not caja_abierta:
            return "Se requiere una caja abierta para registrar pagos."
        return ""

    return {
        "aviso_cobro_inscripcion": aviso(inscripcion),
        "aviso_cobro_mensualidad": aviso(mensualidad),
        "cuenta_autorizada_mensualidad": mensualidad,
        "orientacion_habilitacion_caja": orientacion,
        "puede_consultar_estado_caja": puede_consultar_caja(actor),
    }
