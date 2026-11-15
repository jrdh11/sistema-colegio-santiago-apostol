from apps.core.permissions import is_active_authenticated, has_institutional_permission
from apps.core.role_catalog import DIRECTION, SECRETARIAT, ACADEMIC_COORDINATION, TEACHER
from apps.usuarios.caja import tiene_habilitacion_caja

ROLES = (DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER)


def _permiso(actor, codigo):
    if not is_active_authenticated(actor) or actor.is_staff or actor.is_superuser:
        return False
    grupos = tuple(actor.groups.values_list("name", flat=True))
    return bool(len(grupos) == 1 and grupos[0] in ROLES
                and has_institutional_permission(actor, f"usuarios.{codigo}"))


def consultar(actor):
    """La consulta es inherente a una operación delegada; no concede otras acciones."""
    return bool(
        _permiso(actor, "consultar_eventos")
        or any(_permiso(actor, codigo) for codigo in (
            "crear_eventos", "editar_eventos", "publicar_eventos",
            "registrar_participacion_evento",
        ))
        or cobrar(actor)
    )
def crear(actor): return _permiso(actor, "crear_eventos")
def editar(actor): return _permiso(actor, "editar_eventos")
def publicar(actor): return _permiso(actor, "publicar_eventos")
def registrar_participacion(actor): return _permiso(actor, "registrar_participacion_evento")
def cobrar(actor): return _permiso(actor, "registrar_cobro_evento") and tiene_habilitacion_caja(actor, "EVENTO")


def administrar(actor):
    """Alias histórico de edición; no concede creación ni publicación."""
    return editar(actor)


def direccion(actor):
    """La aprobación de anulaciones conserva la autoridad de Dirección."""
    return bool(consultar(actor) and tuple(actor.groups.values_list("name", flat=True)) == (DIRECTION,))
