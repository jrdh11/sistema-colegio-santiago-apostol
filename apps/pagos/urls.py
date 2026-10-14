"""Operaciones de inscripción y comprobantes internos privados."""

from django.urls import path

from . import views

app_name = "pagos"

urlpatterns = [
    path("inscripcion/<int:pk>/abono/", views.registrar_abono, name="registrar_abono"),
    path("inscripcion/<int:pk>/", views.historial, name="historial"),
    path("comprobante/<uuid:identificador>/", views.comprobante, name="comprobante"),
]
