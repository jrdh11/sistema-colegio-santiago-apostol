"""Plan declarativo CSA-DOC-02 sobre el motor versionado existente."""
from django.core.management.base import CommandError
from .catalogo_2027 import DOCUMENTOS_2027, DOCUMENTOS_INICIALES_2027
from .inicial_2027 import _estructura_academica, construir_plan as plan_inicial
from .models import RequisitoDocumental, TipoDocumento

RETIRADOS = {"dpi-encargado", "contrato-firmado", "diploma-nivel-anterior"}


def reglas_actuales(ciclo, niveles, grados):
    reglas = []
    def agregar(codigo, nivel=None, grado=None, criterio="SIEMPRE"):
        reglas.append({"codigo": codigo, "datos": {
            "ciclo_escolar": ciclo, "nivel": niveles[nivel] if nivel else None,
            "grado": grados[nivel, grado] if grado else None, "carrera": None,
            "condicion": "TODOS", "obligatorio": True, "vigente": True, "criterio": criterio,
        }})
    agregar("certificado-nacimiento-estudiante")
    for codigo, criterio in (("certificacion-estudios-anteriores", "GRADO_ANTERIOR"), ("codigo-personal", "CODIGO_DISPONIBLE")):
        for grado in ("kinder", "preparatoria"):
            agregar(codigo, "preprimaria", grado, criterio)
        agregar(codigo, "primaria", "primero", "CODIGO_PREPARATORIA" if codigo == "codigo-personal" else criterio)
        for (nivel, grado), objeto in grados.items():
            if nivel == "primaria" and objeto.ordinal >= 2:
                agregar(codigo, nivel, grado)
        for nivel in ("basico", "diversificado"):
            agregar(codigo, nivel)
    for nivel in ("basico", "diversificado"):
        agregar("diploma-sexto-primaria", nivel)
    agregar("diploma-tercero-basico", "diversificado")
    return reglas


def firma_regla(regla):
    return tuple(getattr(getattr(regla, c), "pk", getattr(regla, c)) for c in (
        "ciclo_escolar", "nivel", "grado", "carrera", "condicion", "obligatorio", "vigente", "criterio"))


def firma_datos(datos):
    return tuple(getattr(datos[c], "pk", datos[c]) for c in (
        "ciclo_escolar", "nivel", "grado", "carrera", "condicion", "obligatorio", "vigente", "criterio"))


def construir_plan(*, actualizar=False):
    ciclo, ofertas, niveles, grados = _estructura_academica()
    reglas = reglas_actuales(ciclo, niveles, grados)
    existentes = list(RequisitoDocumental.objects.filter(ciclo_escolar=ciclo, vigente=True).select_related("tipo_documento"))
    modernas = [r for r in existentes if r.criterio != "LEGADO"]
    antiguas = [r for r in existentes if r.criterio == "LEGADO"]
    if modernas and antiguas:
        raise CommandError("Conflicto: mezcla de matrices vigentes. No se modificó información.")
    if antiguas:
        if not actualizar:
            raise CommandError("La matriz inicial requiere --actualizar-matriz --motivo y revisión previa con --dry-run.")
        anterior = plan_inicial(actualizar_diploma=True)
        if anterior["crear_tipos"] or anterior["crear_reglas"]:
            raise CommandError("La matriz anterior está incompleta; requiere revisión institucional.")
    esperadas = {(r["codigo"], firma_datos(r["datos"])) for r in reglas}
    if modernas and ({(r.tipo_documento.codigo, firma_regla(r)) for r in modernas} != esperadas or len(modernas) != len(esperadas)):
        raise CommandError("Conflicto: la matriz vigente difiere de CSA-DOC-02. No se sobrescribirá.")
    codigos = {d["codigo"] for d in DOCUMENTOS_2027}
    tipos = {t.codigo:t for t in TipoDocumento.objects.all()}
    originales = {d["codigo"]:d for d in DOCUMENTOS_INICIALES_2027}
    for d in DOCUMENTOS_2027:
        t = tipos.get(d["codigo"])
        if any(o.codigo != d["codigo"] and o.nombre.casefold().strip() == d["nombre"].casefold() for o in tipos.values()):
            raise CommandError("Existe un tipo equivalente con otro código; requiere conciliación.")
        if t:
            variantes = (d, originales.get(d["codigo"], d)) if not modernas else (d,)
            if not any(all(getattr(t,c) == v[c] for c in ("nombre","ambito","orden")) for v in variantes) or not t.activo or t.descripcion:
                raise CommandError("Conflicto en el tipo "+d["codigo"]+". No se sobrescribirá.")
    if modernas and any(t.activo for c,t in tipos.items() if c in RETIRADOS):
        raise CommandError("Conflicto: documentos históricos activos fuera de la nueva matriz.")
    return {"ciclo":ciclo, "reglas":reglas, "retirar":antiguas, "tipos":tipos,
            "cambios":not bool(modernas), "ofertas":ofertas}


def resolver_aplicabilidad(inscripcion, requisito):
    criterio = requisito.criterio
    if criterio == "LEGADO":
        return "EXIGIDO", "Regla histórica aplicada"
    tipo = inscripcion.tipo_ingreso
    if tipo == "PENDIENTE":
        return "POR_DEFINIR", "Procedencia pendiente de revisión"
    if (tipo == "REINGRESO" and not inscripcion.estudia_en_colegio) or (
        inscripcion.estudia_en_colegio and tipo not in ("REINGRESO", "TRASLADO")
    ):
        return "POR_DEFINIR", "Conflicto de procedencia; requiere corrección autorizada"
    codigo = requisito.tipo_documento.codigo
    if codigo == "certificado-nacimiento-estudiante":
        return "EXIGIDO", "Documento pertinente en todos los niveles"
    nivel, ordinal = inscripcion.oferta.nivel.codigo, inscripcion.oferta.grado.ordinal
    inicial = nivel == "preprimaria" or (nivel == "primaria" and ordinal == 1)
    if tipo == "PRIMER_INGRESO":
        if inscripcion.curso_grado_anterior is None and inscripcion.curso_preparatoria is None:
            return "POR_DEFINIR", "Pendiente de definir requisito"
        return ("NO_APLICA", "Sin estudios anteriores declarados") if inicial else ("POR_DEFINIR", "Revisar antecedentes para este grado")
    if criterio == "SIEMPRE":
        return "EXIGIDO", "Exigido por nivel y grado"
    if criterio == "GRADO_ANTERIOR":
        condicion = inscripcion.curso_grado_anterior
    elif criterio == "CODIGO_DISPONIBLE":
        condicion = inscripcion.dispone_codigo_personal
    else:
        a,b = inscripcion.curso_preparatoria, inscripcion.dispone_codigo_personal
        condicion = False if a is False or b is False else True if a is True and b is True else None
    if condicion is None:
        return "POR_DEFINIR", "Pendiente de definir requisito"
    return ("CONDICIONAL", "Antecedente confirmado: corresponde") if condicion else ("NO_APLICA", "No corresponde según antecedente declarado")
