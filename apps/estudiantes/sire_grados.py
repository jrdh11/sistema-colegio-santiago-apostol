"""Equivalencias verificadas de procedencia SIRE 2026; son sugerencias, no promoción."""

import re
import unicodedata


def clave(texto):
    normal = unicodedata.normalize("NFKD", str(texto or "").upper())
    return " ".join("".join(c for c in normal if not unicodedata.combining(c)).split())


def nombre_presentacion(texto):
    """Cambia solo la copia mostrada en el formulario; el antecedente permanece igual."""
    compacto = " ".join(str(texto or "").split()).lower()
    return re.sub(r"[^\W\d_]+", lambda match: match.group().capitalize(), compacto, flags=re.UNICODE)


def dividir_apellidos(texto):
    partes = nombre_presentacion(texto).split()
    if len(partes) == 2:
        return partes[0], partes[1], False
    return " ".join(partes), "", len(partes) >= 3


GRADOS = {
    ("PREPRIMARIA", "PARVULOS 1"): ("preprimaria", "prekinder", "preprimaria", "kinder"),
    ("PREPRIMARIA", "PARVULOS 2"): ("preprimaria", "kinder", "preprimaria", "preparatoria"),
    ("PREPRIMARIA", "PARVULOS 3"): ("preprimaria", "preparatoria", "primaria", "primero"),
    **{("PRIMARIA", anterior): ("primaria", codigo, *siguiente)
       for anterior, codigo, siguiente in (
           ("PRIMERO", "primero", ("primaria", "segundo")),
           ("SEGUNDO", "segundo", ("primaria", "tercero")),
           ("TERCERO", "tercero", ("primaria", "cuarto")),
           ("CUARTO", "cuarto", ("primaria", "quinto")),
           ("QUINTO", "quinto", ("primaria", "sexto")),
           ("SEXTO", "sexto", ("basico", "primero")),
       )},
    ("BASICO", "PRIMERO"): ("basico", "primero", "basico", "segundo"),
    ("BASICO", "SEGUNDO"): ("basico", "segundo", "basico", "tercero"),
    ("BASICO", "TERCERO"): ("basico", "tercero", None, None),
    ("DIVERSIFICADO", "CUARTO"): ("diversificado", "cuarto", "diversificado", "quinto"),
    ("DIVERSIFICADO", "QUINTO"): ("diversificado", "quinto", "diversificado", "sexto"),
    ("DIVERSIFICADO", "SEXTO"): ("diversificado", "sexto", None, None),
}

# Código y denominación deben coincidir: un número aislado no identifica una carrera.
CARRERAS = {
    "064": ("ADMINISTRACION DE EMPRESAS", "perito-administracion"),
    "182": ("PERITO CONTADOR", "perito-contador"),
    "187": ("MAGISTERIO", "magisterio-infantil"),
    "269": ("CIENCIAS BIOLOGICAS", "bachillerato-biologicas"),
}


def procedencia_y_sugerencia(datos):
    if str(datos.get("ciclo_procedencia", "")) != "2026":
        return None
    nivel = clave(datos.get("nivel_2026"))
    grado = clave(datos.get("grado_2026")).removesuffix(" BASICO")
    par = GRADOS.get((nivel, grado))
    if not par:
        return None
    carrera = None
    if nivel == "DIVERSIFICADO":
        texto = clave(datos.get("carrera_2026"))
        codigo, _, nombre = texto.partition(" - ")
        conocida = CARRERAS.get(codigo)
        if not conocida or conocida[0] not in nombre:
            return None
        carrera = conocida[1]
    return {"nivel_anterior": par[0], "grado_anterior": par[1],
            "nivel": par[2], "grado": par[3], "carrera": carrera}
