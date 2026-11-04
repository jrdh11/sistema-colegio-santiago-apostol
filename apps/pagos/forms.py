"""Importes y confirmación explícita; las obligaciones proceden del servidor."""

from decimal import Decimal

from django import forms


def _estilizar(form):
    for name, field in form.fields.items():
        if isinstance(field.widget, forms.HiddenInput):
            continue
        field.widget.attrs.setdefault(
            "class", "form-check-input" if isinstance(field.widget, forms.CheckboxInput)
            else "form-select" if isinstance(field.widget, forms.Select) else "form-control",
        )
        if name in form.errors:
            field.widget.attrs.update({"aria-invalid": "true", "aria-describedby": f"{name}-errors"})


class PagoInicialForm(forms.Form):
    modalidad_pago = forms.ChoiceField(
        label="Modalidad", choices=(("TOTAL", "Pago completo"),),
        required=False, initial="TOTAL",
    )
    monto_pago = forms.DecimalField(
        label="Monto recibido", required=False, max_digits=9, decimal_places=2,
        min_value=Decimal("0.01"), widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01", "inputmode": "decimal"}),
    )
    confirmar_cobro = forms.BooleanField(label="Confirmo que recibí el efectivo", required=False)
    observaciones_pago = forms.CharField(
        label="Observaciones del cobro", max_length=1000, required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, *args, costo=None, **kwargs):
        self.costo = costo
        super().__init__(*args, **kwargs)
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        modalidad = datos.get("modalidad_pago") or "TOTAL"
        datos["modalidad_pago"] = modalidad
        if modalidad == "PARCIAL":
            monto = datos.get("monto_pago")
            if monto is None and "monto_pago" not in self.errors:
                self.add_error("monto_pago", "Ingresa el importe recibido.")
            elif monto is not None and self.costo is not None and monto > self.costo:
                self.add_error("monto_pago", "El importe no puede superar el costo de inscripción.")
        elif datos.get("monto_pago") is not None:
            self.add_error("monto_pago", "Para pago total deja el importe vacío; se calcula en el servidor.")
        if not datos.get("confirmar_cobro"):
            self.add_error("confirmar_cobro", "Confirma que recibiste el efectivo antes de registrar el pago.")
        return datos


class AbonoForm(forms.Form):
    monto = forms.DecimalField(
        label="Monto recibido", max_digits=9, decimal_places=2, min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01", "inputmode": "decimal"}),
    )
    observaciones = forms.CharField(label="Observaciones", max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    confirmar_cobro = forms.BooleanField(label="Confirmo que recibí el efectivo", required=True)
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, saldo, **kwargs):
        self.saldo = saldo
        super().__init__(*args, **kwargs)
        self.fields["monto"].widget.attrs["max"] = format(saldo, ".2f")
        self.fields["monto"].widget.attrs["readonly"] = True
        self.fields["monto"].initial = saldo
        self.fields["monto"].label = "Saldo completo a recibir"
        _estilizar(self)

    def clean_monto(self):
        monto = self.cleaned_data["monto"]
        if monto != self.saldo:
            raise forms.ValidationError("Debes recibir el saldo completo; no se admiten pagos parciales.")
        return monto
