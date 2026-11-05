"""Entrada de consulta a los estados de cuenta existentes; no calcula saldos."""

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.core.context import dashboard_context
from apps.core.permissions import active_login_required, has_institutional_permission
from apps.inscripciones.busqueda import filtrar_estudiantes
from apps.inscripciones.models import Inscripcion

from .reportes_financieros import exigir_finanzas, tipos_autorizados


@active_login_required
@never_cache
@require_GET
def inicio(request):
    actor = exigir_finanzas(request.user)
    if not has_institutional_permission(actor, "usuarios.consultar_inscripciones") or not {"INSCRIPCION", "MENSUALIDAD"}.intersection(tipos_autorizados(actor)):
        raise PermissionDenied
    if set(request.GET) - {"q", "page", "tab"} or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        return HttpResponse("Revisa la búsqueda.", status=400)
    tab = request.GET.get("tab", "resumen")
    if tab not in ("resumen", "pagos"):
        return HttpResponse("Selecciona una pestaña válida.", status=400)
    query = request.GET.get("q", "").strip()
    if len(query) > 150:
        return HttpResponse("La búsqueda es demasiado larga.", status=400)
    registros = Inscripcion.objects.none()
    if query:
        registros = filtrar_estudiantes(
            Inscripcion.objects.select_related("estudiante", "ciclo_escolar", "oferta__grado")
            .order_by("estudiante__apellidos", "estudiante__nombres", "-ciclo_escolar__anio", "pk"),
            query, "estudiante__",
        )
    pagina = Paginator(registros, 25).get_page(request.GET.get("page"))
    return render(request, "pagos/estado_cuenta_inicio.html", {
        **dashboard_context(request), "modulo_actual": "estado-cuenta",
        "pestana_seccion": tab, "q": query, "page_obj": pagina,
    })
