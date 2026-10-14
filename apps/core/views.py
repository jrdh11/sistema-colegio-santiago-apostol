"""Panel privado con módulos preparados para habilitación progresiva."""

from dataclasses import asdict

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from .constants import SCHOOL_YEAR
from .modules import DASHBOARD_MODULES
from .permissions import can_access_module


@login_required
@never_cache
def dashboard(request):
    modules = []
    for module in DASHBOARD_MODULES:
        accessible = can_access_module(request.user, module)
        modules.append({
            **asdict(module),
            "accessible": accessible,
            "url": reverse(module.url_name) if accessible else None,
        })
    return render(request, "core/dashboard.html", {
        "modules": modules,
        "school_year": SCHOOL_YEAR,
    })
