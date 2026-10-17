"""El formulario solo permite sustituir el logotipo con confirmación expresa."""

from django import forms

from .models import NOMBRE_INSTITUCIONAL


class ConfiguracionInstitucionalForm(forms.Form):
    nombre = forms.CharField(label="Nombre institucional", disabled=True, initial=NOMBRE_INSTITUCIONAL)
    logotipo = forms.FileField(
        label="Logotipo", required=True,
        help_text="PNG o JPEG. Máximo 2 MiB, 4096 px por lado y 8 megapíxeles.",
        widget=forms.FileInput(attrs={"accept": "image/png,image/jpeg", "class": "form-control"}),
    )
    revision_revisada = forms.UUIDField(widget=forms.HiddenInput)
    confirmar = forms.BooleanField(label="Confirmo la modificación del logotipo institucional.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nombre"].widget.attrs["class"] = "form-control"
        self.fields["confirmar"].widget.attrs["class"] = "form-check-input"
        self.fields["logotipo"].widget.attrs["aria-describedby"] = "identity-logo-help"

    def full_clean(self):
        super().full_clean()
        errores = self.errors.get("logotipo")
        self.fields["logotipo"].widget.attrs["aria-describedby"] = "identity-logo-help identity-logo-errors" if errores else "identity-logo-help"

    def add_error(self, field, error):
        super().add_error(field, error)
        if field == "logotipo":
            self.fields["logotipo"].widget.attrs["aria-describedby"] = "identity-logo-help identity-logo-errors"

    def clean(self):
        datos = super().clean()
        permitidos = set(self.fields) | {"csrfmiddlewaretoken"}
        if set(self.data) - permitidos or set(self.files) - {"logotipo"}:
            raise forms.ValidationError("La solicitud incluye campos no autorizados.")
        if hasattr(self.data, "getlist") and any(len(self.data.getlist(campo)) > 1 for campo in self.data):
            raise forms.ValidationError("La solicitud incluye campos repetidos.")
        if hasattr(self.files, "getlist") and len(self.files.getlist("logotipo")) > 1:
            raise forms.ValidationError("Selecciona únicamente un logotipo.")
        return datos
