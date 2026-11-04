"""Operaciones de inscripción y comprobantes internos privados."""

from django.urls import include, path

from . import views

app_name = "pagos"

urlpatterns = [
    path("recepcion/<uuid:identificador>/", views.recepcion_integrada, name="recepcion_integrada"),
    path("", include("apps.pagos.evento_urls")),
    path("", include("apps.pagos.mora_urls")),
    path("", include("apps.pagos.beca_urls")),
    path("", include("apps.pagos.reportes_financieros_urls")),
    path("", include("apps.pagos.custodia_urls")),
    path("", include("apps.pagos.caja_urls")),
    path("", include("apps.pagos.anulacion_urls")),
    path("", include("apps.pagos.mensual_urls")),
    path("inscripcion/<int:pk>/abono/", views.registrar_abono, name="registrar_abono"),
    path("inscripcion/<int:pk>/", views.historial, name="historial"),
    path("comprobante/<uuid:identificador>/", views.comprobante, name="comprobante"),
]
