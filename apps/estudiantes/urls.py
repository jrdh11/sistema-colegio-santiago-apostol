from django.urls import path
from . import views

app_name = "estudiantes"
urlpatterns = [
    path("<uuid:numero_expediente>/foto/", views.fotografia, name="foto"),
    path("<uuid:numero_expediente>/fotografia/actualizar/", views.actualizar_fotografia, name="actualizar_foto"),
]
