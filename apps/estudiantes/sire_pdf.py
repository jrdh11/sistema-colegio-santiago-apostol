"""Extracción tabular del reporte SIRE 2026, sin OCR ni inferencias académicas."""

import re
import unicodedata
from datetime import datetime

from django.core.exceptions import ValidationError


ENCABEZADOS = (
    "Nombres", "Apellidos originales", "Fecha de nacimiento", "Código personal",
    "Sexo", "Nivel 2026", "Grado 2026", "Carrera 2026", "Ciclo de procedencia",
    "Página PDF", "Número de fila PDF", "Código pendiente en fuente", "CUI del estudiante", "Establecimiento 2026", "Incidencia de lectura",
)
CORRESPONDENCIA = dict(zip((
    "nombres", "apellidos_originales", "fecha_nacimiento", "codigo_personal", "sexo",
    "nivel_2026", "grado_2026", "carrera_2026", "ciclo_procedencia",
    "pagina_origen", "numero_origen", "codigo_fuente_pendiente", "cui_estudiante", "establecimiento_2026", "incidencia_lectura",
), range(len(ENCABEZADOS))))
FILA = re.compile(r"^\s*(\d{1,3})\s+([A-Z0-9]{7}|PEND[A-Z0-9]{6,12})(?:\s+(.*))?$", re.I)
FECHA = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")
GRADO = re.compile(r"Grado:\s*(PÁRVULOS\s+[123]|PRIMERO|SEGUNDO|TERCERO|CUARTO|QUINTO|SEXTO)(?:\s+BASICO)?\b", re.I)
CARRERA = re.compile(r"Carrera:\s*(\d{3})\s*-\s*(.*?)\s*Grado:", re.I | re.S)
PAGINACION = re.compile(r"Página\s+(\d+)\s+de\s+(\d+)\b", re.I)


def _texto(valor):
    return " ".join(valor.split())


def _clave(valor):
    return "".join(c for c in unicodedata.normalize("NFKD", valor.upper())
                   if c.isalnum() and not unicodedata.combining(c))


def _zona(texto, centro, inferior, superior):
    return _texto(texto.get_text_bounded(
        left=centro - 5, bottom=inferior, right=centro + 5, top=superior,
    ))


def _centros_filas(texto):
    """La página SIRE está girada 90°; el eje X del PDF es la fila visible."""
    cifras = []
    for indice in range(texto.count_chars()):
        caracter = texto.get_text_range(indice, 1)
        if not caracter.isdigit():
            continue
        izquierdo, inferior, derecho, _ = texto.get_charbox(indice)
        centro = (izquierdo + derecho) / 2
        if 195 < centro < 600 and 78 < inferior < 101:
            cifras.append((centro, inferior, caracter))
    grupos = []
    for centro, inferior, caracter in sorted(cifras):
        if not grupos or centro - grupos[-1][0][-1] > 4:
            grupos.append(([centro], [(inferior, caracter)]))
        else:
            grupos[-1][0].append(centro)
            grupos[-1][1].append((inferior, caracter))
    return [(int("".join(c for _, c in sorted(digitos))), sum(xs) / len(xs))
            for xs, digitos in grupos]


def _filas_fuente(contenido):
    lineas = contenido.splitlines()
    comienzos = [(indice, coincidencia) for indice, linea in enumerate(lineas)
                 if (coincidencia := FILA.match(linea))]
    bloques = []
    for posicion, (indice, coincidencia) in enumerate(comienzos):
        siguiente = comienzos[posicion + 1][0] if posicion + 1 < len(comienzos) else len(lineas)
        bloques.append((int(coincidencia.group(1)), coincidencia.group(2).upper(),
                        coincidencia.group(3) or "", lineas[indice + 1:siguiente]))
    return bloques


def _nombre_verificado(apellidos, nombres, codigo, resto, continuacion, fecha,
                       apellido_continuado="", nombre_continuado=""):
    """Contrasta geometría y lectura lineal; las palabras partidas se añaden solo si coinciden."""
    if codigo.startswith("PEND"):
        adicionales = []
        codigo_fuente = codigo
        for linea in continuacion:
            limpia = linea.strip()
            if limpia.isdigit() and not adicionales:
                codigo_fuente += limpia
            elif FECHA.search(limpia):
                antes = FECHA.split(limpia, maxsplit=1)[0]
                adicionales.append(antes)
                break
        if _clave(" ".join(adicionales)) != _clave(apellidos + nombres):
            raise ValidationError("El nombre de un código SIRE pendiente no coincide entre texto y tabla.")
        return apellidos, nombres, codigo_fuente
    if FECHA.search(resto):
        antes = FECHA.split(resto, maxsplit=1)[0]
        if _clave(antes) != _clave(apellidos + nombres):
            raise ValidationError("El nombre SIRE no coincide entre texto y tabla.")
        return apellidos, nombres, ""
    # El borde de una segunda línea puede introducir el acento aislado del
    # apellido siguiente en el recorte geométrico de la primera línea.
    if apellidos.split() and len(apellidos.split()[-1]) == 1:
        limpio = " ".join(apellidos.split()[:-1])
        if _clave(resto).startswith(_clave(limpio)):
            apellidos = limpio
    apellido_completo = _texto(" ".join((apellidos, apellido_continuado)))
    nombre_completo = _texto(" ".join((nombres, nombre_continuado)))
    partes_fuente = [resto]
    for linea in continuacion:
        limpia = linea.strip()
        if FECHA.search(limpia):
            if FECHA.search(limpia).group() != fecha:
                raise ValidationError("La fecha SIRE partida no coincide con la tabla.")
            partes_fuente.append(FECHA.split(limpia, maxsplit=1)[0])
            break
        if limpia:
            partes_fuente.append(limpia)
    else:
        raise ValidationError("No se encontró la fecha de una fila SIRE partida.")
    fuente = _clave(" ".join(partes_fuente))
    # Un carácter del renglón siguiente puede entrar en el recorte del nombre.
    # Solo se descarta si la lectura lineal completa coincide exactamente.
    if fuente != _clave(apellido_completo + nombre_completo) and nombres.split() and len(nombres.split()[-1]) == 1:
        candidato = _texto(" ".join((*nombres.split()[:-1], nombre_continuado)))
        if fuente == _clave(apellido_completo + candidato):
            nombre_completo = candidato
    if fuente != _clave(apellido_completo + nombre_completo):
        raise ValidationError("El nombre SIRE partido no coincide entre texto y tabla.")
    return apellido_completo, nombre_completo, ""


def leer_pdf_sire(archivo, *, max_bytes, max_filas):
    """Devuelve el mismo contrato encabezados/filas que el lector XLSX existente."""
    if not archivo.name.lower().endswith(".pdf") or archivo.size > max_bytes or archivo.size == 0:
        raise ValidationError("Selecciona un PDF SIRE de hasta 5 MiB.")
    try:
        import pypdfium2
    except ImportError as error:
        raise ValidationError("El lector de PDF SIRE no está instalado.") from error
    contenido = archivo.read(max_bytes + 1)
    if len(contenido) > max_bytes or not contenido.startswith(b"%PDF-"):
        raise ValidationError("El archivo no es un PDF SIRE válido.")
    try:
        documento = pypdfium2.PdfDocument(contenido)
    except (OSError, ValueError, RuntimeError) as error:
        raise ValidationError("No se pudo abrir el PDF SIRE.") from error
    try:
        if not 1 <= len(documento) <= 100:
            raise ValidationError("El PDF SIRE tiene una cantidad de páginas no admitida.")
        filas = []
        nivel_anterior = grado_anterior = carrera_anterior = None
        pagina_seccion_anterior = total_seccion_anterior = None
        for pagina_numero, pagina in enumerate(documento, 1):
            if pagina.get_rotation() != 90 or pagina.get_size() != (792.0, 612.0):
                raise ValidationError("El PDF SIRE no tiene la disposición tabular conocida.")
            texto = pagina.get_textpage()
            contenido_pagina = texto.get_text_range()
            texto_sin_tildes = unicodedata.normalize("NFKD", contenido_pagina).encode("ascii", "ignore").decode("ascii").upper()
            if ("LISTADO DE ALUMNOS INSCRITOS" not in contenido_pagina
                    or "SANTIAGO APOSTOL" not in texto_sin_tildes
                    or not re.search(r"Fecha de Impresión:\s*\d{2}/\d{2}/2026", contenido_pagina)
                    or not PAGINACION.search(contenido_pagina)):
                raise ValidationError(f"La página {pagina_numero} no corresponde al reporte SIRE 2026 esperado.")
            paginacion = PAGINACION.search(contenido_pagina)
            pagina_seccion, total_seccion = map(int, paginacion.groups())
            if (pagina_seccion < 1 or total_seccion < pagina_seccion
                    or (pagina_seccion_anterior is None and pagina_seccion != 1)
                    or (pagina_seccion_anterior is not None and (
                        (pagina_seccion_anterior < total_seccion_anterior and
                         (pagina_seccion, total_seccion) != (pagina_seccion_anterior + 1, total_seccion_anterior))
                        or (pagina_seccion_anterior == total_seccion_anterior and pagina_seccion != 1)))):
                raise ValidationError(f"La numeración SIRE de la página {pagina_numero} no es consecutiva.")
            pagina_seccion_anterior, total_seccion_anterior = pagina_seccion, total_seccion
            if "42-PARVULOS" in texto_sin_tildes:
                nivel_actual = "Preprimaria"
            elif "43-PRIMARIA" in texto_sin_tildes:
                nivel_actual = "Primaria"
            elif "45-BASICO" in texto_sin_tildes:
                nivel_actual = "Básico"
            elif "46-DIVERSIFICADO" in texto_sin_tildes:
                nivel_actual = "Diversificado"
            else:
                raise ValidationError(f"Nivel SIRE desconocido en la página {pagina_numero}.")
            if nivel_anterior and nivel_actual != nivel_anterior:
                if pagina_seccion != 1:
                    raise ValidationError("El cambio de nivel SIRE debe iniciar una sección nueva.")
                grado_anterior = carrera_anterior = None
            nivel_anterior = nivel_actual
            grado_encontrado = GRADO.search(contenido_pagina)
            carrera_encontrada = CARRERA.search(contenido_pagina)
            if grado_encontrado:
                grado_anterior = _texto(grado_encontrado.group(1))
                if nivel_actual == "Diversificado":
                    if not carrera_encontrada:
                        raise ValidationError("Falta la carrera de una sección de Diversificado.")
                    carrera_anterior = f"{carrera_encontrada.group(1)} - {_texto(carrera_encontrada.group(2))}"
                else:
                    carrera_anterior = ""
            elif pagina_seccion == 1:
                raise ValidationError(f"Falta el grado de la sección SIRE en página {pagina_numero}.")
            bloques = _filas_fuente(contenido_pagina)
            if not bloques:
                continue
            if not grado_anterior:
                raise ValidationError("La página de continuación no tiene un grado previo identificado.")
            centros = _centros_filas(texto)
            if len(centros) != len(bloques):
                raise ValidationError(f"La página {pagina_numero} tiene filas SIRE que no se pueden alinear.")
            for (numero, codigo, resto, continuacion), (numero_geometrico, centro) in zip(bloques, centros):
                if numero != numero_geometrico:
                    raise ValidationError(f"La numeración SIRE no coincide en la página {pagina_numero}.")
                codigo_geometrico = _zona(texto, centro, 105, 160).replace(" ", "")
                if (not codigo_geometrico.startswith(codigo) if codigo.startswith("PEND")
                        else codigo_geometrico != codigo):
                    raise ValidationError(f"El código SIRE no coincide en la página {pagina_numero}.")
                apellidos = _zona(texto, centro, 160, 260)
                nombres = _zona(texto, centro, 270, 380)
                fecha_fuente = _zona(texto, centro, 380, 440)
                genero = _zona(texto, centro, 660, 730)
                if not apellidos or not nombres or not FECHA.fullmatch(fecha_fuente):
                    raise ValidationError(f"La identidad de la fila {numero} en página {pagina_numero} no se extrajo completa.")
                try:
                    fecha = datetime.strptime(fecha_fuente, "%d/%m/%Y").date().isoformat()
                except ValueError as error:
                    raise ValidationError("Una fecha de nacimiento SIRE no es válida.") from error
                sexo = "MUJER" if "FEMENINO" in genero else "HOMBRE" if "MASCULINO" in genero else ""
                if not sexo:
                    raise ValidationError(f"No se reconoció el sexo de la fila {numero} en página {pagina_numero}.")
                try:
                    apellidos, nombres, codigo_pendiente = _nombre_verificado(
                        apellidos, nombres, codigo, resto, continuacion, fecha_fuente,
                        _zona(texto, centro + 8, 160, 260) if not FECHA.search(resto) else "",
                        _zona(texto, centro + 8, 270, 380) if not FECHA.search(resto) else "",
                    )
                    incidencia_lectura = ""
                except ValidationError as error:
                    # Conserva la fila y su referencia, pero impide usar una identidad
                    # que el texto lineal no confirmó hasta revisión humana del PDF.
                    incidencia_lectura = f"Fila {numero} de página {pagina_numero}: {error.messages[0]}"
                    codigo_pendiente = codigo if codigo.startswith("PEND") else ""
                if len(filas) >= max_filas:
                    raise ValidationError("El PDF SIRE excede el límite de registros.")
                cui_zona = _zona(texto, centro, 570, 650)
                cui_fuente = re.search(r"\bCUI\s+(\d{13})\b", " ".join((resto, *continuacion)), re.I)
                cui_geometrico = re.search(r"\b\d{13}\b", cui_zona)
                if bool(cui_fuente) != bool(cui_geometrico) or (cui_fuente and cui_fuente.group(1) != cui_geometrico.group()):
                    incidencia_lectura = (incidencia_lectura + " " if incidencia_lectura else "") + (
                        f"Fila {numero} de página {pagina_numero}: el CUI no coincide entre texto y tabla.")
                    cui_fuente = None
                valores = (nombres, apellidos, fecha, "" if codigo_pendiente else codigo,
                           sexo, nivel_actual, grado_anterior, carrera_anterior, "2026",
                           str(pagina_numero), str(numero), codigo_pendiente,
                           cui_fuente.group(1) if cui_fuente else "", "Colegio Santiago Apóstol",
                           incidencia_lectura)
                filas.append({"fila": len(filas) + 2, "valores": list(valores)})
        if pagina_seccion_anterior != total_seccion_anterior:
            raise ValidationError("La última sección del PDF SIRE está incompleta.")
        if not filas:
            raise ValidationError("El PDF SIRE no contiene estudiantes extraíbles.")
        return list(ENCABEZADOS), filas
    finally:
        documento.close()
