"""Login institucional; las sesiones y contraseñas permanecen a cargo de Django."""

from django.contrib.auth import get_user_model, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import PermissionDenied
from django.db import OperationalError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.generic.edit import FormView

from .forms import CambioPasswordObligatorioForm, LoginInstitucionalForm


@login_required
@csrf_protect
@require_POST
def actividad_sesion(request):
    """Acuse de una interacción real enviada por la página autenticada."""
    return HttpResponse(status=204)


class InicioSesionView(LoginView):
    template_name = "usuarios/login.html"
    authentication_form = LoginInstitucionalForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs),
                "sesion_expirada": self.request.GET.get("sesion") == "expirada"}

    def get_success_url(self):
        if self.request.user.is_authenticated and self.request.user.debe_cambiar_password:
            return reverse("usuarios:cambiar_password")
        return super().get_success_url()


@method_decorator(login_required, name="dispatch")
@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
@method_decorator(sensitive_post_parameters(), name="dispatch")
class CambioPasswordPersonalView(PasswordChangeView):
    template_name = "usuarios/cambiar_password_personal.html"
    success_url = "/dashboard/"


@method_decorator(login_required, name="dispatch")
@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
@method_decorator(sensitive_post_parameters(), name="dispatch")
class CambioPasswordObligatorioView(FormView):
    template_name = "usuarios/cambiar_password.html"
    form_class = CambioPasswordObligatorioForm

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_active:
            raise PermissionDenied
        if not request.user.debe_cambiar_password:
            return redirect("core:dashboard")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    @sensitive_variables()
    def form_valid(self, form):
        try:
            with transaction.atomic():
                usuario = get_user_model().objects.select_for_update().get(pk=self.request.user.pk)
                if not usuario.is_active:
                    raise PermissionDenied
                # Un restablecimiento concurrente invalida la sesión anterior.
                if usuario.password != self.request.user.password:
                    logout(self.request)
                    return redirect("usuarios:login")
                if not usuario.debe_cambiar_password:
                    return redirect("core:dashboard")
                form.user = usuario
                usuario = form.save(commit=False)
                usuario.debe_cambiar_password = False
                usuario.save(update_fields=("password", "debe_cambiar_password"))
        except OperationalError:
            form.add_error(None, "No se pudo completar el cambio. Inténtalo nuevamente.")
            return self.form_invalid(form)
        self.request.user = usuario
        update_session_auth_hash(self.request, usuario)
        return redirect("core:dashboard")
