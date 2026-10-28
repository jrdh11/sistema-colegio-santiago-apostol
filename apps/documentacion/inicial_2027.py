"""Plan de solo lectura para carga inicial conservadora, sin tocar listas aplicadas."""

from django.contrib.auth import get_user_model
from django.core.management.base import CommandError

from apps.academico.catalogo_2027 import OFERTAS_2027
from apps.academico.models import CicloEscolar, OfertaAcademica

from .catalogo_2027 import DOCUMENTOS_INICIALES_2027 as DOCUMENTOS_2027
from .models import RequisitoDocumental, TipoDocumento
from .policy import puede_configurar_requisitos


def _pk(valor):
    return getattr(valor, "pk", valor)


def _alcance(valores):
    return tuple(_pk(valores[campo]) for campo in ("ciclo_escolar", "nivel", "carrera", "grado", "condicion"))


def _datos_regla(regla):
    return {campo: getattr(regla, campo) for campo in (
        "ciclo_escolar", "nivel", "carrera", "grado", "condicion", "obligatorio", "vigente",
    )}


def _estructura_academica():
    ciclo = CicloEscolar.objects.filter(anio=2027, activo=True).first()
    if ciclo is None:
        raise CommandError("Falta el ciclo escolar 2027 activo. No se modificó la configuración.")
    ofertas = list(OfertaAcademica.objects.disponibles().filter(ciclo_escolar=ciclo))
    claves = {(oferta.jornada.codigo, oferta.nivel.codigo, oferta.carrera.codigo if oferta.carrera_id else None, oferta.grado.codigo) for oferta in ofertas}
    esperadas = {(fila["jornada"], fila["nivel"], fila["carrera"], fila["grado"]) for fila in OFERTAS_2027}
    if len(ofertas) != 23 or claves != esperadas:
        raise CommandError("Las 23 ofertas disponibles de 2027 no coinciden con el catálogo académico. Revisa antes de cargar documentos.")
    niveles = {oferta.nivel.codigo: oferta.nivel for oferta in ofertas}
    grados = {(oferta.nivel.codigo, oferta.grado.codigo): oferta.grado for oferta in ofertas}
    return ciclo, ofertas, niveles, grados


def _reglas_iniciales(ciclo, niveles, grados):
    reglas = []

    def agregar(codigo, nivel=None, grado=None, condicion=RequisitoDocumental.Condicion.TODOS):
        reglas.append({"codigo_tipo": codigo, "datos": {
            "ciclo_escolar": ciclo, "nivel": niveles[nivel] if nivel else None,
            "carrera": None, "grado": grados[nivel, grado] if grado else None,
            "condicion": condicion,
            "obligatorio": True, "vigente": True,
        }, "existente": None})

    for codigo in ("certificado-nacimiento-estudiante", "dpi-encargado", "codigo-personal", "contrato-firmado"):
        agregar(codigo)
    for grado in ("kinder", "preparatoria"):
        agregar("certificacion-estudios-anteriores", "preprimaria", grado)
    for nivel in ("primaria", "basico", "diversificado"):
        agregar("certificacion-estudios-anteriores", nivel)
    agregar("diploma-nivel-anterior", condicion=RequisitoDocumental.Condicion.NUEVO)
    return reglas


def _plan_diploma_anterior(anteriores, ciclo, niveles, grados):
    """Reconoce exclusivamente las tres reglas iniciales, no una variante manual."""
    originales = []
    for nivel, grado in (("primaria", "primero"), ("basico", "primero"), ("diversificado", "cuarto")):
        valores = {
            "ciclo_escolar": ciclo, "nivel": niveles[nivel], "carrera": None,
            "grado": grados[nivel, grado], "condicion": RequisitoDocumental.Condicion.TODOS,
            "obligatorio": True, "vigente": True,
        }
        coincidencias = [fila for fila in anteriores if _alcance(_datos_regla(fila)) == _alcance(valores)]
        if len(coincidencias) != 1:
            return None
        original = coincidencias[0]
        esperado = {"tipo_documento": original.tipo_documento_id, **{campo: _pk(valor) for campo, valor in valores.items()}}
        if (
            original.version != 1 or original.anterior_id is not None or not original.vigente
            or not original.obligatorio or original.fecha_sustitucion is not None
            or original.sustituido_por_id is not None or original.configuracion != esperado
        ):
            return None
        originales.append(original)
    return originales if len(anteriores) == 3 else None


def construir_plan(*, actualizar_diploma=False):
    """Solo SELECT: compara configuraciones vigentes e históricas sin get_or_create."""
    ciclo, ofertas, niveles, grados = _estructura_academica()
    tipos_actuales = list(TipoDocumento.objects.all())
    por_codigo = {tipo.codigo: tipo for tipo in tipos_actuales}
    tipos, conflictos = [], []
    for definicion in DOCUMENTOS_2027:
        datos = {**definicion, "descripcion": "", "activo": True}
        tipo = por_codigo.get(datos["codigo"])
        nombre = " ".join(datos["nombre"].split()).casefold()
        if any(otro.codigo != datos["codigo"] and " ".join(otro.nombre.split()).casefold() == nombre for otro in tipos_actuales):
            conflictos.append(f"El documento {datos['codigo']} ya tiene un tipo con otro código.")
        if tipo:
            distintos = [campo for campo, valor in datos.items() if getattr(tipo, campo) != valor]
            if distintos:
                conflictos.append(f"El tipo {datos['codigo']} difiere en: {', '.join(distintos)}.")
        tipos.append({"datos": datos, "existente": tipo})

    reglas = _reglas_iniciales(ciclo, niveles, grados)
    esperadas = {(fila["codigo_tipo"], _alcance(fila["datos"])): fila for fila in reglas}
    anteriores = list(RequisitoDocumental.objects.filter(ciclo_escolar=ciclo).select_related(
        "tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado",
    ))
    diploma = [fila for fila in anteriores if fila.tipo_documento.codigo == "diploma-nivel-anterior"]
    legado = _plan_diploma_anterior(diploma, ciclo, niveles, grados) if diploma else None
    if legado and not actualizar_diploma:
        conflictos.append("El diploma conserva las tres reglas anteriores. Revisa --actualizar-diploma --dry-run y autoriza su actualización explícita.")
    versionar = []
    for regla in anteriores:
        if legado and actualizar_diploma and regla in legado:
            continue
        clave = regla.tipo_documento.codigo, _alcance(_datos_regla(regla))
        esperada = esperadas.get(clave)
        if not regla.vigente:
            continue
        if esperada is None:
            conflictos.append("Existe un requisito vigente de 2027 ajeno a las reglas iniciales; requiere revisión institucional.")
            continue
        if esperada["existente"] is not None:
            conflictos.append(f"Hay reglas vigentes duplicadas para {clave[0]}.")
            continue
        if not regla.obligatorio:
            conflictos.append(f"La obligatoriedad existente de {clave[0]} difiere de la solicitud inicial.")
        esperada["existente"] = regla
    for fila in reglas:
        if fila["existente"] is None:
            clave = fila["codigo_tipo"], _alcance(fila["datos"])
            if any((regla.tipo_documento.codigo, _alcance(_datos_regla(regla))) == clave for regla in anteriores):
                conflictos.append(f"Una regla histórica de {clave[0]} fue retirada; no se reactivará automáticamente.")
    regla_diploma = next(fila for fila in reglas if fila["codigo_tipo"] == "diploma-nivel-anterior")
    if legado and actualizar_diploma:
        if any(fila["existente"] is None for fila in tipos) or any(
            fila["existente"] is None for fila in reglas if fila is not regla_diploma
        ):
            conflictos.append("La actualización exige los seis tipos y las otras nueve reglas iniciales intactas.")
        # Retira primero los dos alcances que se solaparían con la regla general.
        # La identidad de la regla de Primaria continúa en su nueva versión.
        for original in legado[1:]:
            versionar.append({"anterior": original, "datos": {**_datos_regla(original), "vigente": False}})
        versionar.append({"anterior": legado[0], "datos": regla_diploma["datos"]})
        regla_diploma["versionar"] = True
    elif diploma and regla_diploma["existente"] is None:
        conflictos.append("El historial del diploma no coincide con las tres reglas iniciales ni con la nueva regla vigente; requiere revisión institucional.")
    if conflictos:
        raise CommandError("Conflicto de configuración:\n- " + "\n- ".join(dict.fromkeys(conflictos)) + "\nNo se aplicaron cambios.")
    return {
        "ciclo": ciclo, "ofertas": ofertas, "tipos": tipos, "reglas": reglas,
        "crear_tipos": sum(fila["existente"] is None for fila in tipos),
        "crear_reglas": sum(fila["existente"] is None and not fila.get("versionar") for fila in reglas),
        "versionar": versionar,
    }


def seleccionar_autoridad(actor_id=None, *, bloquear=False):
    """No crea cuentas ni eleva privilegios; exige autoridad vigente en ambos ámbitos."""
    cuentas = get_user_model().objects.filter(
        is_active=True, is_staff=False, is_superuser=False, debe_cambiar_password=False,
    ).order_by("pk")
    if actor_id is not None:
        cuentas = cuentas.filter(pk=actor_id)
    elegibles = [cuenta for cuenta in cuentas if (
        puede_configurar_requisitos(cuenta, "ACADEMICO")
        and puede_configurar_requisitos(cuenta, "ADMINISTRATIVO")
    )]
    if len(elegibles) != 1:
        raise CommandError("Indica --actor-id de una cuenta institucional de Dirección autorizada; debe existir una única cuenta elegible para la selección automática.")
    actor = elegibles[0]
    if bloquear:
        actor = get_user_model().objects.select_for_update().get(pk=actor.pk)
        if not all(puede_configurar_requisitos(actor, ambito) for ambito in ("ACADEMICO", "ADMINISTRATIVO")):
            raise CommandError("La cuenta seleccionada ya no tiene autoridad para configurar el catálogo.")
    return actor
