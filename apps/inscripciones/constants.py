"""Campos explícitos del registro; las propiedades administrativas quedan fuera."""

STUDENT_FIELDS = (
    "nombres", "apellidos", "primer_apellido", "segundo_apellido",
    "apellidos_pendientes_revision", "fecha_nacimiento", "sexo", "codigo_personal", "cui",
    "fotografia", "posee_telefono_propio", "telefono_propio", "direccion",
)
GUARDIAN_FIELDS = (
    "encargado_nombre_completo",
    "encargado_nombres", "encargado_primer_apellido", "encargado_segundo_apellido", "encargado_apellidos", "encargado_telefono",
    "encargado_telefono_alternativo", "encargado_cui", "parentesco", "especificacion_parentesco",
)
