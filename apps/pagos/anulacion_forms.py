"""Formularios cerrados para solicitar, resolver y ejecutar una anulación."""

from django import forms

from .mensual_forms import FormularioMensual


class SolicitudAnulacionForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    motivo = forms.CharField(label="Motivo de la anulación", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))


class ResolucionAnulacionForm(FormularioMensual):
    observaciones = forms.CharField(
        label="Observaciones", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )


class RechazoAnulacionForm(ResolucionAnulacionForm):
    observaciones = forms.CharField(label="Motivo del rechazo", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))


class EjecutarAnulacionForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    confirmar = forms.BooleanField(label="Confirmo la anulación autorizada de este pago", required=True)
