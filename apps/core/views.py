"""Panel privado con módulos preparados para habilitación progresiva."""

from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.db import transaction
from django.views.decorators.http import require_GET

from .context import dashboard_context
from .permissions import active_login_required
from .dashboard_services import indicadores_dashboard


@active_login_required
@never_cache
@require_GET
def dashboard(request):
    from apps.usuarios.familia_access import estudiantes_autorizados, tipo_contexto
    from apps.usuarios.models import CuentaEstudiante
    contexto_acceso = tipo_contexto(request)
    if contexto_acceso in {"FAMILIA", "ESTUDIANTE"}:
        if contexto_acceso == "ESTUDIANTE":
            perfil = CuentaEstudiante.objects.filter(usuario=request.user).select_related("estudiante").first()
            estudiantes = [perfil.estudiante] if perfil else []
        else:
            estudiantes = [v.estudiante for v in estudiantes_autorizados(request.user).order_by("estudiante__apellidos", "pk")]
        return render(request, "usuarios/panel_familiar.html", {
            "contexto": contexto_acceso, "estudiantes": estudiantes,
            "puede_volver_docente": request.user.groups.filter(name="Docente").exists(),
        })
    with transaction.atomic():
        contexto = dashboard_context(request)
        contexto["indicadores"] = indicadores_dashboard(actor=request.user, parametros=request.GET)
        contexto["puede_abrir_familia"] = contexto_acceso == "DOCENTE"
        return render(request, "core/dashboard.html", contexto)
