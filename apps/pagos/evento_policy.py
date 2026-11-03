from apps.core.permissions import is_active_authenticated, has_institutional_permission
from apps.core.role_catalog import DIRECTION, SECRETARIAT, ACADEMIC_COORDINATION
from apps.usuarios.caja import tiene_habilitacion_caja

def rol(actor,roles):
    return bool(is_active_authenticated(actor) and not actor.is_staff and not actor.is_superuser and set(actor.groups.values_list("name",flat=True)) in [{r} for r in roles] and has_institutional_permission(actor,"usuarios.consultar_inscripciones"))
def consultar(actor): return rol(actor,(DIRECTION,SECRETARIAT,ACADEMIC_COORDINATION))
def administrar(actor): return rol(actor,(ACADEMIC_COORDINATION,))
def direccion(actor): return rol(actor,(DIRECTION,))
def cobrar(actor): return rol(actor,(SECRETARIAT,)) and tiene_habilitacion_caja(actor,"EVENTO")
