"""Mensualidades privadas y autorizaciones de Dirección."""

from django.urls import path

from . import mensual_views as views


urlpatterns = [
    path("mensualidades/inscripcion/<int:pk>/preparar/", views.preparar, name="mensualidad_preparar"),
    path("mensualidad/<int:pk>/pago/", views.pagar, name="mensualidad_pagar"),
    path("mensualidad/<int:pk>/parcial/", views.solicitar, name="mensualidad_solicitar"),
    path("mensualidad/<int:pk>/historial/", views.historial, name="mensualidad_historial"),
    path("mensualidad/comprobante/<uuid:identificador>/", views.comprobante, name="mensualidad_comprobante"),
    path("parcialidades/", views.bandeja, name="parcialidades"),
    path("parcialidades/<uuid:identificador>/", views.detalle, name="parcialidad_detalle"),
    path("parcialidades/<uuid:identificador>/aprobar/", views.aprobar, name="parcialidad_aprobar"),
    path("parcialidades/<uuid:identificador>/rechazar/", views.rechazar, name="parcialidad_rechazar"),
    path("parcialidades/<uuid:identificador>/cobro/", views.cobrar_parcial, name="parcialidad_cobrar"),
    path("mensualidades/notificacion/<int:pk>/leer/", views.leer_notificacion, name="mensualidad_notificacion_leer"),
]
