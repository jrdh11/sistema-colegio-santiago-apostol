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
    with transaction.atomic():
        contexto = dashboard_context(request)
        contexto["indicadores"] = indicadores_dashboard(actor=request.user, parametros=request.GET)
        return render(request, "core/dashboard.html", contexto)
