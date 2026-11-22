"""Exportación académica de datos explícitos; todo texto se guarda como literal."""

from io import BytesIO
from math import ceil

from django.core.exceptions import ValidationError
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils import get_column_letter

from .reportes import COLUMNAS, fila_encargados, fila_reporte


def _valor(celda, valor):
    if isinstance(valor, str):
        valor = ILLEGAL_CHARACTERS_RE.sub("", valor)
    celda.value = valor
    if isinstance(valor, str):
        # Evita fórmulas, errores Excel y enlaces activos incluso si comienza por =,+,-,@.
        celda.data_type = "s"
        celda.number_format = "@"
    else:
        celda.number_format = "0"


def exportar_excel(*, registros, resumen, filtros, generado, nombre_colegio):
    if resumen["registros"] > 1048569:
        raise ValidationError("El listado supera la capacidad de Excel. Selecciona un ciclo o acota los filtros.")
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Inscripciones"
    hoja.sheet_view.showGridLines = False
    for fila, texto in ((1, nombre_colegio), (2, "Reportes de inscripciones")):
        hoja.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=9)
        _valor(hoja.cell(fila, 1), texto)
        hoja.cell(fila, 1).font = Font(name="Calibri", size=16 if fila == 1 else 12, bold=True, color="101E3B")
        hoja.row_dimensions[fila].height = 26 if fila == 1 else 22
    for columna, valor in enumerate(("Generado", generado.replace(tzinfo=None), "Registros", resumen["registros"]), 1):
        _valor(hoja.cell(3, columna), valor)
    hoja["B3"].number_format = "dd/mm/yyyy hh:mm"
    hoja.merge_cells("A4:I4")
    _valor(hoja["A4"], "Filtros: " + (" · ".join(f"{item['nombre']}: {item['valor']}" for item in filtros) or "Todos"))
    hoja["A4"].alignment = Alignment(wrap_text=True, vertical="center")
    hoja.row_dimensions[4].height = 42
    for columna, valor in enumerate(("Estudiantes únicos", resumen["estudiantes"], "Históricos sin formalizar", resumen["preinscritos"], "Inscritos", resumen["inscritos"], "Revisar matrícula", resumen["revision"]), 1):
        _valor(hoja.cell(5, columna), valor)
        hoja.cell(5, columna).fill = PatternFill("solid", fgColor="FFF7D6")
        hoja.cell(5, columna).alignment = Alignment(wrap_text=True, vertical="center")
    hoja.row_dimensions[5].height = 30
    _valor(hoja.cell(6, 1), "Retirados")
    _valor(hoja.cell(6, 2), resumen["retirados"])
    anchos = (29, 32, 10, 16, 18, 34, 22, 20, 24)
    for columna, (titulo, ancho) in enumerate(zip(COLUMNAS, anchos), 1):
        letra = get_column_letter(columna)
        hoja.column_dimensions[letra].width = ancho
        celda = hoja.cell(7, columna)
        _valor(celda, titulo)
        celda.fill = PatternFill("solid", fgColor="101E3B")
        celda.font = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
        celda.alignment = Alignment(wrap_text=True, vertical="center")
    hoja.row_dimensions[7].height = 27
    for numero, registro in enumerate(registros.iterator(chunk_size=500), 8):
        valores = fila_reporte(registro)
        lineas = 1
        for columna, (valor, ancho) in enumerate(zip(valores, anchos), 1):
            celda = hoja.cell(numero, columna)
            _valor(celda, valor)
            celda.font = Font(name="Calibri", size=11, color="101E3B")
            celda.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right" if columna == 3 else "left")
            if numero % 2 == 0:
                celda.fill = PatternFill("solid", fgColor="F5F7FA")
            lineas = max(lineas, sum(max(1, ceil(len(linea) / max(ancho - 3, 1))) for linea in str(valor).splitlines()))
        hoja.row_dimensions[numero].height = max(28, lineas * 16)
    hoja.freeze_panes = "C8"
    hoja.auto_filter.ref = f"A7:I{max(7, hoja.max_row)}"
    hoja.print_title_rows = "1:7"
    hoja.print_options.horizontalCentered = True
    hoja.page_setup.orientation = "landscape"
    hoja.page_setup.paperSize = hoja.PAPERSIZE_LETTER
    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 0
    hoja.sheet_properties.pageSetUpPr.fitToPage = True
    hoja.print_area = f"A1:I{max(7, hoja.max_row)}"
    hoja.oddFooter.center.text = "Página &P de &N"
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def exportar_excel_encargados(*, registros, total_encargados, filtros, generado, nombre_colegio):
    if registros.count() > 1048570:
        raise ValidationError("El reporte supera la capacidad de Excel. Acota los filtros.")
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Padres y encargados"
    hoja.sheet_view.showGridLines = False
    encabezados = ("Padre o encargado", "Teléfono", "Parentesco", "Estudiante", "Grado",
                   "Nivel o carrera", "Jornada", "Ciclo escolar", "Principal")
    hoja.merge_cells("A1:I1")
    _valor(hoja["A1"], nombre_colegio)
    hoja["A1"].font = Font(name="Calibri", size=16, bold=True, color="101E3B")
    hoja.merge_cells("A2:I2")
    _valor(hoja["A2"], "Padres y encargados")
    hoja["A2"].font = Font(name="Calibri", size=12, bold=True, color="101E3B")
    _valor(hoja["A3"], "Generado")
    _valor(hoja["B3"], generado.replace(tzinfo=None))
    hoja["B3"].number_format = "dd/mm/yyyy hh:mm"
    _valor(hoja["D3"], "Encargados distintos")
    _valor(hoja["E3"], total_encargados)
    hoja.merge_cells("A4:I4")
    _valor(hoja["A4"], "Filtros: " + (" · ".join(filtros) or "Todos"))
    hoja["A4"].alignment = Alignment(wrap_text=True)
    hoja.row_dimensions[4].height = 36
    for columna, (titulo, ancho) in enumerate(zip(encabezados, (30, 15, 18, 30, 19, 35, 19, 15, 14)), 1):
        hoja.column_dimensions[get_column_letter(columna)].width = ancho
        celda = hoja.cell(5, columna)
        _valor(celda, titulo)
        celda.fill = PatternFill("solid", fgColor="101E3B")
        celda.font = Font(name="Calibri", bold=True, color="FFFFFF")
    for numero, relacion in enumerate(registros.iterator(chunk_size=500), 6):
        nombre, telefono, parentesco, estudiante, grado, nivel, jornada, ciclo, principal = fila_encargados(relacion)
        for columna, valor in enumerate((nombre, telefono, parentesco, estudiante, grado, nivel,
                                        jornada, ciclo, "Sí" if principal else "No"), 1):
            celda = hoja.cell(numero, columna)
            _valor(celda, valor)
            celda.font = Font(name="Calibri", size=11, color="101E3B")
            if numero % 2 == 0:
                celda.fill = PatternFill("solid", fgColor="F5F7FA")
    hoja.freeze_panes = "D6"
    hoja.auto_filter.ref = f"A5:I{max(5, hoja.max_row)}"
    hoja.page_setup.orientation = "landscape"
    hoja.page_setup.paperSize = hoja.PAPERSIZE_LETTER
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
