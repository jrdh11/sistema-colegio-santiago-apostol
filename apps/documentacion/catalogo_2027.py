"""Catálogo inicial expresamente solicitado en CSA-06.1.1; no es normativa legal."""

AVISO_CATALOGO_2027 = "Catálogo 2027 sujeto a confirmación institucional y posibles ampliaciones."
AVISO_ENTREGA_POSTERIOR = (
    "La documentación puede entregarse posteriormente; los requisitos pendientes "
    "no impiden la inscripción ni los pagos."
)

DOCUMENTOS_INICIALES_2027 = (
    {"codigo": "certificado-nacimiento-estudiante", "nombre": "Certificado de Nacimiento del Estudiante", "ambito": "ADMINISTRATIVO", "orden": 1},
    {"codigo": "dpi-encargado", "nombre": "DPI del Encargado", "ambito": "ADMINISTRATIVO", "orden": 2},
    {"codigo": "codigo-personal", "nombre": "Código Personal", "ambito": "ACADEMICO", "orden": 3},
    {"codigo": "certificacion-estudios-anteriores", "nombre": "Certificación de Estudios Anteriores", "ambito": "ACADEMICO", "orden": 4},
    {"codigo": "diploma-nivel-anterior", "nombre": "Diploma del Nivel Anterior", "ambito": "ACADEMICO", "orden": 5},
    {"codigo": "contrato-firmado", "nombre": "Contrato Firmado", "ambito": "ADMINISTRATIVO", "orden": 6},
)

# Matriz institucional CSA-DOC-02; los códigos compartidos preservan identidad.
DOCUMENTOS_2027 = (
    {"codigo": "certificado-nacimiento-estudiante", "nombre": "Certificado de Nacimiento", "ambito": "ADMINISTRATIVO", "orden": 1},
    {"codigo": "certificacion-estudios-anteriores", "nombre": "Certificación de Estudios del Grado Anterior", "ambito": "ACADEMICO", "orden": 2},
    {"codigo": "codigo-personal", "nombre": "Código Personal del Estudiante", "ambito": "ACADEMICO", "orden": 3},
    {"codigo": "diploma-sexto-primaria", "nombre": "Diploma de Sexto Primaria", "ambito": "ACADEMICO", "orden": 4},
    {"codigo": "diploma-tercero-basico", "nombre": "Diploma de Tercero Básico", "ambito": "ACADEMICO", "orden": 5},
)
