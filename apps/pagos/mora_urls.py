from django.urls import path
from . import mora_views as views
urlpatterns=[
    path("mora/configuracion/",views.configuracion,name="mora_configuracion"),
    path("mora/configuracion/<int:ciclo_id>/",views.configuracion,name="mora_configuracion_ciclo"),
    path("mora/cuota/<int:pk>/",views.liquidacion,name="mora_liquidacion"),
]
