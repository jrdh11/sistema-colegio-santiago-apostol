"""Rutas institucionales de consulta, configuración y recepción documental."""

from django.urls import path

from . import views

app_name = "documentacion"

urlpatterns = [
    path("inscripcion/<int:pk>/revisar/", views.revisar_lista, name="revisar_lista"),
    path("inscripcion/<int:pk>/", views.panel, name="panel"),
    path("inscripcion/<int:pk>/preparar/", views.preparar, name="preparar"),
    path("registro/<uuid:identificador>/", views.registrar_documento, name="registrar_documento"),
    path("registro/<uuid:identificador>/historial/", views.historial, name="historial"),
    path("catalogo/", views.catalogo, name="catalogo"),
    path("catalogo/nuevo/", views.tipo_nuevo, name="tipo_nuevo"),
    path("catalogo/<uuid:identificador>/editar/", views.tipo_editar, name="tipo_editar"),
    path("requisitos/", views.requisitos, name="requisitos"),
    path("requisitos/nuevo/", views.requisito_nuevo, name="requisito_nuevo"),
    path("requisitos/<uuid:identificador>/versionar/", views.requisito_versionar, name="requisito_versionar"),
    path("requisitos/<uuid:identificador>/historial/", views.requisito_historial, name="requisito_historial"),
]
