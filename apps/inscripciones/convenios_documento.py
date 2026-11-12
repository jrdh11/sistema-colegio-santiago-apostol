"""Rellena los Word institucionales sin reconstruir cláusulas ni maquetación."""

import hashlib
import html
import re
import shutil
import subprocess
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from xml.sax.saxutils import escape
from zipfile import ZipFile

from django.conf import settings
from django.core.exceptions import ValidationError


PLANTILLAS = {
    "preprimaria": "preprimaria-2027.docx",
    "primaria": "primaria-2027.docx",
    "basico": "basico-2027.docx",
    "diversificado": "diversificado-2027.docx",
}
_TEXTO = re.compile(r"(<w:t(?:\s[^>]*)?>)(.*?)(</w:t>)", re.S)


def _cambiar_parrafo(parrafo, patron, reemplazo):
    nodos = list(_TEXTO.finditer(parrafo))
    visible = "".join(html.unescape(n.group(2)) for n in nodos)
    coincidencias = list(re.finditer(patron, visible))
    if len(coincidencias) != 1:
        raise ValidationError(f"El convenio original cambió: campo {patron!r} encontrado {len(coincidencias)} veces.")
    coincidencia = coincidencias[0]
    inicio, fin = coincidencia.span()
    cambios = {}
    posicion = 0
    primera = ultima = None
    for indice, nodo in enumerate(nodos):
        original = html.unescape(nodo.group(2))
        siguiente = posicion + len(original)
        if primera is None and inicio < siguiente and fin > posicion:
            primera = indice
        if inicio < siguiente and fin > posicion:
            ultima = indice
        posicion = siguiente
    if primera is None or ultima is None:
        raise ValidationError("No se pudo ubicar un campo del convenio original.")
    posicion = 0
    for indice, nodo in enumerate(nodos):
        original = html.unescape(nodo.group(2))
        siguiente = posicion + len(original)
        if primera <= indice <= ultima:
            nuevo = ""
            if indice == primera:
                nuevo += original[:inicio - posicion] + reemplazo
            if indice == ultima:
                nuevo += original[fin - posicion:]
            cambios[indice] = escape(nuevo)
        posicion = siguiente
    for indice in reversed(range(len(nodos))):
        if indice in cambios:
            nodo = nodos[indice]
            parrafo = parrafo[:nodo.start(2)] + cambios[indice] + parrafo[nodo.end(2):]
    return parrafo


def _cambiar_unico(xml, patron, reemplazo):
    return _cambiar_parrafo(xml, patron, reemplazo)


def _mantener_unido_titulo_quinta(xml):
    """Evita separar QUINTA de su título y primera palabra sin alterar estilos."""
    nodos = list(_TEXTO.finditer(xml))
    textos = [html.unescape(nodo.group(2)) for nodo in nodos]
    indices = [i for i, texto in enumerate(textos) if texto == "QUINTA."]
    if len(indices) != 1:
        raise ValidationError("El título QUINTA del convenio original cambió.")
    i = indices[0]
    if (textos[i:i + 5] != ["QUINTA.", " ", "Actividades religiosas", ".", " "]
            or not textos[i + 5].startswith("La asistencia")):
        raise ValidationError("La composición de la cláusula QUINTA cambió.")
    cambios = {i + 1: "\u00a0", i + 2: "Actividades\u00a0religiosas", i + 4: "\u00a0"}
    for indice in sorted(cambios, reverse=True):
        nodo = nodos[indice]
        xml = xml[:nodo.start(2)] + cambios[indice] + xml[nodo.end(2):]
    return xml


def preparar_docx(*, nivel_codigo, fecha, encargado, cui, estudiante, grado, horario):
    """Devuelve Word fiel al original y la huella de la plantilla usada."""
    if nivel_codigo not in PLANTILLAS or not re.fullmatch(r"[0-9]{13}", cui or ""):
        raise ValidationError("El nivel y el CUI verificado son obligatorios para generar el convenio.")
    valores = (encargado, estudiante, grado)
    if any(not v or len(v) > 255 or "\n" in v or "\r" in v for v in valores):
        raise ValidationError("Completa los nombres y el grado antes de generar el convenio.")
    if not horario or horario[0] >= horario[1]:
        raise ValidationError("El horario académico vigente no es válido.")
    ruta = Path(settings.BASE_DIR) / "assets" / "convenios" / PLANTILLAS[nivel_codigo]
    original = ruta.read_bytes()
    huella = hashlib.sha256(original).hexdigest()
    with ZipFile(BytesIO(original)) as fuente:
        xml = fuente.read("word/document.xml").decode("utf-8")
        if nivel_codigo == "diversificado":
            xml = _cambiar_unico(xml, r"CICLO BASICO AÑO ESCOLAR 2027", "NIVEL DIVERSIFICADO AÑO ESCOLAR 2027")
            xml = _cambiar_unico(xml, r"medio, ciclo básico", "Diversificado")
            xml = _cambiar_unico(xml, r"jornada matutina", "jornada vespertina")
        meses = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                 "septiembre", "octubre", "noviembre", "diciembre")
        fecha_texto = f"el día {fecha.day} de {meses[fecha.month - 1]} de {fecha.year}"
        xml = _cambiar_unico(xml, r"el día _+ de _+ de 20_+", fecha_texto)
        xml = _cambiar_unico(xml, r"por la otra,\s*_{10,}", f"por la otra, {encargado}")
        xml = _cambiar_unico(xml, r"CUI-\s*_{10,}", f"CUI- {cui}")
        xml = _cambiar_unico(xml, r"estudiante\s+_{10,}", f"estudiante {estudiante}")
        xml = _cambiar_unico(xml, r"grado de\s*_{10,}", f"grado de {grado}")
        xml = _cambiar_unico(xml, r"\b\d{1,2}:\d{2} a \d{1,2}:\d{2}\b",
                             f"{horario[0].strftime('%H:%M')} a {horario[1].strftime('%H:%M')}")
        if nivel_codigo in ("primaria", "basico"):
            xml = _mantener_unido_titulo_quinta(xml)
        salida = BytesIO()
        with ZipFile(salida, "w") as destino:
            for miembro in fuente.infolist():
                contenido = xml.encode("utf-8") if miembro.filename == "word/document.xml" else fuente.read(miembro.filename)
                destino.writestr(miembro, contenido)
    return salida.getvalue(), huella


def validar_importes_modelo(docx, *, inscripcion, mensualidad):
    """Impide emitir una tabla Word que no contiene los importes históricos pagados."""
    with ZipFile(BytesIO(docx)) as archivo:
        raiz = ElementTree.fromstring(archivo.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    patrones = [rf"Q\.\s*{re.escape(f'{importe:.2f}')}(?!\d)"
               for importe in (inscripcion, mensualidad)]
    for fila in raiz.findall(".//w:tr", ns):
        celdas = ["".join(n.text or "" for n in celda.findall(".//w:t", ns))
                  for celda in fila.findall("w:tc", ns)]
        if len(celdas) >= 3 and re.search(patrones[0], celdas[1]) and re.search(patrones[1], celdas[2]):
            return
    raise ValidationError("La tabla del convenio no coincide con la tarifa histórica de la matrícula.")


def convertir_pdf(docx):
    """Convierte en proceso aislado; no publica archivos ni modifica el original."""
    ejecutable = shutil.which("soffice") or shutil.which("libreoffice")
    if not ejecutable:
        raise ValidationError("La generación PDF requiere LibreOffice instalado en el servidor.")
    with TemporaryDirectory(prefix="csa-convenio-") as temporal:
        base = Path(temporal)
        entrada = base / "convenio.docx"
        salida = base / "convenio.pdf"
        entrada.write_bytes(docx)
        comando = [ejecutable, f"-env:UserInstallation={base.as_uri()}/perfil", "--headless",
                   "--convert-to", "pdf:writer_pdf_Export", "--outdir", str(base), str(entrada)]
        try:
            proceso = subprocess.run(comando, capture_output=True, timeout=40, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValidationError("No se pudo convertir el convenio a PDF.") from error
        if proceso.returncode or not salida.exists():
            raise ValidationError("El convertidor de convenios no produjo un PDF.")
        pdf = salida.read_bytes()
        if not pdf.startswith(b"%PDF-") or len(pdf) > 10 * 1024 * 1024:
            raise ValidationError("El PDF del convenio no es válido.")
        try:
            from pypdfium2 import PdfDocument
        except ImportError as error:
            raise ValidationError("Falta el validador PDF requerido para emitir convenios.") from error
        documento = PdfDocument(pdf)
        try:
            if len(documento) != 2 or any(p.get_size() != (612.0, 936.0) for p in documento):
                raise ValidationError("El convenio no conserva las dos páginas de papel original.")
        finally:
            documento.close()
        return pdf
