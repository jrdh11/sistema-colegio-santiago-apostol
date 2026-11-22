"""Listado, Excel e impresión con el mismo filtro y autorización institucional."""

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.core.context import dashboard_context
from apps.core.identidad_services import obtener_identidad
from apps.core.permissions import active_login_required
from apps.academico.models import OfertaAcademica

from .reportes import COLUMNAS, FiltrosReporteForm, FiltrosEncargadosForm, consulta_encargados, consulta_reporte, exigir_reporte_encargados, exigir_reportes, fila_encargados, fila_reporte, filtros_utilizados, graficos_inscritos, parametros_encargados, parametros_reporte, resumen_reporte
from .reportes_excel import exportar_excel, exportar_excel_encargados


@active_login_required
@never_cache
@require_GET
def reporte(request, formato="pantalla"):
    exigir_reportes(request.user)
    vista = request.GET.get("vista") or ("listado" if request.GET else "resumen")
    if vista not in ("resumen", "listado") or (formato != "pantalla" and "vista" in request.GET):
        return HttpResponse("Selecciona una vista válida.", status=400)
    parametros = request.GET.copy()
    parametros.pop("vista", None)
    filtros = FiltrosReporteForm(parametros_reporte(parametros))
    consulta = filtros.data.copy()
    consulta.pop("page", None)
    query = consulta.urlencode()
    if formato != "pantalla" and not filtros.is_valid():
        return HttpResponse("Revisa los filtros antes de exportar o imprimir.", status=400, content_type="text/plain; charset=utf-8")
    generado = timezone.localtime()
    with transaction.atomic():
        registros = consulta_reporte(actor=request.user, filtros=filtros)
        if filtros.is_valid():
            resumen = resumen_reporte(registros)
        else:
            resumen = dict(registros=0, estudiantes=0, preinscritos=0, inscritos=0, retirados=0, anulados=0, revision=0, distribuciones=[])
        aplicados = filtros_utilizados(filtros)
        if formato == "excel":
            try:
                contenido = exportar_excel(registros=registros, resumen=resumen, filtros=aplicados, generado=generado, nombre_colegio=obtener_identidad().nombre)
            except ValidationError as error:
                return HttpResponse(" ".join(error.messages), status=400, content_type="text/plain; charset=utf-8")
            respuesta = HttpResponse(contenido, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            respuesta["Content-Disposition"] = f'attachment; filename="inscripciones-{generado:%Y%m%d-%H%M%S}.xlsx"'
            respuesta["X-Content-Type-Options"] = "nosniff"
            return respuesta
        contexto = {
            **dashboard_context(request), "modulo_actual": "reportes_inscripciones",
            "filtros": filtros, "resumen": resumen, "filtros_aplicados": aplicados,
            "generado": generado, "pagination_query": query + ("&" if query else "") + "vista=listado",
            "export_query": query, "vista": vista, "columnas": COLUMNAS,
            "ofertas_filtro": list(OfertaAcademica.objects.values("ciclo_escolar_id", "jornada_id", "nivel_id", "carrera_id", "grado_id")),
            "todos_ciclos": not filtros.cleaned_data.get("ciclo_escolar"),
        }
        if formato == "imprimir":
            filas = [fila_reporte(registro) for registro in registros]
            contexto["paginas"] = [filas[i:i + 8] for i in range(0, len(filas), 8)] or [[]]
            return render(request, "inscripciones/reportes/imprimir.html", contexto)
        pagina = Paginator(registros, 25).get_page(request.GET.get("page"))
        contexto.update(page_obj=pagina, filas=[fila_reporte(registro) for registro in pagina])
        if vista == "resumen":
            contexto["graficos"] = graficos_inscritos(registros)
        return render(request, "inscripciones/reportes/listado.html", contexto)


@active_login_required
@never_cache
@require_GET
def reporte_encargados(request, formato="pantalla"):
    exigir_reporte_encargados(request.user)
    filtros = FiltrosEncargadosForm(parametros_encargados(request.GET))
    if formato == "excel" and not filtros.is_valid():
        return HttpResponse("Revisa los filtros antes de exportar.", status=400, content_type="text/plain; charset=utf-8")
    registros = consulta_encargados(actor=request.user, filtros=filtros)
    total_encargados = registros.order_by().values("encargado_id").distinct().count()
    parametros = filtros.data.copy()
    parametros.pop("page", None)
    query = parametros.urlencode()
    if formato == "excel":
        try:
            contenido = exportar_excel_encargados(
                registros=registros, total_encargados=total_encargados,
                filtros=[f"{campo.label}: {filtros.cleaned_data[nombre]}" for nombre, campo in filtros.fields.items()
                         if filtros.cleaned_data.get(nombre) not in (None, "")],
                generado=timezone.localtime(), nombre_colegio=obtener_identidad().nombre,
            )
        except ValidationError as error:
            return HttpResponse(" ".join(error.messages), status=400, content_type="text/plain; charset=utf-8")
        respuesta = HttpResponse(contenido, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        respuesta["Content-Disposition"] = f'attachment; filename="padres-encargados-{timezone.localtime():%Y%m%d-%H%M%S}.xlsx"'
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta
    pagina = Paginator(registros, 25).get_page(request.GET.get("page"))
    return render(request, "inscripciones/reportes/encargados.html", {
        **dashboard_context(request), "modulo_actual": "reportes_inscripciones", "filtros": filtros,
        "filas": [fila_encargados(registro) for registro in pagina], "page_obj": pagina,
        "total_encargados": total_encargados, "pagination_query": query,
        "export_query": query,
    })
