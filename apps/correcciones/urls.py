"""Solicitudes, resoluciones POST y avisos privados con namespace."""

from django.urls import path

from . import views

app_name = "correcciones"

urlpatterns = [
    path("", views.bandeja, name="bandeja"),
    path("inscripcion/<int:pk>/nueva/", views.solicitar, name="solicitar"),
    path("inscripcion/<int:pk>/historial/", views.historial, name="historial"),
    path("notificaciones/", views.notificaciones, name="notificaciones"),
    path("notificaciones/<int:pk>/leer/", views.leer_notificacion, name="leer_notificacion"),
    path("<uuid:identificador>/", views.detalle, name="detalle"),
    path("<uuid:identificador>/aprobar/", views.aprobar, name="aprobar"),
    path("<uuid:identificador>/rechazar/", views.rechazar, name="rechazar"),
]
