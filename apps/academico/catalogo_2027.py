"""Datos oficiales solicitados para 2027. Fuente versionable de la carga inicial."""

from decimal import Decimal

CICLO_2027 = {
    "anio": 2027, "activo": True,
    "mes_inicio_mensualidades": 1, "mes_fin_mensualidades": 10,
}

JORNADAS_2027 = (
    {"codigo": "matutina", "nombre": "Matutina", "activo": True},
    {"codigo": "vespertina", "nombre": "Vespertina", "activo": True},
)

NIVELES_2027 = tuple(
    {"codigo": codigo, "nombre": nombre, "orden": orden, "activo": True,
     "requiere_carrera": requiere, "jornadas": (jornada,)}
    for codigo, nombre, orden, requiere, jornada in (
        ("preprimaria", "Preprimaria", 1, False, "matutina"),
        ("primaria", "Primaria", 2, False, "matutina"),
        ("basico", "Básico", 3, False, "matutina"),
        ("diversificado", "Diversificado", 4, True, "vespertina"),
    )
)

CARRERAS_2027 = tuple(
    {"codigo": codigo, "nombre": nombre, "nivel": "diversificado",
     "duracion_anios": duracion, "ordinal_inicial": 4, "activo": True}
    for codigo, nombre, duracion in (
        ("perito-contador", "Perito Contador con Orientación en Computación", 3),
        ("perito-administracion", "Perito en Administración de Empresas con Orientación en Computación", 3),
        ("magisterio-infantil", "Magisterio Infantil Intercultural", 3),
        ("bachillerato-biologicas", "Bachillerato en Ciencias Biológicas", 2),
        ("diseno-grafico", "Diseño Gráfico", 2),
        ("mecanica-automotriz", "Perito en Mecánica Automotriz", 3),
    )
)

_NOMBRES_GRADO = ("Primero", "Segundo", "Tercero", "Cuarto", "Quinto", "Sexto")
GRADOS_2027 = tuple(
    {"nivel": nivel, "codigo": nombre.lower(), "nombre": nombre,
     "ordinal": ordinal, "orden": ordinal, "activo": True}
    for nivel, grados in (
        ("preprimaria", tuple(enumerate(("Prekinder", "Kinder", "Preparatoria"), 1))),
        ("primaria", tuple(enumerate(_NOMBRES_GRADO, 1))),
        ("basico", tuple(enumerate(_NOMBRES_GRADO[:3], 1))),
        ("diversificado", tuple(enumerate(_NOMBRES_GRADO[3:], 4))),
    )
    for ordinal, nombre in grados
)


def _oferta(jornada, nivel, carrera, grado, inscripcion, mensualidad):
    return {
        "ciclo_escolar": 2027, "jornada": jornada, "nivel": nivel,
        "carrera": carrera, "grado": grado, "disponible": True,
        "inscripcion": Decimal(inscripcion), "mensualidad": Decimal(mensualidad),
    }


OFERTAS_2027 = (
    *(_oferta("matutina", "preprimaria", None, grado, "250.00", "140.00")
      for grado in ("prekinder", "kinder", "preparatoria")),
    *(_oferta("matutina", "primaria", None, grado.lower(), "260.00", "150.00")
      for grado in _NOMBRES_GRADO),
    _oferta("matutina", "basico", None, "primero", "275.00", "200.00"),
    _oferta("matutina", "basico", None, "segundo", "275.00", "225.00"),
    _oferta("matutina", "basico", None, "tercero", "275.00", "225.00"),
    *(_oferta("vespertina", "diversificado", carrera, grado, "350.00", mensualidad)
      for carrera in ("perito-contador", "perito-administracion", "magisterio-infantil")
      for grado, mensualidad in (("cuarto", "225.00"), ("quinto", "250.00"), ("sexto", "250.00"))),
    _oferta("vespertina", "diversificado", "bachillerato-biologicas", "cuarto", "375.00", "350.00"),
    _oferta("vespertina", "diversificado", "bachillerato-biologicas", "quinto", "375.00", "350.00"),
)
