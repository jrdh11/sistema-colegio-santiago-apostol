from django import forms
from .beca_models import BecaEstudiante
from .mensual_models import MESES
from .mensual_forms import FormularioMensual

class SolicitudBecaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    tipo = forms.ChoiceField(label="Tipo de beca", choices=BecaEstudiante.Tipo.choices)
    porcentaje = forms.DecimalField(label="Porcentaje de cobertura", max_digits=5, decimal_places=2, min_value=0.01, max_value=100, required=False)
    monto_fijo = forms.DecimalField(label="Monto fijo mensual (solo externa)", max_digits=10, decimal_places=2, min_value=0.01, required=False)
    mes_inicial = forms.TypedChoiceField(label="Desde", choices=MESES, coerce=int)
    mes_final = forms.TypedChoiceField(label="Hasta", choices=MESES, coerce=int)
    tercero_financiador = forms.CharField(label="Tercero financiador", max_length=180, required=False)
    motivo = forms.CharField(label="Motivo / observaciones", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    def clean(self):
        datos = super().clean()
        tipo = datos.get("tipo")
        porcentaje, monto = datos.get("porcentaje"), datos.get("monto_fijo")
        if (porcentaje is None) == (monto is None):
            self.add_error(None, "Indica un porcentaje o un monto fijo, no ambos.")
        if tipo == "INTERNA" and (monto is not None or datos.get("tercero_financiador")):
            self.add_error(None, "La beca interna utiliza exclusivamente porcentaje.")
        if tipo == "EXTERNA" and not datos.get("tercero_financiador"):
            self.add_error("tercero_financiador", "Identifica al tercero financiador.")
        if datos.get("mes_inicial", 1) > datos.get("mes_final", 10):
            self.add_error("mes_final", "El mes final debe ser igual o posterior al inicial.")
        return datos

class CapturaBecaForm(forms.Form):
    estudiante_becado = forms.BooleanField(label="Estudiante becado", required=False)
    beca_tipo = forms.ChoiceField(label="Tipo de beca", choices=(("", "Selecciona"), *BecaEstudiante.Tipo.choices), required=False)
    beca_porcentaje = forms.DecimalField(label="Porcentaje", required=False, max_digits=5, decimal_places=2, min_value=0.01, max_value=100)
    beca_monto_fijo = forms.DecimalField(label="Monto fijo mensual (solo externa)", required=False, max_digits=10, decimal_places=2, min_value=0.01)
    beca_mes_inicial = forms.TypedChoiceField(label="Mes inicial", choices=(("", "Selecciona"), *MESES), coerce=int, required=False)
    beca_mes_final = forms.TypedChoiceField(label="Mes final", choices=(("", "Selecciona"), *MESES), coerce=int, required=False)
    beca_tercero_financiador = forms.CharField(label="Tercero financiador", required=False, max_length=180)
    beca_motivo = forms.CharField(label="Motivo / observaciones", required=False, max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    def clean(self):
        datos = super().clean()
        if datos.get("estudiante_becado"):
            import uuid
            from .beca_services import CAMPOS
            valores = {c: datos.get("beca_"+c) for c in CAMPOS}
            valores["token_operacion"] = uuid.uuid4()
            validacion = SolicitudBecaForm(valores)
            if not validacion.is_valid():
                for campo, errores in validacion.errors.items():
                    self.add_error("beca_"+campo if "beca_"+campo in self.fields else None, errores)
        return datos

class ResolucionBecaForm(FormularioMensual):
    accion = forms.ChoiceField(choices=(("APROBADA", "Aprobar"), ("RECHAZADA", "Rechazar"), ("FINALIZADA", "Finalizar")))
    motivo = forms.CharField(label="Motivo", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    confirmar = forms.BooleanField(label="Confirmo esta resolución")

class AplicarBecaForm(FormularioMensual):
    token = forms.CharField(widget=forms.HiddenInput)
    motivo = forms.CharField(label="Motivo de la corrección financiera", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    confirmar = forms.BooleanField(label="Confirmo el cambio explícito de esta obligación sin generar pagos")


class EditarExternaForm(SolicitudBecaForm):
    tipo = forms.ChoiceField(choices=BecaEstudiante.Tipo.choices, initial="EXTERNA", disabled=True, widget=forms.HiddenInput)
    revision = forms.CharField(widget=forms.HiddenInput)
    confirmar = forms.BooleanField(label="Confirmo el cambio informativo; no modifica pagos ni saldos")
    finalizar = forms.BooleanField(label="Finalizar financiamiento", required=False)
