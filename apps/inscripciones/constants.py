"""Campos explícitos del registro; las propiedades administrativas quedan fuera."""

STUDENT_FIELDS = (
    "nombres", "apellidos", "fecha_nacimiento", "sexo", "codigo_personal",
    "fotografia", "posee_telefono_propio", "telefono_propio", "direccion",
)
GUARDIAN_FIELDS = (
    "encargado_nombre_completo",
    "encargado_nombres", "encargado_apellidos", "encargado_telefono",
    "encargado_telefono_alternativo", "parentesco", "especificacion_parentesco",
)
