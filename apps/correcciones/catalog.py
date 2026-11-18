"""Lista cerrada de atributos corregibles; nunca contiene campos administrativos."""

from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from django.core.exceptions import ValidationError


@dataclass(frozen=True)
class CampoCorregible:
    etiqueta: str
    grupo: str
    atributo: str
    entidad: str


_DEFINICIONES = (
    ("estudiante.nombres", "Nombres", "Estudiante"),
    ("estudiante.apellidos", "Apellidos", "Estudiante"),
    ("estudiante.primer_apellido", "Primer apellido", "Estudiante"),
    ("estudiante.segundo_apellido", "Segundo apellido", "Estudiante"),
    ("estudiante.fecha_nacimiento", "Fecha de nacimiento", "Estudiante"),
    ("estudiante.sexo", "Sexo", "Estudiante"),
    ("estudiante.codigo_personal", "Código personal", "Estudiante"),
    ("estudiante.direccion", "Dirección", "Estudiante"),
    ("estudiante.telefono_propio", "Teléfono propio", "Estudiante"),
    ("encargado.nombres", "Nombres", "Encargado principal"),
    ("encargado.nombre_completo", "Nombre completo", "Encargado principal"),
    ("encargado.apellidos", "Apellidos", "Encargado principal"),
    ("encargado.cui", "CUI del encargado", "Encargado principal"),
    ("encargado.telefono", "Teléfono", "Encargado principal"),
    ("encargado.telefono_alternativo", "Teléfono alternativo", "Encargado principal"),
    ("relacion.parentesco", "Parentesco", "Encargado principal"),
    ("relacion.especificacion_parentesco", "Especificación de parentesco", "Encargado principal"),
    ("inscripcion.establecimiento_origen", "Establecimiento de origen", "Inscripción"),
    ("inscripcion.tipo_establecimiento", "Tipo de establecimiento", "Inscripción"),
    ("inscripcion.estudia_en_colegio", "Estudió en este colegio", "Inscripción"),
    ("inscripcion.tipo_ingreso", "Modalidad de ingreso", "Inscripción"),
    ("inscripcion.curso_grado_anterior", "Cursó el grado anterior", "Inscripción"),
    ("inscripcion.curso_preparatoria", "Cursó Preparatoria", "Inscripción"),
    ("inscripcion.dispone_codigo_personal", "Dispone de código personal", "Inscripción"),
    ("inscripcion.inicio_ciclo_en_origen", "Inició este ciclo en origen", "Inscripción"),
    ("inscripcion.fecha_traslado", "Fecha del traslado", "Inscripción"),
    ("inscripcion.referencia_verificacion_traslado", "Referencia de verificación de traslado", "Inscripción"),
    ("inscripcion.observaciones", "Observaciones", "Inscripción"),
    ("inscripcion.oferta", "Oferta académica", "Inscripción"),
)
CAMPOS_CORREGIBLES = MappingProxyType({
    nombre: CampoCorregible(etiqueta, grupo, nombre.split(".")[1], nombre.split(".")[0])
    for nombre, etiqueta, grupo in _DEFINICIONES
})


def entidades_actuales(inscripcion):
    principal = inscripcion.estudiante.encargado_principal
    if principal is None:
        raise ValidationError("El expediente no tiene un encargado principal válido.")
    return {
        "estudiante": inscripcion.estudiante,
        "encargado": principal.encargado,
        "relacion": principal,
        "inscripcion": inscripcion,
    }


def serializar(valor):
    if isinstance(valor, date):
        return valor.isoformat()
    return valor


def valores_actuales(inscripcion):
    entidades = entidades_actuales(inscripcion)
    return {
        clave: serializar(
            entidades[campo.entidad].oferta_id if clave == "inscripcion.oferta"
            else getattr(entidades[campo.entidad], campo.atributo)
        )
        for clave, campo in CAMPOS_CORREGIBLES.items()
    }


def resumen_cambios(solicitud):
    return [
        {"campo": clave, "etiqueta": CAMPOS_CORREGIBLES[clave].etiqueta,
         "grupo": CAMPOS_CORREGIBLES[clave].grupo,
         "anterior": solicitud.valores_anteriores[clave], "propuesto": valor}
        for clave, valor in solicitud.valores_propuestos.items()
    ]
