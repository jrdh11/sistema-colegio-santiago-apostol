"""Presentación institucional del formulario de autenticación nativo."""

from django import forms
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm


class LoginInstitucionalForm(AuthenticationForm):
    username = forms.CharField(
        label="Usuario",
        max_length=150,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "autocomplete": "username",
            "autofocus": True,
            "placeholder": "Tu usuario",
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
        "inactive": "El usuario o la contraseña no son correctos. Revisa tus datos e inténtalo de nuevo.",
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


class CambioPasswordObligatorioForm(SetPasswordForm):
    """Usa los validadores nativos y exige sustituir la credencial temporal."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.update({
                "class": "form-control", "autocomplete": "new-password",
            })
            if name == "new_password1":
                field.widget.attrs["autofocus"] = True
            if field.help_text:
                field.widget.attrs["aria-describedby"] = f"{name}-help"
        if self.is_bound:
            for name in self.errors:
                if name in self.fields:
                    self.fields[name].widget.attrs.update({
                        "aria-invalid": "true",
                        "aria-describedby": f"{name}-help {name}-errors",
                    })

    def clean(self):
        datos = super().clean()
        nueva = datos.get("new_password1")
        if nueva and self.user.check_password(nueva):
            self.add_error("new_password2", "La nueva contraseña debe ser distinta de la temporal.")
        return datos
