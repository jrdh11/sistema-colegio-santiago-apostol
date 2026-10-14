"""Login institucional; las sesiones y contraseñas permanecen a cargo de Django."""

from django.contrib.auth.views import LoginView

from .forms import LoginInstitucionalForm


class InicioSesionView(LoginView):
    template_name = "usuarios/login.html"
    authentication_form = LoginInstitucionalForm
    redirect_authenticated_user = True
