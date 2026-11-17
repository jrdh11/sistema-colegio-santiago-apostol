"""Política versionable: permisos anclados al ContentType existente de Usuario."""

from dataclasses import dataclass
from types import MappingProxyType

PERMISSION_APP_LABEL = "usuarios"
PERMISSION_MODEL = "usuario"

DIRECTION = "Dirección"
ACADEMIC_COORDINATION = "Coordinación Académica"
SECRETARIAT = "Secretaría"
TEACHER = "Docente"


@dataclass(frozen=True)
class PermissionDefinition:
    codename: str
    name: str
    module_key: str
    required_roles: frozenset[str] = frozenset()
    delegable_to_teacher: bool = False

    @property
    def identifier(self):
        return f"{PERMISSION_APP_LABEL}.{self.codename}"


PERMISSION_DEFINITIONS = (
    PermissionDefinition("consultar_inscripciones", "Consultar inscripciones", "inscripciones", delegable_to_teacher=True),
    PermissionDefinition("registrar_preinscripciones", "Registrar inscripciones con pago", "inscripciones"),
    PermissionDefinition("formalizar_inscripciones", "Formalizar inscripciones", "inscripciones"),
    PermissionDefinition("solicitar_correcciones_inscripcion", "Solicitar correcciones de inscripciones", "inscripciones"),
    PermissionDefinition("autorizar_correcciones_inscripcion", "Autorizar correcciones de inscripciones", "inscripciones", frozenset({DIRECTION, ACADEMIC_COORDINATION})),
    PermissionDefinition("consultar_pagos", "Consultar pagos", "pagos"),
    PermissionDefinition("registrar_cobro_inscripcion", "Registrar cobros de inscripción", "pagos"),
    PermissionDefinition("registrar_cobro_evento", "Puede cobrar cuotas extraordinarias", "pagos"),
    PermissionDefinition("consultar_eventos", "Consultar cuotas extraordinarias", "pagos", frozenset({DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER})),
    PermissionDefinition("crear_eventos", "Crear cuotas extraordinarias", "pagos", frozenset({DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER})),
    PermissionDefinition("editar_eventos", "Editar cuotas extraordinarias", "pagos", frozenset({DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER})),
    PermissionDefinition("publicar_eventos", "Publicar cuotas extraordinarias", "pagos", frozenset({DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER})),
    PermissionDefinition("registrar_participacion_evento", "Registrar participación en cuotas extraordinarias", "pagos", frozenset({DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER})),
    PermissionDefinition("registrar_cobro_mensualidad", "Registrar cobros de mensualidades", "pagos"),
    PermissionDefinition("solicitar_mensualidad_parcial", "Solicitar autorización de mensualidad parcial", "pagos"),
    PermissionDefinition("aprobar_mensualidad_parcial", "Aprobar mensualidad parcial", "pagos", frozenset({DIRECTION})),
    PermissionDefinition("solicitar_anulacion_pago", "Solicitar anulación de pagos", "pagos"),
    PermissionDefinition("autorizar_anulacion_pago", "Autorizar anulación de pagos", "pagos", frozenset({DIRECTION})),
    PermissionDefinition("consultar_caja_general", "Consultar caja general", "pagos", frozenset({DIRECTION})),
    PermissionDefinition("aprobar_cierre_caja", "Aprobar cierre de caja", "pagos", frozenset({DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER}), delegable_to_teacher=True),
    PermissionDefinition("configurar_requisitos_documentales", "Configurar requisitos documentales", "documentacion", frozenset({DIRECTION, ACADEMIC_COORDINATION})),
    PermissionDefinition("registrar_documentacion", "Registrar documentación estudiantil", "documentacion", frozenset({DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT})),
    PermissionDefinition("configurar_identidad_institucional", "Configurar identidad institucional", "identidad", frozenset({DIRECTION})),
    PermissionDefinition("consultar_personal_autorizado", "Consultar personal autorizado", "usuarios", frozenset({DIRECTION, ACADEMIC_COORDINATION})),
    PermissionDefinition("habilitar_acceso_docentes", "Habilitar acceso de docentes a módulos permitidos", "usuarios", frozenset({DIRECTION, ACADEMIC_COORDINATION})),
    PermissionDefinition("crear_personal_institucional", "Crear cuentas institucionales autorizadas", "usuarios", frozenset({DIRECTION, ACADEMIC_COORDINATION})),
    PermissionDefinition("gestionar_estado_personal", "Activar y desactivar cuentas institucionales autorizadas", "usuarios", frozenset({DIRECTION, ACADEMIC_COORDINATION})),
    PermissionDefinition("restablecer_credenciales_personal", "Restablecer credenciales de cuentas institucionales autorizadas", "usuarios", frozenset({DIRECTION, ACADEMIC_COORDINATION})),
)

PERMISSIONS = MappingProxyType({item.codename: item for item in PERMISSION_DEFINITIONS})
PERMISSIONS_BY_IDENTIFIER = MappingProxyType({item.identifier: item for item in PERMISSION_DEFINITIONS})

ROLE_PERMISSIONS = MappingProxyType({
    DIRECTION: frozenset({
        "consultar_inscripciones", "registrar_preinscripciones", "formalizar_inscripciones",
        "autorizar_correcciones_inscripcion", "consultar_pagos", "aprobar_mensualidad_parcial",
        "autorizar_anulacion_pago", "consultar_personal_autorizado", "habilitar_acceso_docentes",
        "consultar_caja_general", "aprobar_cierre_caja",
        "configurar_requisitos_documentales", "registrar_documentacion",
        "configurar_identidad_institucional",
        "crear_personal_institucional", "gestionar_estado_personal", "restablecer_credenciales_personal",
    }),
    ACADEMIC_COORDINATION: frozenset({
        "consultar_inscripciones", "registrar_preinscripciones", "formalizar_inscripciones",
        "autorizar_correcciones_inscripcion", "consultar_personal_autorizado", "habilitar_acceso_docentes",
        "crear_personal_institucional", "gestionar_estado_personal", "restablecer_credenciales_personal",
        "configurar_requisitos_documentales", "registrar_documentacion",
    }),
    SECRETARIAT: frozenset({
        "consultar_inscripciones", "registrar_preinscripciones", "formalizar_inscripciones",
        "solicitar_correcciones_inscripcion",
        "registrar_documentacion",
    }),
    TEACHER: frozenset(),
})


def validate_catalog():
    """Rechaza errores declarativos antes de escribir grupos o permisos."""
    if len(PERMISSIONS) != len(PERMISSION_DEFINITIONS):
        raise ValueError("El catálogo contiene identificadores duplicados.")
    for role, codes in ROLE_PERMISSIONS.items():
        for code in codes:
            definition = PERMISSIONS.get(code)
            if definition is None:
                raise ValueError(f"Permiso desconocido en la matriz: {code}.")
            if definition.required_roles and role not in definition.required_roles:
                raise ValueError(f"Asignación incompatible con la política: {role}, {code}.")
    for definition in PERMISSION_DEFINITIONS:
        if definition.codename == "aprobar_cierre_caja":
            continue  # Delegación individual supervisora; nunca se asigna al grupo Docente.
        if definition.delegable_to_teacher and (
            definition.module_key != "inscripciones" or definition.required_roles
            or not definition.codename.startswith("consultar_")
        ):
            raise ValueError("La delegación docente solo admite consultas académicas expresamente permitidas.")
