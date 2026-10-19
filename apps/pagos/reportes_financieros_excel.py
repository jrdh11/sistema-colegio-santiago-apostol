"""Excel de solo lectura con valores literales e identidad institucional vigente."""

from datetime import datetime
from decimal import Decimal
from io import BytesIO

from django.core.exceptions import ValidationError
from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from apps.core.identidad_services import obtener_identidad
from apps.core.models import ConfiguracionInstitucional
from apps.inscripciones.reportes_excel import _valor


def exportar_finanzas(*, datos, filtros, generado):
    identidad = obtener_identidad()
    libro = Workbook()
    secciones = [{"titulo": "Resumen", "columnas": ["Concepto", "Valor"], "filas": datos["resumen"]}, *datos["secciones"]]
    if sum(len(s["filas"]) for s in secciones) > 50000:
        raise ValidationError("La exportación supera 50 000 filas. Acota los filtros.")
    imagen = None
    if identidad.logo_url:
        configuracion = ConfiguracionInstitucional.objects.filter(pk=1, revision=identidad.revision).first()
        if configuracion and configuracion.logotipo:
            try:
                with configuracion.logotipo.open("rb") as archivo:
                    imagen = archivo.read()
            except OSError:
                pass
    for indice, seccion in enumerate(secciones):
        hoja = libro.active if indice == 0 else libro.create_sheet()
        hoja.title = ("Resumen" if indice == 0 else f"{indice} {seccion['titulo']}")[:31]
        hoja.sheet_view.showGridLines = False
        n = max(4, len(seccion["columnas"]))
        if imagen:
            logo = Image(BytesIO(imagen))
            proporcion = min(100 / logo.width, 65 / logo.height)
            logo.width, logo.height = logo.width * proporcion, logo.height * proporcion
            hoja.add_image(logo, "A1")
        for fila, texto in ((1, identidad.nombre), (2, datos["titulo"] + " · " + seccion["titulo"]), (3, "Reporte interno — No constituye factura fiscal")):
            hoja.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=n)
            _valor(hoja.cell(fila, 2), texto)
            hoja.cell(fila, 2).font = Font(name="Calibri", size=16 if fila == 1 else 11, bold=fila != 3, color="101E3B")
            hoja.row_dimensions[fila].height = 25
        _valor(hoja["A4"], "Generado"); _valor(hoja["B4"], generado.replace(tzinfo=None)); hoja["B4"].number_format = "dd/mm/yyyy hh:mm"
        for fila, texto in ((5, "Filtros: " + (" · ".join(f"{x['nombre']}: {x['valor']}" for x in filtros) or "Todos")), (6, datos["nota"])):
            hoja.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=n)
            _valor(hoja.cell(fila, 1), texto); hoja.cell(fila, 1).alignment = Alignment(wrap_text=True, vertical="center")
            hoja.row_dimensions[fila].height = 48
        for columna, titulo in enumerate(seccion["columnas"], 1):
            _valor(hoja.cell(8, columna), titulo)
            hoja.cell(8, columna).fill = PatternFill("solid", fgColor="101E3B")
            hoja.cell(8, columna).font = Font(color="FFFFFF", bold=True)
            hoja.cell(8, columna).alignment = Alignment(wrap_text=True)
            hoja.column_dimensions[get_column_letter(columna)].width = 27 if "Referencia" in titulo or "Comprobante" in titulo or "Estudiante" in titulo else 22
        hoja.row_dimensions[8].height = 32
        for fila, valores in enumerate(seccion["filas"], 9):
            for columna, valor in enumerate(valores, 1):
                celda = hoja.cell(fila, columna); _valor(celda, valor)
                if isinstance(valor, Decimal):
                    celda.number_format = '"Q" #,##0.00'
                elif isinstance(valor, datetime):
                    celda.number_format = "dd/mm/yyyy hh:mm"
                celda.alignment = Alignment(wrap_text=True, vertical="top")
                if fila % 2:
                    celda.fill = PatternFill("solid", fgColor="F5F7FA")
            hoja.row_dimensions[fila].height = 48
        hoja.freeze_panes = "B9"
        hoja.auto_filter.ref = f"A8:{get_column_letter(len(seccion['columnas']))}{max(8, hoja.max_row)}"
        hoja.print_title_rows = "1:8"
        hoja.page_setup.orientation = "landscape"; hoja.page_setup.paperSize = hoja.PAPERSIZE_LETTER
        hoja.page_setup.fitToWidth = 1; hoja.page_setup.fitToHeight = 0
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.oddFooter.center.text = "Página &P de &N"
    contenido = BytesIO(); libro.save(contenido)
    return contenido.getvalue()
