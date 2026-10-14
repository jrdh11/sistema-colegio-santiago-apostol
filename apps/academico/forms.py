"""Validaciones de administración para relaciones de catálogo."""

from django import forms
from django.core.exceptions import ValidationError

from .models import NivelEducativo


class NivelEducativoAdminForm(forms.ModelForm):
    class Meta:
        model = NivelEducativo
        fields = "__all__"

    def clean_jornadas_permitidas(self):
        jornadas = self.cleaned_data["jornadas_permitidas"]
        if self.instance.pk and self.instance.ofertas.exclude(jornada__in=jornadas).exists():
            raise ValidationError("No se puede retirar una jornada utilizada por ofertas existentes.")
        return jornadas
