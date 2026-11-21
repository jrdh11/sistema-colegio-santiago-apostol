"""Equivalencias verificadas de procedencia SIRE 2026; son sugerencias, no promoción."""

import re
import unicodedata

from apps.academico.catalogo_2027 import CARRERAS_2027


def clave(texto):
    normal = unicodedata.normalize("NFKD", str(texto or "").upper())
    return " ".join("".join(c for c in normal if not unicodedata.combining(c)).split())


def nombre_presentacion(texto):
    """Cambia solo la copia mostrada en el formulario; el antecedente permanece igual."""
    compacto = " ".join(str(texto or "").split()).lower()
    return re.sub(r"[^\W\d_]+", lambda match: match.group().capitalize(), compacto, flags=re.UNICODE)


def dividir_apellidos(texto):
    partes = nombre_presentacion(texto).split()
    if not partes:
        return "", "", True

    def apellido(desde):
        if desde >= len(partes):
            return None, desde
        palabra = clave(partes[desde])
        if palabra == "DE":
            siguiente = desde + 1
            if siguiente < len(partes) and clave(partes[siguiente]) == "LA":
                siguiente += 1
            if siguiente >= len(partes) or clave(partes[siguiente]) in ("DE", "DEL", "Y", "LOS"):
                return None, desde
            componentes = partes[desde:siguiente + 1]
            if len(componentes) == 3:
                componentes[1] = "la"
            return " ".join(componentes), siguiente + 1
        if palabra == "DEL":
            if desde + 1 >= len(partes) or clave(partes[desde + 1]) in ("DE", "DEL", "Y"):
                return None, desde
            return " ".join(partes[desde:desde + 2]), desde + 2
        if palabra in ("Y", "LA", "LOS"):
            return None, desde
        return partes[desde], desde + 1

    primero, indice = apellido(0)
    if primero and indice == len(partes):
        return primero, "", False
    con_y = indice < len(partes) and clave(partes[indice]) == "Y"
    segundo, final = apellido(indice + int(con_y))
    if primero and segundo and final == len(partes):
        return primero, ("y " if con_y else "") + segundo, False
    return " ".join(partes), "", True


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
DURACION_2027 = {carrera["codigo"]: (carrera["ordinal_inicial"], carrera["duracion_anios"])
                 for carrera in CARRERAS_2027}


def carrera_sire(texto):
    codigo, separador, nombre = clave(texto).partition(" - ")
    conocida = CARRERAS.get(codigo)
    return conocida[1] if separador and conocida and conocida[0] in nombre else None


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
        carrera = carrera_sire(datos.get("carrera_2026"))
        if not carrera:
            return None
        inicio, duracion = DURACION_2027.get(carrera, (0, 0))
        ordinal = {"cuarto": 4, "quinto": 5, "sexto": 6}[par[1]]
        if par[3] and not inicio <= ordinal + 1 < inicio + duracion:
            par = (par[0], par[1], None, None)
    return {"nivel_anterior": par[0], "grado_anterior": par[1],
            "nivel": par[2], "grado": par[3], "carrera": carrera}
