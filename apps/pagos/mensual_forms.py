"""Confirmación de efectivo y propuestas de parcialidad con campos cerrados."""

from decimal import Decimal

from django import forms
from django.utils import timezone

from .forms import _estilizar


class FormularioMensual(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        if self.is_bound:
            if set(self.data) - {*self.fields, "csrfmiddlewaretoken"}:
                raise forms.ValidationError("El formulario contiene campos no permitidos.")
            if hasattr(self.data, "getlist") and any(len(self.data.getlist(key)) > 1 for key in self.data):
                raise forms.ValidationError("El formulario contiene campos repetidos.")
        return datos


class PrepararMensualidadesForm(FormularioMensual):
    confirmar = forms.BooleanField(label="Confirmo la preparación de las mensualidades", required=True)


class CobroMensualForm(FormularioMensual):
    tercero_financiador = forms.CharField(label="Tercero (solo si no hay financiamiento registrado)",max_length=180,required=False)
    confirmar_mora = forms.BooleanField(label="Confirmo el cargo único de Q25 cuando corresponda",required=False)
    aporte_familia = forms.DecimalField(label="Aporte de familia (solo mixto)",required=False,min_value=0.01,max_digits=10,decimal_places=2)
    aporte_tercero = forms.DecimalField(label="Aporte de tercero (solo mixto)",required=False,min_value=0.01,max_digits=10,decimal_places=2)
    origen_pago = forms.ChoiceField(label="Origen del efectivo", choices=(("FAMILIA", "Familia"), ("TERCERO", "Tercero financiador"), ("MIXTO", "Mixto: familia y tercero")), required=False, initial="FAMILIA")
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    confirmar_cobro = forms.BooleanField(label="Confirmo que recibí el efectivo", required=True)
    observaciones = forms.CharField(
        label="Observaciones", max_length=1000, required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )


class CobroLoteMensualForm(FormularioMensual):
    revision = forms.CharField(widget=forms.HiddenInput)
    confirmar_cobro = forms.BooleanField(label="Confirmo que recibí el efectivo")
    confirmar_mora = forms.BooleanField(label="Confirmo los cargos de mora indicados", required=False)
    origen_pago = forms.ChoiceField(label="Origen del efectivo", choices=(
        ("FAMILIA", "Familia"), ("TERCERO", "Tercero financiador"),
    ), initial="FAMILIA")
    tercero_financiador = forms.CharField(label="Tercero financiador", max_length=180, required=False)
    observaciones = forms.CharField(label="Observaciones", max_length=1000, required=False,
                                   widget=forms.Textarea(attrs={"rows": 2}))


class SolicitudParcialForm(FormularioMensual):
    origen_pago = forms.ChoiceField(label="Origen del efectivo", choices=(("FAMILIA", "Familia"), ("TERCERO", "Tercero de beca externa")), required=False, initial="FAMILIA")
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    monto = forms.DecimalField(
        label="Monto solicitado", max_digits=9, decimal_places=2, min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01", "inputmode": "decimal"}),
    )
    motivo = forms.CharField(label="Justificación", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, saldo, **kwargs):
        self.saldo = saldo
        super().__init__(*args, **kwargs)
        self.fields["monto"].widget.attrs["max"] = format(max(Decimal("0.00"), saldo - Decimal("0.01")), ".2f")

    def clean_monto(self):
        monto = self.cleaned_data["monto"]
        if monto >= self.saldo:
            raise forms.ValidationError("El monto parcial debe ser menor que el saldo. Para cubrirlo utiliza Pago completo.")
        return monto


class AprobarParcialForm(FormularioMensual):
    vigente_hasta = forms.DateTimeField(
        label="Válida hasta", input_formats=("%Y-%m-%dT%H:%M",),
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )
    observaciones = forms.CharField(
        label="Observaciones", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def clean_vigente_hasta(self):
        fecha = self.cleaned_data["vigente_hasta"]
        if fecha <= timezone.now():
            raise forms.ValidationError("La vigencia debe finalizar en una fecha y hora futuras.")
        return fecha


class RechazarParcialForm(FormularioMensual):
    observaciones = forms.CharField(label="Motivo del rechazo", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
