"""Consultas, impresión y Excel comparten autorización y resultados financieros."""

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required
from apps.inscripciones.models import Inscripcion

from .reportes_financieros import (
    APARTADOS, FiltrosFinancierosForm, construir_reporte, es_direccion_financiera,
    estado_cuenta, exigir_finanzas, filtros_aplicados, parametros_reporte,
)
from .reportes_financieros_excel import exportar_finanzas
from .mensual_lote import filas_cobrables
from .mensual_policy import puede_consultar_mensualidades
from .policy import puede_registrar_mensualidad


def _respuesta(request, datos, contexto, formato):
    if formato == "excel":
        contenido = exportar_finanzas(datos=datos, filtros=contexto["filtros_aplicados"], generado=contexto["generado"])
        respuesta = HttpResponse(contenido, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        respuesta["Content-Disposition"] = f'attachment; filename="finanzas-{contexto["generado"]:%Y%m%d-%H%M%S}.xlsx"'
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta
    contexto.update(datos=datos)
    if formato == "imprimir":
        if contexto.get("estado_cuenta"):
            from .estado_cuenta_presentacion import datos_impresion

            return render(request, "pagos/reportes/estado_cuenta_imprimir.html",
                          {**contexto, **datos_impresion(datos)})
        return render(request, "pagos/reportes/imprimir.html", contexto)
    secciones = []
    for indice, seccion in enumerate(datos["secciones"]):
        parametro = "page" if indice == 0 else f"page_{indice}"
        pagina = Paginator(seccion["filas"], 25).get_page(request.GET.get(parametro))
        parametros = request.GET.copy(); parametros.pop(parametro, None)
        secciones.append({**seccion, "filas": pagina.object_list, "pagina": pagina, "parametro": parametro, "query": parametros.urlencode()})
    contexto["secciones"] = secciones
    return render(request, "pagos/reportes/listado.html", contexto)


@active_login_required
@never_cache
@require_GET
def inicio(request):
    actor = exigir_finanzas(request.user)
    destino = reverse("pagos:finanzas", kwargs={"apartado": "recaudacion" if es_direccion_financiera(actor) else "cajeros"})
    return HttpResponseRedirect(destino + ("?" + request.GET.urlencode() if request.GET else ""))


@active_login_required
@never_cache
@require_GET
def reporte(request, apartado, formato="pantalla"):
    if apartado not in APARTADOS:
        raise Http404
    actor = exigir_finanzas(request.user, apartado)
    filtros = FiltrosFinancierosForm(parametros_reporte(request.GET), actor=actor, apartado=apartado)
    query = request.GET.copy()
    for nombre in ("page", "page_1", "page_2"):
        query.pop(nombre, None)
    tabs_query = query.copy(); tabs_query.pop("estado", None)
    if formato != "pantalla" and not filtros.is_valid():
        return HttpResponse("Revisa los filtros antes de exportar o imprimir.", status=400)
    contexto = {
        **dashboard_context(request), "modulo_actual": "reportes_financieros", "pestana_seccion": "financieros", "apartado": apartado,
        "apartados": APARTADOS.items() if es_direccion_financiera(actor) else (("cajeros", "Mis cobros"),),
        "filtros": filtros, "filtros_aplicados": filtros_aplicados(filtros), "query": query.urlencode(), "tabs_query": tabs_query.urlencode(), "generado": timezone.localtime(),
        "propio": not es_direccion_financiera(actor),
    }
    try:
        # Instantánea consistente de solo lectura; no toma el mutex escritor de caja.
        with transaction.atomic():
            datos = construir_reporte(actor=actor, apartado=apartado, filtros=filtros)
            return _respuesta(request, datos, contexto, formato)
    except ValidationError as error:
        return HttpResponse(" ".join(error.messages), status=400, content_type="text/plain; charset=utf-8")


@active_login_required
@never_cache
@require_GET
def cuenta(request, pk, formato="pantalla"):
    actor = exigir_finanzas(request.user)
    if set(request.GET) - {"page", "page_1", "page_2", "tab"} or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        return HttpResponse("El estado de cuenta muestra el ciclo y el historial completo del expediente.", status=400)
    tab = request.GET.get("tab", "resumen")
    if tab not in ("resumen", "pagos") or (formato != "pantalla" and "tab" in request.GET):
        return HttpResponse("Selecciona una pestaña válida.", status=400)
    registro = get_object_or_404(Inscripcion, pk=pk)
    with transaction.atomic():
        datos = estado_cuenta(actor=actor, inscripcion=registro)
        puede_cobrar_mensualidades = False
        if (formato == "pantalla" and registro.estado == Inscripcion.Estado.INSCRITO
                and puede_consultar_mensualidades(actor) and puede_registrar_mensualidad(actor)):
            try:
                puede_cobrar_mensualidades = bool(filas_cobrables(registro))
            except ValidationError:
                pass  # La vista de cobro conserva la validación definitiva.
        filas_cuenta = None
        if formato == "pantalla":
            if tab == "resumen":
                from .estado_cuenta_presentacion import filas_resumen
                filas_cuenta = filas_resumen(datos)
            datos = {**datos,
                "resumen": datos["resumen"] if tab == "resumen" else [],
                "secciones": [seccion for seccion in datos["secciones"]
                             if (seccion["titulo"] == "Historial financiero") == (tab == "pagos")],
            }
        contexto = {**dashboard_context(request), "modulo_actual": "estado-cuenta", "estado_cuenta": True,
                    "pestana_seccion": tab, "cuenta_pk": registro.pk,
                    "filas_cuenta": filas_cuenta,
                    "puede_cobrar_mensualidades": puede_cobrar_mensualidades,
                    "inscripcion": datos["inscripcion"], "generado": timezone.localtime(),
                    "filtros_aplicados": [{"nombre": "Ciclo", "valor": str(datos["inscripcion"].ciclo_escolar.anio)}]}
        try:
            return _respuesta(request, datos, contexto, formato)
        except ValidationError as error:
            return HttpResponse(" ".join(error.messages), status=400)
