"""Rutas privadas de solicitudes y movimientos compensatorios."""

from django.urls import path

from . import anulacion_views as views


urlpatterns = [
    path("anulaciones/", views.bandeja, name="anulaciones"),
    path("anulaciones/inscripcion/<uuid:identificador>/solicitar/", views.solicitar_inscripcion, name="anulacion_solicitar_inscripcion"),
    path("anulaciones/mensualidad/<uuid:identificador>/solicitar/", views.solicitar_mensualidad, name="anulacion_solicitar_mensualidad"),
    path("anulaciones/<uuid:identificador>/", views.detalle, name="anulacion_detalle"),
    path("anulaciones/<uuid:identificador>/aprobar/", views.aprobar, name="anulacion_aprobar"),
    path("anulaciones/<uuid:identificador>/rechazar/", views.rechazar, name="anulacion_rechazar"),
    path("anulaciones/<uuid:identificador>/ejecutar/", views.ejecutar, name="anulacion_ejecutar"),
    path("anulaciones/constancia/<uuid:identificador>/", views.constancia, name="anulacion_constancia"),
    path("anulaciones/notificacion/<int:pk>/leer/", views.leer_notificacion, name="anulacion_notificacion_leer"),
]
