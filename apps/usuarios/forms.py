"""Presentación institucional del formulario de autenticación nativo."""

from django import forms
from django.contrib.auth.forms import AuthenticationForm


class LoginInstitucionalForm(AuthenticationForm):
    username = forms.CharField(
        label="Usuario",
        max_length=150,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "autocomplete": "username",
            "autofocus": True,
            "placeholder": "Tu usuario institucional",
        }),
    )
    password = forms.CharField(
        label="Contraseña",
        strip=False,
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "autocomplete": "current-password",
            "placeholder": "Tu contraseña",
        }),
    )
    error_messages = {
        "invalid_login": "El usuario o la contraseña no son correctos. Revisa tus datos e inténtalo de nuevo.",
        "inactive": "No fue posible iniciar sesión. Consulta con la administración del colegio.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound:
            for name in self.errors:
                if name in self.fields:
                    self.fields[name].widget.attrs.update({
                        "aria-invalid": "true",
                        "aria-describedby": f"{name}-errors",
                    })
