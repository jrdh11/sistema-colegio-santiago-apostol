"""Vista y guardado conjunto de autorizaciones personales, sin cambiar la matriz de roles."""

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.core.role_catalog import DIRECTION, PERMISSION_DEFINITIONS, TEACHER
from apps.core.teacher_access import can_delegate_teacher_access
from apps.pagos import evento_policy
from apps.pagos.caja_policy import puede_aprobar_cierre
from apps.pagos.policy import puede_solicitar_parcialidad

from .caja import (
    HabilitacionCaja, codigos_permisos_caja, tiene_habilitacion_anulacion,
    tiene_habilitacion_caja,
)
from .evento_permisos import CODIGOS_EVENTO
from .personal_policy import (
    autoridad_personal, exigir_administracion_personal, puede_delegar_cierre,
    puede_delegar_evento, puede_habilitar_caja, rol_personal,
)
from .personal_services import (
    delegar_cierre_personal, delegar_evento_personal, habilitar_caja_personal,
)


SALT = "usuarios.permisos-unificados"
MODULOS = {
    "inscripciones": "Inscripciones y expedientes",
    "pagos": "Permisos de cuotas extraordinarias y pagos",
    "caja": "Caja General",
    "documentacion": "Documentación",
    "identidad": "Identidad institucional",
    "usuarios": "Usuarios",
}
TIPOS_CAJA = (
    ("INSCRIPCION", "Puede cobrar inscripciones"),
    ("MENSUALIDAD", "Puede cobrar mensualidades"),
    ("EVENTO", "Puede cobrar cuotas extraordinarias"),
)


def administrador_tecnico(actor):
    return bool(is_active_authenticated(actor) and actor.is_staff and actor.is_superuser)


def exigir_consulta_permisos(actor, cuenta):
    if administrador_tecnico(actor):
        return
    exigir_administracion_personal(actor, "consultar", cuenta)


def _grupo_permisos(cuenta):
    return set(Permission.objects.filter(group__user=cuenta,
        content_type__app_label="usuarios", content_type__model="usuario",
    ).values_list("codename", flat=True))


def _estado_permiso(cuenta, codigo):
    if cuenta.is_staff or cuenta.is_superuser:
        return False
    if codigo == "aprobar_cierre_caja":
        return puede_aprobar_cierre(cuenta)
    if codigo == "consultar_eventos":
        return evento_policy.consultar(cuenta)
    if codigo in CODIGOS_EVENTO:
        return getattr(evento_policy, {
            "crear_eventos": "crear", "editar_eventos": "editar",
            "publicar_eventos": "publicar",
            "registrar_participacion_evento": "registrar_participacion",
        }[codigo])(cuenta)
    for tipo, codigo_cobro in (("INSCRIPCION", "registrar_cobro_inscripcion"),
                               ("MENSUALIDAD", "registrar_cobro_mensualidad"),
                               ("EVENTO", "registrar_cobro_evento")):
        if codigo == codigo_cobro:
            return tiene_habilitacion_caja(cuenta, tipo)
    if codigo == "solicitar_anulacion_pago":
        return any(tiene_habilitacion_anulacion(cuenta, tipo) for tipo, _ in TIPOS_CAJA)
    if codigo == "solicitar_mensualidad_parcial":
        return puede_solicitar_parcialidad(cuenta)
    return has_institutional_permission(cuenta, f"usuarios.{codigo}")


def lista_permisos(actor, cuenta):
    exigir_consulta_permisos(actor, cuenta)
    grupo = _grupo_permisos(cuenta)
    rol = rol_personal(cuenta)
    elegible = bool(cuenta.is_active and not cuenta.debe_cambiar_password and rol)
    direccion = autoridad_personal(actor) == DIRECTION
    tecnico = administrador_tecnico(actor)
    grupos = {clave: {"nombre": nombre, "filas": []} for clave, nombre in MODULOS.items()}
    editables = set()

    def agregar(modulo, clave, nombre, habilitado, editable=False, motivo=""):
        if editable:
            editables.add(clave)
        grupos[modulo]["filas"].append({
            "clave": clave, "nombre": nombre, "habilitado": bool(habilitado),
            "editable": bool(editable), "motivo": motivo,
        })

    for definicion in PERMISSION_DEFINITIONS:
        codigo = definicion.codename
        heredado = codigo in grupo
        derivado = codigo == "consultar_eventos" and evento_policy.consultar(cuenta) and not (
            heredado or cuenta.user_permissions.filter(codename=codigo,
                content_type__app_label="usuarios").exists()
        )
        docente = codigo == "consultar_inscripciones" and rol == TEACHER
        delegable = bool(elegible and docente and not heredado and (
            can_delegate_teacher_access(actor, cuenta, definicion.identifier)
            if direccion else tecnico
        ))
        if heredado:
            motivo = "Heredado del grupo; no se revoca individualmente."
        elif derivado:
            motivo = "Habilitado por otro permiso de cuotas extraordinarias."
        elif not elegible:
            motivo = "Cuenta inactiva, pendiente de cambio de clave o fuera del alcance individual."
        elif codigo in CODIGOS_EVENTO or codigo == "aprobar_cierre_caja":
            motivo = "Usa la delegación auditada de esta lista."
        elif codigo == "solicitar_mensualidad_parcial":
            motivo = "Sin operación activa según la política vigente."
        elif codigo in {"registrar_cobro_inscripcion", "registrar_cobro_mensualidad",
                        "registrar_cobro_evento", "solicitar_anulacion_pago"}:
            motivo = "Depende de la habilitación auditada de Caja General."
        else:
            motivo = "Definido por el rol institucional."
        editable = delegable
        if codigo == "aprobar_cierre_caja":
            editable = bool(elegible and not heredado and direccion and puede_delegar_cierre(actor, cuenta))
        elif codigo in CODIGOS_EVENTO:
            editable = bool(elegible and not heredado and not derivado and direccion
                            and puede_delegar_evento(actor, cuenta))
        if editable:
            motivo = "Autorización individual auditada."
        agregar(definicion.module_key, codigo, definicion.name,
                _estado_permiso(cuenta, codigo), editable, motivo)

    for tipo, etiqueta in TIPOS_CAJA:
        heredado = bool(grupo.intersection(codigos_permisos_caja(tipo)))
        editable = bool(elegible and direccion and not heredado and puede_habilitar_caja(actor, cuenta))
        motivo = ("Un permiso necesario proviene del grupo."
                  if heredado else "Autorización individual auditada." if editable
                  else "Solo Dirección puede habilitar a Secretaría activa.")
        agregar("caja", f"caja_{tipo}", etiqueta, tiene_habilitacion_caja(cuenta, tipo), editable, motivo)
        agregar("caja", f"anulacion_{tipo}", f"Solicitar anulaciones de {etiqueta.removeprefix('Puede cobrar ').lower()}",
                tiene_habilitacion_anulacion(cuenta, tipo), editable, motivo)

    estado = tuple(sorted((fila["clave"], fila["habilitado"])
                          for modulo in grupos.values() for fila in modulo["filas"] if fila["editable"]))
    version = signing.Signer(salt=SALT).sign(repr((actor.pk, cuenta.pk, estado)))
    return list(grupos.values()), editables, version


def guardar_permisos(*, actor, objetivo_pk, seleccion, version):
    """Una sola transacción conserva todas las evidencias de los servicios existentes."""
    with transaction.atomic():
        actor = get_user_model().objects.select_for_update().get(pk=actor.pk)
        cuenta = get_user_model().objects.select_for_update().get(pk=objetivo_pk)
        _, editables, vigente = lista_permisos(actor, cuenta)
        if version != vigente:
            raise ValidationError("Los permisos cambiaron. Actualiza la página antes de guardar.")
        if not set(seleccion) <= editables:
            raise ValidationError("La solicitud contiene permisos no autorizados.")
        if any(f"anulacion_{tipo}" in seleccion and f"caja_{tipo}" not in seleccion
               for tipo, _ in TIPOS_CAJA if f"anulacion_{tipo}" in editables):
            raise ValidationError("Las anulaciones requieren habilitación de cobro.")
        for tipo, _ in TIPOS_CAJA:
            if f"caja_{tipo}" not in editables:
                continue
            habilitada = f"caja_{tipo}" in seleccion
            anulaciones = f"anulacion_{tipo}" in seleccion
            habilitar_caja_personal(actor=actor, objetivo_pk=cuenta.pk,
                                   habilitada=habilitada, tipo_cobro=tipo,
                                   permitir_anulaciones=anulaciones)
        if "aprobar_cierre_caja" in editables:
            delegar_cierre_personal(actor=actor, objetivo_pk=cuenta.pk,
                                   habilitada="aprobar_cierre_caja" in seleccion)
        for codigo in sorted(CODIGOS_EVENTO & editables):
            delegar_evento_personal(actor=actor, objetivo_pk=cuenta.pk, codigo=codigo,
                                    habilitada=codigo in seleccion)
        if "consultar_inscripciones" in editables:
            permiso = Permission.objects.get(content_type__app_label="usuarios",
                content_type__model="usuario", codename="consultar_inscripciones")
            actual = cuenta.user_permissions.filter(pk=permiso.pk).exists()
            nuevo = "consultar_inscripciones" in seleccion
            if actual != nuevo:
                if nuevo:
                    cuenta.user_permissions.add(permiso)
                else:
                    cuenta.user_permissions.remove(permiso)
                LogEntry.objects.create(
                    user=actor, content_type=ContentType.objects.get_for_model(cuenta),
                    object_id=str(cuenta.pk), object_repr=str(cuenta)[:200], action_flag=CHANGE,
                    change_message=f"Consulta de inscripciones {'habilitada' if nuevo else 'revocada'}.",
                )
        return cuenta
