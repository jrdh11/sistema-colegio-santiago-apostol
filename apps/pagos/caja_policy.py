"""La Caja General combina personal habilitado con autoridad real de Dirección."""

from apps.core.permissions import has_institutional_permission, is_active_authenticated

from .policy import puede_registrar_cobro, puede_registrar_mensualidad
from .evento_policy import cobrar as puede_cobrar_evento


def es_direccion_caja(actor):
    return has_institutional_permission(actor, "usuarios.consultar_caja_general")


def puede_abrir_caja(actor):
    return bool(is_active_authenticated(actor) and (
        puede_registrar_cobro(actor) or puede_registrar_mensualidad(actor) or puede_cobrar_evento(actor)
    ))


def puede_consultar_caja(actor):
    return bool(es_direccion_caja(actor) or puede_abrir_caja(actor) or puede_aprobar_cierre(actor))


def puede_arqueo(actor):
    return puede_abrir_caja(actor)


def puede_aprobar_cierre(actor):
    if not is_active_authenticated(actor) or actor.is_staff or actor.is_superuser:
        return False
    from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
    grupos = tuple(actor.groups.values_list("name", flat=True))
    return bool(
        len(grupos) == 1 and grupos[0] in (DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER)
        and has_institutional_permission(actor, "usuarios.aprobar_cierre_caja")
    )


def puede_cerrar_caja(actor):
    return puede_abrir_caja(actor)
