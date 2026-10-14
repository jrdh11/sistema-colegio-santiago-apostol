from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import CambioPasswordObligatorioView, InicioSesionView

app_name = "usuarios"

urlpatterns = [
    path("login/", InicioSesionView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("cambiar-contrasena/", CambioPasswordObligatorioView.as_view(), name="cambiar_password"),
]
