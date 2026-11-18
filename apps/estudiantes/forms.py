"""Captura privada de una nueva fotografía para un expediente existente."""

from django import forms

from .fotografias import MAX_FOTO_BYTES


class ActualizarFotografiaForm(forms.Form):
    fotografia = forms.FileField(
        label="Nueva fotografía",
        widget=forms.ClearableFileInput(attrs={
            "accept": "image/jpeg,image/png",
            "class": "form-control",
            "data-max-bytes": MAX_FOTO_BYTES,
        }),
    )
