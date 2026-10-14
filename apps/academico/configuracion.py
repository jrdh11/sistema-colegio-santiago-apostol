"""Plan sin escrituras y carga transaccional que preserva datos existentes."""

from dataclasses import dataclass

from django.core.management.base import CommandError
from django.db import connection, transaction

from .catalogo_2027 import CICLO_2027, JORNADAS_2027, NIVELES_2027, CARRERAS_2027, GRADOS_2027, OFERTAS_2027
from .models import CicloEscolar, Jornada, NivelEducativo, Carrera, Grado, OfertaAcademica, TarifaAcademica

MODELOS = {
    "ciclos": CicloEscolar, "jornadas": Jornada, "niveles": NivelEducativo,
    "carreras": Carrera, "grados": Grado, "ofertas": OfertaAcademica, "tarifas": TarifaAcademica,
}


def clave_oferta(valores):
    return tuple(valores[campo] for campo in ("ciclo_escolar", "jornada", "nivel", "carrera", "grado"))


def especificaciones():
    datos = {"ciclos": (CICLO_2027,), "jornadas": JORNADAS_2027,
             "niveles": NIVELES_2027, "carreras": CARRERAS_2027, "grados": GRADOS_2027}
    datos["ofertas"] = tuple({k: v for k, v in item.items() if k not in {"inscripcion", "mensualidad"}} for item in OFERTAS_2027)
    datos["tarifas"] = tuple({
        "oferta": clave_oferta(item), "revision": 1, "inscripcion": item["inscripcion"],
        "mensualidad": item["mensualidad"], "moneda": "GTQ", "activo": True,
    } for item in OFERTAS_2027)
    return datos


def clave(grupo, valores):
    if grupo == "ciclos":
        return (valores["anio"],)
    if grupo in {"jornadas", "niveles", "carreras"}:
        return (valores["codigo"],)
    if grupo == "grados":
        return (valores["nivel"], valores["codigo"])
    if grupo == "ofertas":
        return clave_oferta(valores)
    return (valores["oferta"], valores["revision"])


def representar(grupo, objeto):
    valores = {
        campo.name: getattr(objeto, campo.name)
        for campo in objeto._meta.fields if not campo.is_relation and not campo.primary_key
    }
    if grupo == "niveles":
        valores["jornadas"] = tuple(sorted(j.codigo for j in objeto.jornadas_permitidas.all()))
    if grupo in {"carreras", "grados", "ofertas"}:
        valores["nivel"] = objeto.nivel.codigo
    if grupo == "ofertas":
        valores.update(ciclo_escolar=objeto.ciclo_escolar.anio, jornada=objeto.jornada.codigo,
                       carrera=objeto.carrera.codigo if objeto.carrera_id else None, grado=objeto.grado.codigo)
    if grupo == "tarifas":
        valores["oferta"] = clave_oferta(representar("ofertas", objeto.oferta))
    return valores


@dataclass
class PlanOferta:
    crear: tuple
    conflictos: tuple
    existentes: dict


def construir_plan():
    """Solo SELECT: ni get_or_create ni escrituras compensadas con rollback."""
    tablas = set(connection.introspection.table_names())
    if not all(modelo._meta.db_table in tablas for modelo in MODELOS.values()):
        raise CommandError("Faltan tablas académicas. Revisa y aplica las migraciones antes de configurar la oferta.")
    esperado = especificaciones()
    existentes, representaciones = {}, {}
    for grupo, modelo in MODELOS.items():
        consulta = modelo.objects.all()
        if grupo == "niveles":
            consulta = consulta.prefetch_related("jornadas_permitidas")
        elif grupo in {"carreras", "grados"}:
            consulta = consulta.select_related("nivel")
        elif grupo == "ofertas":
            consulta = consulta.filter(ciclo_escolar__anio=2027).select_related("ciclo_escolar", "jornada", "nivel", "carrera", "grado")
        elif grupo == "tarifas":
            consulta = consulta.filter(oferta__ciclo_escolar__anio=2027).select_related(
                "oferta__ciclo_escolar", "oferta__jornada", "oferta__nivel", "oferta__carrera", "oferta__grado",
            )
        existentes[grupo], representaciones[grupo] = {}, {}
        for objeto in consulta:
            valores = representar(grupo, objeto)
            llave = clave(grupo, valores)
            existentes[grupo][llave] = objeto
            representaciones[grupo][llave] = valores
    crear, conflictos = [], []
    for grupo, registros in esperado.items():
        for valores in registros:
            llave = clave(grupo, valores)
            actual = representaciones[grupo].get(llave)
            if actual is None:
                if grupo in {"jornadas", "niveles", "carreras"} and any(
                    otro["nombre"] == valores["nombre"] for otro in representaciones[grupo].values()
                ):
                    conflictos.append(f"{grupo} {llave}: el nombre ya existe con otro código.")
                if grupo == "grados" and any(
                    otro["nivel"] == valores["nivel"] and (otro["nombre"] == valores["nombre"] or otro["ordinal"] == valores["ordinal"])
                    for otro in representaciones[grupo].values()
                ):
                    conflictos.append(f"{grupo} {llave}: el grado ya existe con otra identificación.")
                crear.append((grupo, valores))
            else:
                diferencias = [campo for campo, valor in valores.items() if actual.get(campo) != valor]
                if diferencias:
                    conflictos.append(f"{grupo} {llave}: difieren {', '.join(diferencias)}. Se conserva el registro existente.")
    llaves_oferta = {clave_oferta(item) for item in esperado["ofertas"]}
    for llave, valores in representaciones["ofertas"].items():
        if llave not in llaves_oferta and valores["disponible"]:
            conflictos.append(f"ofertas {llave}: oferta 2027 disponible fuera del catálogo solicitado.")
    for (oferta, revision) in representaciones["tarifas"]:
        if oferta in llaves_oferta and revision != 1:
            conflictos.append(f"tarifas {oferta}: hay revisiones adicionales; requieren revisión explícita.")
    return PlanOferta(tuple(crear), tuple(conflictos), existentes)


def exigir_sin_conflictos(plan):
    if plan.conflictos:
        raise CommandError("No se aplicó ningún cambio. Conflictos:\n- " + "\n- ".join(plan.conflictos))


def materializar(grupo, valores, existentes):
    datos = dict(valores)
    jornadas = datos.pop("jornadas", ())
    if grupo in {"carreras", "grados", "ofertas"}:
        datos["nivel"] = existentes["niveles"][(valores["nivel"],)]
    if grupo == "ofertas":
        datos.update(
            ciclo_escolar=existentes["ciclos"][(valores["ciclo_escolar"],)],
            jornada=existentes["jornadas"][(valores["jornada"],)],
            carrera=existentes["carreras"][(valores["carrera"],)] if valores["carrera"] else None,
            grado=existentes["grados"][(valores["nivel"], valores["grado"])],
        )
    elif grupo == "tarifas":
        datos["oferta"] = existentes["ofertas"][valores["oferta"]]
    objeto = MODELOS[grupo].objects.create(**datos)
    if grupo == "niveles":
        objeto.jornadas_permitidas.add(*(existentes["jornadas"][(codigo,)] for codigo in jornadas))
    existentes[grupo][clave(grupo, valores)] = objeto


@transaction.atomic
def aplicar_configuracion():
    """Replanifica en la transacción y crea solamente registros ausentes."""
    plan = construir_plan()
    exigir_sin_conflictos(plan)
    for grupo, valores in plan.crear:
        materializar(grupo, valores, plan.existentes)
    return plan
