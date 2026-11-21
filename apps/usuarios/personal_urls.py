"""Rutas de personal institucional; todas comprueban autoridad en el servidor."""

from django.urls import path

from . import personal_views


app_name = "personal"

urlpatterns = [
    path("<int:pk>/caja/eventos/", personal_views.caja_evento, name="caja_evento"),
    path("", personal_views.listado, name="listado"),
    path("nuevo/", personal_views.crear, name="crear"),
    path("<int:pk>/", personal_views.detalle, name="detalle"),
    path("<int:pk>/permisos/", personal_views.permisos, name="permisos"),
    path("<int:pk>/estado/", personal_views.estado, name="estado"),
    path("<int:pk>/credenciales/", personal_views.restablecer, name="restablecer"),
    path("<int:pk>/caja/", personal_views.caja, name="caja"),
    path("<int:pk>/caja/mensualidades/", personal_views.caja_mensualidad, name="caja_mensualidad"),
    path("<int:pk>/supervision-cierre/", personal_views.supervision_cierre, name="supervision_cierre"),
    path("<int:pk>/eventos/", personal_views.eventos, name="eventos"),
]
