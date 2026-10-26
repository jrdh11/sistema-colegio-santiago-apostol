from django.urls import path

from . import views
from . import reportes_views

app_name = "inscripciones"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("reportes/", reportes_views.reporte, name="reportes"),
    path("reportes/excel/", reportes_views.reporte, {"formato": "excel"}, name="reportes_excel"),
    path("reportes/imprimir/", reportes_views.reporte, {"formato": "imprimir"}, name="reportes_imprimir"),
    path("encargados/buscar/", views.buscar_encargados, name="buscar_encargados"),
    path("nueva/", views.nueva, name="nueva"),
    path("expedientes/buscar/", views.buscar_estudiantes, name="buscar_estudiantes"),
    path("<int:pk>/", views.ficha, name="ficha"),
]
