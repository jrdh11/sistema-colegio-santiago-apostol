from django.urls import path

from . import views

app_name = "inscripciones"

urlpatterns = [
    path("", views.listado, name="listado"),
    path("nueva/", views.nueva, name="nueva"),
    path("expedientes/buscar/", views.buscar_estudiantes, name="buscar_estudiantes"),
    path("<int:pk>/", views.ficha, name="ficha"),
]
