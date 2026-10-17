from django.urls import path
from django.views.generic import RedirectView

from . import views
from . import identidad_views

app_name = "core"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="core:dashboard", permanent=False), name="inicio"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("configuracion-institucional/", identidad_views.configuracion_institucional, name="configuracion_institucional"),
    path("identidad/logotipo/<uuid:revision>/", identidad_views.logotipo_institucional, name="logotipo_institucional"),
]
