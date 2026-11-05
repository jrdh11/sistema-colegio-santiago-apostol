from django.urls import path
from . import beca_views as views
urlpatterns = [
    path("becas/<int:pk>/externa/", views.clasificacion_externa, name="beca_externa_clasificar"),
    path("becas/externa/<int:beca_id>/editar/", views.editar_externa, name="beca_externa_editar"),
    path("becas/<int:pk>/", views.panel, name="becas_panel"),
    path("becas/<int:pk>/solicitar/", views.solicitar, name="beca_solicitar"),
    path("becas/<int:beca_id>/cuota/<int:cuota_id>/revisar/", views.aplicar, name="beca_aplicar"),
]
