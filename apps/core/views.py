"""Panel privado con módulos preparados para habilitación progresiva."""

from django.shortcuts import render
from django.views.decorators.cache import never_cache

from .context import dashboard_context
from .permissions import active_login_required


@active_login_required
@never_cache
def dashboard(request):
    return render(request, "core/dashboard.html", dashboard_context(request))
