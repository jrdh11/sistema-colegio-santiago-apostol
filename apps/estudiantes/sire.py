"""Precarga privada de antecedentes SIRE, sin crear matrículas ni pagos."""

import hashlib
import re
import unicodedata
from zipfile import BadZipFile
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.core import signing
from django.core.paginator import Paginator
from django.db import IntegrityError, models, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.permissions import has_institutional_permission, institutional_permission_required
from .models import Estudiante, ImportacionSIRE, RegistroSIRE
from .sire_pdf import CORRESPONDENCIA as CORRESPONDENCIA_PDF, leer_pdf_sire
from .sire_grados import carrera_sire, clave, dividir_apellidos, nombre_presentacion, procedencia_y_sugerencia


CAMPOS = ("nombres", "primer_apellido", "segundo_apellido", "apellidos_originales", "fecha_nacimiento", "codigo_personal", "sexo", "nivel_2026", "grado_2026", "carrera_2026", "ciclo_procedencia", "pagina_origen", "numero_origen", "codigo_fuente_pendiente", "cui_estudiante", "establecimiento_2026", "incidencia_lectura")
MAX_BYTES = 5 * 1024 * 1024
MAX_FILAS = 3000
SELECCION_SALT = "estudiantes.sire.seleccion.v1"
INCIDENCIA_PDF = re.compile(r"(?=Fila \d+ de p[aá]gina \d+:)", re.I)


def _incidencias_lectura(texto, *, revisar_nombres=False):
    partes = [parte.strip() for parte in INCIDENCIA_PDF.split(texto or "") if parte.strip()]
    return [parte for parte in partes if not (revisar_nombres and any(
            palabra in parte.casefold() for palabra in ("nombre", "apellido"))
            and "fecha" not in parte.casefold() and "cui" not in parte.casefold())]


def _incidencia_nombres(datos):
    return len(_incidencias_lectura(datos.get("incidencia_lectura", ""), revisar_nombres=True)) < len(
        _incidencias_lectura(datos.get("incidencia_lectura", "")))


def _motivos_no_seleccionable(registro):
    datos = registro.datos
    motivos = []
    if not registro.codigo_personal or datos.get("codigo_fuente_pendiente"):
        motivos.append("Falta un código personal SIRE verificable.")
    if not datos.get("nombres"):
        motivos.append("Faltan nombres verificados.")
    if not (datos.get("primer_apellido") or datos.get("apellidos_originales")):
        motivos.append("Faltan apellidos verificados.")
    try:
        fecha = date.fromisoformat(datos.get("fecha_nacimiento") or "")
        if fecha > timezone.localdate():
            raise ValueError
    except (TypeError, ValueError):
        motivos.append("Falta una fecha de nacimiento válida.")
    cui = (datos.get("cui_estudiante") or "").strip()
    if cui and not _cui_valido(cui):
        motivos.append("El CUI extraído requiere revisión.")
    motivos.extend(_incidencias_lectura(datos.get("incidencia_lectura", "")))
    motivos.extend(inc for inc in registro.incidencias if inc.startswith((
        "Los apellidos separados no coinciden", "La corrección de apellidos ya no coincide")))
    return motivos


def _cui_valido(valor):
    return bool(valor and len(valor) == 13 and valor.isascii() and valor.isdigit())


def _texto(celda):
    if celda is None:
        return ""
    if isinstance(celda, (date, datetime)):
        return celda.date().isoformat() if isinstance(celda, datetime) else celda.isoformat()
    return str(celda).strip()[:500]


def leer_xlsx(archivo):
    from openpyxl import load_workbook

    if not archivo.name.lower().endswith(".xlsx") or archivo.size > MAX_BYTES or archivo.size == 0:
        raise ValidationError("Selecciona un XLSX de hasta 5 MiB.")
    try:
        libro = load_workbook(archivo, read_only=True, data_only=True, keep_links=False)
        if len(libro.sheetnames) != 1:
            raise ValidationError("Selecciona un archivo con una sola hoja para revisar sus columnas.")
        hoja = libro.active
        filas = hoja.iter_rows(values_only=True)
        encabezados = [_texto(c) for c in next(filas)]
        if not encabezados or len(encabezados) > 40 or not any(encabezados):
            raise ValidationError("No se pudo identificar una fila de encabezados válida.")
        datos = []
        for numero, fila in enumerate(filas, start=2):
            if numero > MAX_FILAS + 1:
                raise ValidationError("El archivo excede 3000 filas; divídelo antes de cargarlo.")
            valores = [_texto(c) for c in fila[:len(encabezados)]]
            if any(valores):
                datos.append({"fila": numero, "valores": valores})
        if not datos:
            raise ValidationError("El archivo no contiene registros.")
        return encabezados, datos
    except (OSError, ValueError, TypeError, StopIteration, BadZipFile) as error:
        raise ValidationError("No se pudo leer el XLSX de forma fiable.") from error
    finally:
        if "libro" in locals():
            libro.close()


def mapear(fila, correspondencia):
    valores = fila["valores"]
    return {campo: valores[indice] if indice < len(valores) else "" for campo, indice in correspondencia.items()}


def _apellidos_fuente(datos):
    return " ".join((datos.get("apellidos_originales") or " ".join(
        (datos.get("primer_apellido", ""), datos.get("segundo_apellido", "")))).split())


def _mismos_apellidos(primero, segundo, originales):
    unidos = " ".join((primero, segundo))
    normalizar = lambda texto: unicodedata.normalize("NFC", " ".join(texto.split())).casefold()
    return normalizar(unidos) == normalizar(originales)


def validar_correspondencia(encabezados, propuesta):
    resultado = {}
    for campo in CAMPOS:
        indice = propuesta.get(campo, "")
        if indice == "":
            continue
        try:
            indice = int(indice)
        except (TypeError, ValueError) as error:
            raise ValidationError("La correspondencia de columnas no es válida.") from error
        if indice < 0 or indice >= len(encabezados) or indice in resultado.values():
            raise ValidationError("Cada campo debe corresponder a una columna distinta del archivo.")
        resultado[campo] = indice
    if "nombres" not in resultado or not ({"primer_apellido", "apellidos_originales"} & resultado.keys()):
        raise ValidationError("Selecciona nombres y al menos una columna de apellidos sin dividirlos por espacios.")
    return resultado


def evaluar_filas(lote):
    mapeadas = []
    originales_por_fila = {fila["fila"]: mapear(fila, lote.correspondencia) for fila in lote.filas}
    for fila in lote.filas:
        datos = originales_por_fila[fila["fila"]].copy()
        originales = _apellidos_fuente(datos)
        datos["apellidos_originales"] = originales
        revision_identidad = fila.get("revision_identidad")
        if revision_identidad:
            actual = revision_identidad["actual"]
            datos.update({campo: actual[campo] for campo in ("nombres", "primer_apellido", "segundo_apellido")})
            datos["incidencia_lectura"] = " ".join(_incidencias_lectura(
                datos.get("incidencia_lectura"), revisar_nombres=True))
            datos["revision_identidad"] = revision_identidad
        automatico = dividir_apellidos(originales)
        correccion = fila.get("apellidos_revisados")
        pendiente = automatico[2]
        incidencia_apellidos = ""
        if revision_identidad:
            pendiente = False
        elif correccion:
            primero = correccion.get("primer_apellido", "")
            segundo = correccion.get("segundo_apellido", "")
            if _mismos_apellidos(primero, segundo, originales):
                datos["primer_apellido"], datos["segundo_apellido"] = primero, segundo
                pendiente = False
            else:
                incidencia_apellidos = "La corrección de apellidos ya no coincide con el texto original."
                datos["primer_apellido"] = datos["segundo_apellido"] = ""
        elif not datos.get("primer_apellido") and not pendiente:
            datos["primer_apellido"], datos["segundo_apellido"] = automatico[:2]
        elif datos.get("primer_apellido") and not _mismos_apellidos(
                datos["primer_apellido"], datos.get("segundo_apellido", ""), originales):
            incidencia_apellidos = "Los apellidos separados no coinciden con el texto original."
            datos["primer_apellido"] = datos["segundo_apellido"] = ""
        mapeadas.append((fila["fila"], datos, originales, automatico, pendiente, incidencia_apellidos))
    codigos = {datos.get("codigo_personal", "").strip().upper() for _, datos, *_ in mapeadas}
    codigos.discard("")
    registrados = set(Estudiante.objects.filter(codigo_personal__in=codigos).values_list("codigo_personal", flat=True))
    registrados.update(RegistroSIRE.objects.filter(codigo_personal__in=codigos).values_list("codigo_personal", flat=True))
    cuis = {datos.get("cui_estudiante", "").strip() for _, datos, *_ in mapeadas
            if _cui_valido(datos.get("cui_estudiante", "").strip())}
    cuis.discard("")
    cuis_registrados = set(Estudiante.objects.filter(cui__in=cuis).values_list("cui", flat=True))
    cuis_registrados.update(RegistroSIRE.objects.filter(datos__cui_estudiante__in=cuis).values_list("datos__cui_estudiante", flat=True))
    vistos = set()
    cuis_vistos = set()
    evaluados = []
    for numero, datos, originales, automatico, pendiente, incidencia_apellidos in mapeadas:
        codigo = datos.get("codigo_personal", "").strip().upper()
        cui = datos.get("cui_estudiante", "").strip()
        incidencias = []
        codigo_duplicado = bool(codigo and (codigo in vistos or codigo in registrados))
        cui_duplicado = bool(_cui_valido(cui) and (cui in cuis_vistos or cui in cuis_registrados))
        omitido = codigo_duplicado or cui_duplicado
        if cui_duplicado:
            incidencias.append("CUI del estudiante duplicado; se omitirá.")
        if cui and not _cui_valido(cui):
            incidencias.append("CUI del estudiante sin trece dígitos; requiere revisión.")
        if codigo:
            vistos.add(codigo)
        if _cui_valido(cui):
            cuis_vistos.add(cui)
        if codigo_duplicado:
            incidencias.append("Código personal duplicado; se omitirá.")
        if not codigo:
            incidencias.append("Sin código personal verificable; no se vincula automáticamente.")
        if not datos.get("nombres"):
            incidencias.append("Nombres pendientes.")
        incidencias.extend(_incidencias_lectura(datos.get("incidencia_lectura")))
        if clave(datos.get("nivel_2026")) == "DIVERSIFICADO" and not carrera_sire(datos.get("carrera_2026")):
            incidencias.append("Carrera SIRE sin correspondencia verificable; seleccionar manualmente la oferta 2027.")
        if not (datos.get("primer_apellido") or datos.get("apellidos_originales")):
            incidencias.append("Apellidos pendientes.")
        fecha = datos.get("fecha_nacimiento")
        try:
            if fecha:
                date.fromisoformat(fecha)
            else:
                incidencias.append("Fecha de nacimiento pendiente.")
        except ValueError:
            incidencias.append("Fecha de nacimiento sin formato ISO fiable.")
        if incidencia_apellidos:
            incidencias.append(incidencia_apellidos)
        elif pendiente and originales and not datos.get("primer_apellido"):
            incidencias.append("Apellidos pendientes de revisión.")
        evaluados.append({"fila": numero, "datos": datos, "codigo": codigo,
                          "omitido": omitido, "incidencias": incidencias,
                          "apellidos_originales": originales,
                          "nombres_originales": originales_por_fila[numero].get("nombres", ""),
                          "nombres_edicion": datos.get("nombres", ""),
                          "revision_identidad": bool(revision_identidad),
                          "revisable_nombres": _incidencia_nombres(originales_por_fila[numero]) or bool(revision_identidad),
                          "primer_apellido": datos.get("primer_apellido") or automatico[0],
                          "segundo_apellido": datos.get("segundo_apellido") or (automatico[1] if not datos.get("primer_apellido") else ""),
                          "revision_apellidos": bool(incidencia_apellidos or pendiente and not datos.get("primer_apellido"))})
    return evaluados


def guardar_apellidos(importacion, actor, pagina, enviados, *, obligatorio=False):
    """Valida y guarda de forma atómica las correcciones de la página visible."""
    with transaction.atomic():
        lote = ImportacionSIRE.objects.select_for_update().get(pk=importacion.pk)
        if lote.creada_por_id != actor.pk or lote.estado != "BORRADOR" or not lote.correspondencia:
            raise ValidationError("Este borrador ya no admite correcciones.")
        try:
            numero_pagina = int(pagina)
        except (TypeError, ValueError) as error:
            raise ValidationError("Selecciona una página válida del archivo.") from error
        evaluados = evaluar_filas(lote)
        paginador = Paginator(evaluados, 25)
        if numero_pagina < 1 or numero_pagina > paginador.num_pages:
            raise ValidationError("Selecciona una página válida del archivo.")
        pagina_actual = paginador.page(numero_pagina)
        campos = {clave for clave in enviados if clave.startswith(("nombres_", "primer_apellido_", "segundo_apellido_", "verificado_"))}
        if not campos and not obligatorio:
            return lote
        esperados = {f"{prefijo}_{fila['fila']}" for fila in pagina_actual if fila["apellidos_originales"] or fila["revisable_nombres"]
                     for prefijo in ("primer_apellido", "segundo_apellido")}
        esperados.update(f"nombres_{fila['fila']}" for fila in pagina_actual if fila["revisable_nombres"])
        verificaciones = {f"verificado_{fila['fila']}" for fila in pagina_actual if fila["revisable_nombres"]}
        if not esperados.issubset(campos) or campos - esperados - verificaciones or any(
                len(enviados.getlist(campo)) != 1 for campo in campos):
            raise ValidationError("La página de correcciones está incompleta o contiene filas ajenas.")
        por_fila = {fila["fila"]: fila for fila in lote.filas}
        for fila in pagina_actual:
            originales = fila["apellidos_originales"]
            if not originales and not fila["revisable_nombres"]:
                continue
            primero = " ".join(enviados[f"primer_apellido_{fila['fila']}"].split())
            segundo = " ".join(enviados[f"segundo_apellido_{fila['fila']}"].split())
            destino = por_fila[fila["fila"]]
            if fila["revisable_nombres"]:
                nombres = " ".join(enviados[f"nombres_{fila['fila']}"].split())
                if not nombres or len(nombres) > 120 or not any(c.isalpha() for c in nombres):
                    raise ValidationError(f"Fila {fila['fila']}, Nombres: escribe un valor válido de hasta 120 caracteres.")
                if not primero or len(primero) > 120 or not any(c.isalpha() for c in primero):
                    raise ValidationError(f"Fila {fila['fila']}, Primer apellido: escribe un valor válido de hasta 120 caracteres.")
                if len(segundo) > 120 or len(f"{primero} {segundo}".strip()) > 120:
                    raise ValidationError(f"Fila {fila['fila']}, Segundo apellido: revisa la longitud de los apellidos.")
                anterior = destino.get("revision_identidad")
                actual = {"nombres": nombres, "primer_apellido": primero, "segundo_apellido": segundo}
                if anterior and anterior["actual"] == actual:
                    continue
                if enviados.get(f"verificado_{fila['fila']}") != "on":
                    raise ValidationError(f"Fila {fila['fila']}: confirma que Nombres y Apellidos se verificaron contra el PDF SIRE original.")
                originales_fila = mapear(destino, lote.correspondencia)
                evento = {"actual": actual, "actor_id": actor.pk, "fecha": timezone.now().isoformat(),
                          "verificado_con_pdf": True}
                destino["revision_identidad"] = {
                    "originales": anterior["originales"] if anterior else {
                        "nombres": originales_fila.get("nombres", ""),
                        "apellidos": _apellidos_fuente(originales_fila),
                        "incidencia_lectura": originales_fila.get("incidencia_lectura", "")},
                    **evento, "historial": [*(anterior.get("historial", []) if anterior else []), evento]}
                destino.pop("apellidos_revisados", None)
                continue
            if not primero:
                raise ValidationError(f"Fila {fila['fila']}, Primer apellido: este campo es obligatorio.")
            if not _mismos_apellidos(primero, segundo, originales):
                raise ValidationError(f"Fila {fila['fila']}, Primer y Segundo apellido: deben reproducir exactamente el texto original.")
            originales_separados = mapear(destino, lote.correspondencia)
            originales_separados = tuple(" ".join((originales_separados.get(campo) or "").split())
                                         for campo in ("primer_apellido", "segundo_apellido"))
            if (primero, segundo) == dividir_apellidos(originales)[:2] or (
                    originales_separados[0] and (primero, segundo) == originales_separados):
                destino.pop("apellidos_revisados", None)
            else:
                if len(primero) > 120 or len(segundo) > 120:
                    raise ValidationError(f"Fila {fila['fila']}: cada apellido debe tener como máximo 120 caracteres.")
                destino["apellidos_revisados"] = {"primer_apellido": primero, "segundo_apellido": segundo}
        lote.save(update_fields=["filas"])
        return lote


def confirmar_importacion(importacion, actor):
    with transaction.atomic():
        lote = ImportacionSIRE.objects.select_for_update().get(pk=importacion.pk)
        if lote.creada_por_id != actor.pk:
            raise ValidationError("Este archivo pertenece a otra sesión de trabajo.")
        if lote.estado == "CONFIRMADA":
            return lote
        if not lote.correspondencia:
            raise ValidationError("Revisa la correspondencia de columnas antes de confirmar.")
        importados = omitidos = errores = 0
        registros = []
        for fila in evaluar_filas(lote):
            if fila["omitido"]:
                omitidos += 1
                continue
            if fila["incidencias"]:
                errores += 1
            registros.append(RegistroSIRE(importacion=lote, fila=fila["fila"], datos=fila["datos"],
                                        incidencias=fila["incidencias"], codigo_personal=fila["codigo"]))
            importados += 1
        RegistroSIRE.objects.bulk_create(registros, batch_size=200)
        models.QuerySet(model=ImportacionSIRE).filter(pk=lote.pk, estado="BORRADOR").update(
            estado="CONFIRMADA", confirmada_en=timezone.now(), importados=importados,
            omitidos=omitidos, errores=errores, filas=[])
        lote.refresh_from_db()
        return lote


def revisar_identidad_confirmada(registro, actor, nombres, primero, segundo, confirmado):
    """Rectifica una extracción nominal sin alterar la fuente ni otros identificadores."""
    if confirmado != "on":
        raise ValidationError("Confirma que verificaste la identidad contra el documento SIRE original.")
    valores = {"nombres": " ".join(nombres.split()), "primer_apellido": " ".join(primero.split()),
               "segundo_apellido": " ".join(segundo.split())}
    if (not valores["nombres"] or not valores["primer_apellido"] or
            any(len(valor) > 120 for valor in valores.values()) or
            len(" ".join((valores["primer_apellido"], valores["segundo_apellido"])).strip()) > 120 or
            not all(any(c.isalpha() for c in valores[campo]) for campo in ("nombres", "primer_apellido"))):
        raise ValidationError("Revisa Nombres, Primer apellido y Segundo apellido; deben ser válidos.")
    with transaction.atomic():
        actual = RegistroSIRE.objects.select_for_update().select_related("importacion").get(pk=registro.pk)
        if actual.importacion.estado != "CONFIRMADA" or actual.estudiante_id:
            raise ValidationError("Este antecedente ya no admite revisión de identidad.")
        datos = actual.datos.copy()
        if not _incidencia_nombres(datos):
            raise ValidationError("El antecedente no tiene una incidencia nominal pendiente.")
        anterior = datos.get("revision_identidad")
        evento = {"actual": valores, "actor_id": actor.pk, "fecha": timezone.now().isoformat(),
                  "verificado_con_pdf": True}
        datos["revision_identidad"] = {
            "originales": anterior["originales"] if anterior else {
                "nombres": datos.get("nombres", ""),
                "apellidos": datos.get("apellidos_originales") or " ".join(
                    (datos.get("primer_apellido", ""), datos.get("segundo_apellido", ""))).strip(),
                "incidencia_lectura": datos.get("incidencia_lectura", "")},
            **evento, "historial": [*(anterior.get("historial", []) if anterior else []), evento]}
        incidencia_original = datos.get("incidencia_lectura", "")
        datos.update(valores)
        datos["incidencia_lectura"] = " ".join(_incidencias_lectura(
            incidencia_original, revisar_nombres=True))
        actual.datos = datos
        pendientes = []
        for incidencia in actual.incidencias:
            if incidencia not in ("Nombres pendientes.", "Apellidos pendientes.", "Apellidos pendientes de revisión."):
                pendientes.extend(_incidencias_lectura(incidencia, revisar_nombres=True))
        actual.incidencias = list(dict.fromkeys(pendientes))
        actual.save(update_fields=["datos", "incidencias"])
        return actual


def validar_seleccion(*, actor, seleccion, token, datos):
    try:
        firma = signing.loads(seleccion, salt=SELECCION_SALT, max_age=7200)
        if firma["actor"] != actor.pk or firma["token"] != str(token):
            raise ValueError
        registro = RegistroSIRE.objects.get(pk=firma["registro"], importacion__estado="CONFIRMADA",
                                            estudiante__isnull=True, codigo_personal=firma["codigo"])
        if _motivos_no_seleccionable(registro):
            raise ValueError
        originales = registro.datos
        for campo in ("nombres", "primer_apellido", "segundo_apellido", "fecha_nacimiento", "codigo_personal", "sexo"):
            esperado = originales.get(campo)
            recibido = datos.get(campo)
            if esperado and " ".join(str(recibido or "").split()).casefold() != " ".join(str(esperado).split()).casefold():
                raise ValueError
        if not originales.get("primer_apellido") and originales.get("apellidos_originales"):
            apellidos_confirmados = " ".join(" ".join(str(datos.get(campo) or "").split())
                                            for campo in ("primer_apellido", "segundo_apellido")).strip()
            apellidos_originales = " ".join(originales["apellidos_originales"].split())
            if apellidos_confirmados.casefold() != apellidos_originales.casefold():
                raise ValueError
        if _cui_valido(originales.get("cui_estudiante", "")) and datos.get("cui") != originales["cui_estudiante"]:
            raise ValueError
        return registro
    except (signing.BadSignature, KeyError, ValueError, TypeError, RegistroSIRE.DoesNotExist) as error:
        raise ValidationError({"sire_seleccion": "Selecciona de nuevo el antecedente SIRE; los datos identificables cambiaron."}) from error


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def importar(request):
    importacion = None
    error = ""
    aviso_lote = ""
    pagina_destino = None
    referencia = request.GET.get("lote") or request.POST.get("lote")
    if referencia:
        importacion = get_object_or_404(ImportacionSIRE, identificador=referencia, creada_por=request.user)
    if request.method == "POST":
        try:
            accion = request.POST.get("accion")
            if accion == "CARGAR" and not importacion:
                archivo = request.FILES.get("archivo")
                if not archivo:
                    raise ValidationError("Selecciona un archivo XLSX o PDF SIRE.")
                contenido = archivo.read(MAX_BYTES + 1)
                if len(contenido) > MAX_BYTES:
                    raise ValidationError("El archivo excede 5 MiB.")
                huella = hashlib.sha256(contenido).hexdigest()
                importacion = ImportacionSIRE.objects.filter(sha256=huella).first()
                if importacion and importacion.creada_por_id != request.user.pk:
                    importacion = None
                    raise ValidationError("No se pudo crear un lote con este archivo. Solicita revisión autorizada.")
                if importacion:
                    aviso_lote = ("Se recuperó el borrador existente para continuar la revisión." if importacion.estado == "BORRADOR"
                                  else "El archivo ya fue confirmado; consulta el estado de su lote.")
                else:
                    archivo.seek(0)
                    es_pdf = archivo.name.lower().endswith(".pdf")
                    encabezados, filas = (leer_pdf_sire(archivo, max_bytes=MAX_BYTES, max_filas=MAX_FILAS)
                                          if es_pdf else leer_xlsx(archivo))
                    try:
                        with transaction.atomic():
                            importacion = ImportacionSIRE.objects.create(nombre_archivo=archivo.name[:255],
                                sha256=huella, encabezados=encabezados, filas=filas, creada_por=request.user,
                                correspondencia=CORRESPONDENCIA_PDF if es_pdf else {})
                    except IntegrityError as exc:
                        importacion = ImportacionSIRE.objects.filter(sha256=huella, creada_por=request.user).first()
                        if not importacion:
                            raise ValidationError("No se pudo crear un lote con este archivo. Solicita revisión autorizada.") from exc
                        aviso_lote = ("Se recuperó el borrador existente para continuar la revisión." if importacion.estado == "BORRADOR"
                                      else "El archivo ya fue confirmado; consulta el estado de su lote.")
            elif accion == "MAPEAR" and importacion and importacion.estado == "BORRADOR" and not importacion.nombre_archivo.lower().endswith(".pdf"):
                propuesta = {campo: request.POST.get(campo, "") for campo in CAMPOS}
                correspondencia = validar_correspondencia(importacion.encabezados, propuesta)
                with transaction.atomic():
                    bloqueado = ImportacionSIRE.objects.select_for_update().get(pk=importacion.pk)
                    if bloqueado.estado != "BORRADOR":
                        raise ValidationError("Este archivo ya fue confirmado.")
                    filas = bloqueado.filas
                    if correspondencia != bloqueado.correspondencia:
                        if any(fila.get("revision_identidad") for fila in filas):
                            raise ValidationError("Este borrador ya contiene identidades revisadas; conserva la correspondencia o solicita una revisión institucional.")
                        filas = [{clave: valor for clave, valor in fila.items() if clave != "apellidos_revisados"}
                                 for fila in filas]
                    models.QuerySet(model=ImportacionSIRE).filter(pk=bloqueado.pk).update(
                        correspondencia=correspondencia, filas=filas)
                importacion.refresh_from_db()
            elif accion == "GUARDAR_APELLIDOS" and importacion:
                importacion = guardar_apellidos(importacion, request.user, request.POST.get("pagina", "1"),
                    request.POST, obligatorio=True)
                pagina_destino = request.GET.get("ir_a")
            elif accion == "CONFIRMAR" and importacion:
                if request.POST.get("confirmar") != "on":
                    raise ValidationError("Confirma explícitamente la importación de antecedentes.")
                with transaction.atomic():
                    if importacion.estado == "BORRADOR":
                        importacion = guardar_apellidos(importacion, request.user, request.POST.get("pagina", "1"), request.POST)
                    importacion = confirmar_importacion(importacion, request.user)
            else:
                raise ValidationError("Acción no válida.")
        except ValidationError as exc:
            error = "; ".join(exc.messages)
    evaluados = evaluar_filas(importacion) if importacion and importacion.correspondencia and importacion.estado == "BORRADOR" else []
    pagina_solicitada = (((pagina_destino if not error else None) or request.POST.get("pagina"))
        if request.method == "POST" else request.GET.get("pagina"))
    pagina_obj = Paginator(evaluados, 25).get_page(pagina_solicitada or 1) if evaluados else None
    muestra = pagina_obj.object_list if pagina_obj else []
    if error and request.method == "POST" and request.POST.get("accion") in ("GUARDAR_APELLIDOS", "CONFIRMAR"):
        for fila in muestra:
            numero = fila["fila"]
            if fila["revisable_nombres"]:
                fila["nombres_edicion"] = request.POST.get(f"nombres_{numero}", fila["datos"].get("nombres", ""))
            for campo in ("primer_apellido", "segundo_apellido"):
                fila[campo] = request.POST.get(f"{campo}_{numero}", fila[campo])
    return render(request, "estudiantes/importar_sire.html", {
        "lote": importacion, "campos": CAMPOS, "muestra": muestra, "pagina_obj": pagina_obj,
        "total_filas": len(evaluados), "error": error, "aviso_lote": aviso_lote,
        "pdf_fijo": bool(importacion and importacion.nombre_archivo.lower().endswith(".pdf")),
        "conteo_omitidos": sum(f["omitido"] for f in evaluados),
        "conteo_incidencias": sum(bool(f["incidencias"]) and not f["omitido"] for f in evaluados),
    })


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def revisar_registro(request, registro_id):
    registro = get_object_or_404(RegistroSIRE.objects.select_related("importacion"),
                                 pk=registro_id, importacion__estado="CONFIRMADA")
    error = ""
    if request.method == "POST":
        try:
            registro = revisar_identidad_confirmada(registro, request.user,
                request.POST.get("nombres", ""), request.POST.get("primer_apellido", ""),
                request.POST.get("segundo_apellido", ""), request.POST.get("confirmar_verificacion"))
        except ValidationError as exc:
            error = "; ".join(exc.messages)
        else:
            return render(request, "estudiantes/revisar_sire.html", {
                "registro": registro, "guardado": True, "error": "",
                "originales": registro.datos["revision_identidad"]["originales"]})
    return render(request, "estudiantes/revisar_sire.html", {
        "registro": registro, "guardado": False, "error": error,
        "originales": registro.datos.get("revision_identidad", {}).get("originales") or {
            "nombres": registro.datos.get("nombres", ""),
            "apellidos": registro.datos.get("apellidos_originales", ""),
            "incidencia_lectura": registro.datos.get("incidencia_lectura", "")},
        "revisable": _incidencia_nombres(registro.datos) and not registro.estudiante_id,
    })


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_http_methods(("GET",))
def buscar_precarga(request):
    query = request.GET.get("q", "").strip()
    token = request.GET.get("token", "")
    if set(request.GET) - {"q", "token"} or len(query) < 3 or len(query) > 100 or len(token) > 40:
        return JsonResponse({"resultados": []}, status=400)
    filas = RegistroSIRE.objects.filter(importacion__estado="CONFIRMADA", estudiante__isnull=True)
    filas = filas.filter(models.Q(codigo_personal__icontains=query) | models.Q(datos__nombres__icontains=query)
        | models.Q(datos__primer_apellido__icontains=query) | models.Q(datos__segundo_apellido__icontains=query)
        | models.Q(datos__apellidos_originales__icontains=query)).order_by("pk")[:10]
    existentes = Estudiante.objects.filter(models.Q(nombres__icontains=query) | models.Q(apellidos__icontains=query)
        | models.Q(codigo_personal__icontains=query)).order_by("pk")[:10]
    previos = [{"tipo": "EXPEDIENTE", "nombres": e.nombres, "apellidos": e.apellidos,
        "codigo": e.codigo_personal or e.codigo_expediente, "expediente": str(e.numero_expediente),
        "seleccionable": True} for e in existentes]
    from apps.academico.models import OfertaAcademica
    ofertas = list(OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027, tarifas__activo=True).distinct())
    precarga = []
    puede_revisar = has_institutional_permission(request.user, "usuarios.autorizar_correcciones_inscripcion")
    for f in filas:
        datos = f.datos
        apellidos = (" ".join((datos.get("primer_apellido", ""), datos.get("segundo_apellido", ""))).strip()
            if datos.get("revision_identidad") else datos.get("apellidos_originales") or
            " ".join((datos.get("primer_apellido", ""), datos.get("segundo_apellido", ""))).strip())
        primero, segundo, revisar = (dividir_apellidos(apellidos) if not datos.get("primer_apellido") else
            (datos.get("primer_apellido"), datos.get("segundo_apellido", ""), False))
        primero, segundo = nombre_presentacion(primero), nombre_presentacion(segundo)
        interpretacion = procedencia_y_sugerencia(datos)
        establecimiento_2026 = (datos.get("establecimiento_2026") or "").strip() if datos.get("ciclo_procedencia") == "2026" else ""
        estudia_en_colegio = clave(establecimiento_2026) in (
            "COLEGIO SANTIAGO APOSTOL", "COLEGIO PRIVADO MIXTO SANTIAGO APOSTOL")
        compatibles = [oferta for oferta in ofertas if interpretacion and interpretacion["nivel"]
            and oferta.nivel.codigo == interpretacion["nivel"] and oferta.grado.codigo == interpretacion["grado"]
            and (oferta.carrera.codigo if oferta.carrera_id else None) == interpretacion["carrera"]]
        if not interpretacion:
            recomendacion = "No se pudo verificar el grado o la carrera SIRE. Selecciona manualmente la oferta de 2027."
        elif not interpretacion["grado"]:
            recomendacion = ("Después de Tercero Básico debes elegir la carrera de Diversificado."
                if interpretacion["nivel_anterior"] == "basico" else
                "Este es el último grado de la carrera; selecciona manualmente una oferta si corresponde.")
        elif len(compatibles) == 1:
            oferta = compatibles[0]
            carrera = f" de {oferta.carrera.nombre}" if oferta.carrera_id else ""
            recomendacion = (f"Sugerencia 2027: {oferta.grado.nombre} de {oferta.nivel.nombre}{carrera}, "
                f"jornada {oferta.jornada.nombre}. Verifica la situación académica antes de inscribir.")
        elif compatibles:
            oferta = compatibles[0]
            carrera = f" de {oferta.carrera.nombre}" if oferta.carrera_id else ""
            recomendacion = (f"Hay varias ofertas de 2027 para {oferta.grado.nombre} de {oferta.nivel.nombre}{carrera}. "
                "Selecciona y verifica la jornada manualmente.")
        else:
            recomendacion = "No hay oferta activa de 2027 para el grado y carrera sugeridos. Selecciona y verifica la oferta manualmente."
        motivos = _motivos_no_seleccionable(f)
        precarga.append({"tipo": "SIRE", "id": f.pk, "nombres": nombre_presentacion(datos.get("nombres")),
            "primer_apellido": primero, "segundo_apellido": segundo, "apellidos": nombre_presentacion(apellidos),
            "revisar_apellidos": revisar, "fecha_nacimiento": datos.get("fecha_nacimiento", ""),
            "sexo": datos.get("sexo", ""), "cui": datos.get("cui_estudiante", "") if _cui_valido(datos.get("cui_estudiante", "")) else "",
            "nivel_2026": datos.get("nivel_2026", ""), "grado_2026": datos.get("grado_2026", ""),
            "grado_csa_2026": ({"prekinder": "Prekínder", "kinder": "Kinder", "preparatoria": "Preparatoria"}.get(interpretacion["grado_anterior"])
                if interpretacion and interpretacion["nivel_anterior"] == "preprimaria" else ""),
            "carrera_2026": datos.get("carrera_2026", ""), "oferta_sugerida": compatibles[0].pk if len(compatibles) == 1 else None,
            "recomendacion": recomendacion,
            "estudia_en_colegio": estudia_en_colegio,
            "establecimiento_origen": establecimiento_2026,
            "tipo_establecimiento": "PRIVADO" if estudia_en_colegio else "",
            "codigo": f.codigo_personal, "seleccionable": not motivos,
            "motivo_no_seleccionable": " ".join(motivos),
            "revision_url": reverse("inscripciones:revisar_sire", kwargs={"registro_id": f.pk})
                if motivos and puede_revisar and _incidencia_nombres(datos) else "",
            "seleccion": signing.dumps({"actor": request.user.pk, "token": token, "registro": f.pk,
                "codigo": f.codigo_personal}, salt=SELECCION_SALT) if f.codigo_personal else ""})
    return JsonResponse({"resultados": (previos + precarga)[:10]})
