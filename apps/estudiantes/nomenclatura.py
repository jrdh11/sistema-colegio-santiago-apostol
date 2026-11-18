"""Nombre portable de documentos a partir de la identidad y oferta verificadas."""

import re
import unicodedata

from django.core.exceptions import ValidationError


GRADOS = {
    "preprimaria": {"prekinder": "pk", "kinder": "kn", "preparatoria": "prepa"},
    "primaria": {"primero": "1P", "segundo": "2P", "tercero": "3P",
                 "cuarto": "4P", "quinto": "5P", "sexto": "6P"},
    "basico": {"primero": "1B", "segundo": "2B", "tercero": "3B"},
    "diversificado": {
        "perito-contador": {"cuarto": "4PC", "quinto": "5PC", "sexto": "6PC"},
        "perito-administracion": {"cuarto": "4PAE", "quinto": "5PAE", "sexto": "6PAE"},
        "magisterio-infantil": {"cuarto": "4MG", "quinto": "5MG", "sexto": "6MG"},
        "bachillerato-biologicas": {"cuarto": "4CB", "quinto": "5CB"},
    },
}


def _componente_nombre(texto):
    ascii_texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    limpio = re.sub(r"[^A-Za-z0-9 ]+", " ", ascii_texto)
    return " ".join(limpio.split())


def nombre_documento_estudiante(inscripcion):
    """Devuelve «PrimerNombre PrimerApellido - CódigoPersonal - Grado» sin adivinar datos."""
    estudiante = inscripcion.estudiante
    if not estudiante.nombres.strip() or not estudiante.primer_apellido.strip() or estudiante.apellidos_pendientes_revision:
        raise ValidationError("Confirma el primer nombre y el primer apellido del expediente antes de usar el nombre de archivo institucional.")
    codigo = (estudiante.codigo_personal or "").strip()
    if not codigo:
        raise ValidationError("El expediente no tiene código personal; no se puede formar el nombre de archivo institucional.")
    if not re.fullmatch(r"[A-Za-z0-9-]+", codigo):
        raise ValidationError("Revisa el código personal: contiene caracteres incompatibles con el nombre de archivo.")
    oferta = inscripcion.oferta
    nivel = oferta.nivel.codigo
    grado = oferta.grado.codigo
    mapa = GRADOS.get(nivel, {})
    if nivel == "diversificado":
        mapa = mapa.get(oferta.carrera.codigo if oferta.carrera_id else "", {})
    abreviatura = mapa.get(grado)
    if not abreviatura:
        raise ValidationError("El grado o la carrera no tienen abreviatura institucional configurada; revisa la oferta.")
    primer_nombre = _componente_nombre(estudiante.nombres.split()[0])
    primer_apellido = _componente_nombre(estudiante.primer_apellido)
    if not primer_nombre or not primer_apellido:
        raise ValidationError("El nombre y apellido verificados no permiten formar un archivo válido.")
    nombre = f"{primer_nombre} {primer_apellido} - {codigo} - {abreviatura}"
    if len(nombre) > 240:
        raise ValidationError("El nombre documental supera el límite seguro del sistema de archivos; revisa los campos verificados.")
    return nombre
