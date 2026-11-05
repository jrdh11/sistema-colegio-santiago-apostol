from django.urls import path

from . import reportes_financieros_views as views
from . import estado_cuenta_inicio

urlpatterns = [
    path("estado-cuenta/", estado_cuenta_inicio.inicio, name="estado_cuenta_inicio"),
    path("reportes/", views.inicio, name="finanzas_inicio"),
    path("reportes/<str:apartado>/", views.reporte, name="finanzas"),
    path("reportes/<str:apartado>/excel/", views.reporte, {"formato": "excel"}, name="finanzas_excel"),
    path("reportes/<str:apartado>/imprimir/", views.reporte, {"formato": "imprimir"}, name="finanzas_imprimir"),
    path("estado-cuenta/inscripcion/<int:pk>/", views.cuenta, name="estado_cuenta"),
    path("estado-cuenta/inscripcion/<int:pk>/excel/", views.cuenta, {"formato": "excel"}, name="estado_cuenta_excel"),
    path("estado-cuenta/inscripcion/<int:pk>/imprimir/", views.cuenta, {"formato": "imprimir"}, name="estado_cuenta_imprimir"),
]
