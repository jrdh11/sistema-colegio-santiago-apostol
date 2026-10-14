"""Caja General: consultas privadas, arqueos y cierre autorizado."""

from django.urls import path

from . import caja_views as views


urlpatterns = [
    path("caja/", views.estado, name="caja_estado"),
    path("caja/abrir/", views.abrir, name="caja_abrir"),
    path("caja/movimientos/", views.movimientos, name="caja_movimientos"),
    path("caja/reportes/", views.reporte_intervalo, name="caja_reporte_intervalo"),
    path("caja/jornada/<int:pk>/arqueo/", views.arqueo, name="caja_arqueo"),
    path("caja/jornada/<int:pk>/revision/", views.revision, name="caja_revision"),
    path("caja/jornada/<int:pk>/cerrar/", views.cerrar, name="caja_cerrar"),
    path("caja/jornada/<int:pk>/reporte/", views.reporte, name="caja_reporte"),
]
