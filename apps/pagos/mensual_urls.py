"""Mensualidades privadas y autorizaciones de Dirección."""

from django.urls import path

from . import mensual_views as views
from . import mensual_lote_views


urlpatterns = [
    path("mensualidades/inscripcion/<int:pk>/cobrar/", mensual_lote_views.cobrar, name="mensualidades_lote_cobrar"),
    path("mensualidades/inscripcion/<int:pk>/comprobante/<uuid:token>/", mensual_lote_views.comprobante, name="mensualidades_lote_comprobante"),
    path("mensualidades/inscripcion/<int:pk>/preparar/", views.preparar, name="mensualidad_preparar"),
    path("mensualidad/<int:pk>/pago/", views.pagar, name="mensualidad_pagar"),
    path("mensualidad/<int:pk>/historial/", views.historial, name="mensualidad_historial"),
    path("mensualidad/comprobante/<uuid:identificador>/", views.comprobante, name="mensualidad_comprobante"),
    path("mensualidades/notificacion/<int:pk>/leer/", views.leer_notificacion, name="mensualidad_notificacion_leer"),
]
