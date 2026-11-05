from django import forms
from .beca_models import BecaEstudiante
from .mensual_models import MESES
from .mensual_forms import FormularioMensual

class SolicitudBecaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    tipo = forms.ChoiceField(choices=BecaEstudiante.Tipo.choices, initial="INTERNA", widget=forms.HiddenInput)
    modalidad = forms.ChoiceField(label="Tipo de beneficio", choices=(("PORCENTAJE", "Porcentaje"), ("MONTO_FIJO", "Monto fijo mensual")),
        widget=forms.RadioSelect(attrs={"class": "beca-radio"}))
    porcentaje = forms.IntegerField(label="Porcentaje", min_value=1, max_value=100, required=False,
        widget=forms.NumberInput(attrs={"step": "1", "min": "1", "max": "100"}))
    monto_fijo = forms.IntegerField(label="Monto fijo mensual (Q)", min_value=1, required=False,
        widget=forms.NumberInput(attrs={"step": "1", "min": "1"}))
    mes_inicial = forms.TypedChoiceField(label="Desde", choices=MESES, coerce=int)
    mes_final = forms.TypedChoiceField(label="Hasta", choices=MESES, coerce=int)
    motivo = forms.CharField(label="Motivo / observaciones", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    def clean(self):
        datos = super().clean()
        if datos.get("tipo") != "INTERNA":
            self.add_error("tipo", "Esta pantalla registra becas internas.")
        modalidad = datos.get("modalidad")
        porcentaje, monto = datos.get("porcentaje"), datos.get("monto_fijo")
        if modalidad == "PORCENTAJE" and (porcentaje is None or monto is not None):
            self.add_error(None, "Indica solo el porcentaje entero seleccionado.")
        if modalidad == "MONTO_FIJO" and (monto is None or porcentaje is not None):
            self.add_error(None, "Indica solo el monto fijo mensual entero seleccionado.")
        if datos.get("mes_inicial", 1) > datos.get("mes_final", 10):
            self.add_error("mes_final", "El mes final debe ser igual o posterior al inicial.")
        return datos

class CapturaBecaForm(forms.Form):
    beca_externa = forms.BooleanField(label="Beca externa", required=False)
    estudiante_becado = forms.BooleanField(label="Solicitar beca interna", required=False)
    beca_tipo = forms.ChoiceField(choices=BecaEstudiante.Tipo.choices, initial="INTERNA", disabled=True, widget=forms.HiddenInput)
    beca_modalidad = forms.ChoiceField(label="Tipo de beneficio", choices=(("PORCENTAJE", "Porcentaje"), ("MONTO_FIJO", "Monto fijo mensual")),
        widget=forms.RadioSelect(attrs={"class": "beca-radio"}), required=False)
    beca_porcentaje = forms.IntegerField(label="Porcentaje", required=False, min_value=1, max_value=100,
        widget=forms.NumberInput(attrs={"step": "1", "min": "1", "max": "100"}))
    beca_monto_fijo = forms.IntegerField(label="Monto fijo mensual (Q)", required=False, min_value=1,
        widget=forms.NumberInput(attrs={"step": "1", "min": "1"}))
    beca_mes_inicial = forms.TypedChoiceField(label="Mes inicial", choices=(("", "Selecciona"), *MESES), coerce=int, required=False)
    beca_mes_final = forms.TypedChoiceField(label="Mes final", choices=(("", "Selecciona"), *MESES), coerce=int, required=False)
    beca_motivo = forms.CharField(label="Motivo / observaciones", required=False, max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    def clean(self):
        datos = super().clean()
        if datos.get("estudiante_becado"):
            import uuid
            from .beca_services import CAMPOS
            valores = {c: datos.get("beca_"+c) for c in CAMPOS if c != "tercero_financiador"}
            valores["token_operacion"] = uuid.uuid4()
            valores["modalidad"] = datos.get("beca_modalidad") or (
                "PORCENTAJE" if datos.get("beca_porcentaje") is not None and datos.get("beca_monto_fijo") is None
                else "MONTO_FIJO" if datos.get("beca_monto_fijo") is not None and datos.get("beca_porcentaje") is None
                else None
            )
            validacion = SolicitudBecaForm(valores)
            if not validacion.is_valid():
                for campo, errores in validacion.errors.items():
                    self.add_error("beca_"+campo if "beca_"+campo in self.fields else None, errores)
            oferta = datos.get("oferta")
            if oferta and datos.get("beca_monto_fijo") is not None:
                tarifa = oferta.tarifas.filter(activo=True).first()
                if tarifa and datos["beca_monto_fijo"] > tarifa.mensualidad:
                    self.add_error("beca_monto_fijo", "El beneficio fijo no puede superar la mensualidad oficial.")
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
    modalidad = forms.CharField(required=False, widget=forms.HiddenInput)
    porcentaje = forms.DecimalField(label="Cobertura histórica (%)", max_digits=5, decimal_places=2, min_value=0.01, max_value=100, required=False)
    monto_fijo = forms.DecimalField(label="Cobertura histórica mensual (Q)", max_digits=10, decimal_places=2, min_value=0.01, required=False)
    tercero_financiador = forms.CharField(label="Tercero financiador histórico", max_length=180, required=False)
    motivo = forms.CharField(label="Motivo de la corrección", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    revision = forms.CharField(widget=forms.HiddenInput)
    confirmar = forms.BooleanField(label="Confirmo el cambio informativo; no modifica pagos ni saldos")
    finalizar = forms.BooleanField(label="Finalizar financiamiento", required=False)
    def clean(self):
        datos = FormularioMensual.clean(self)
        porcentaje, monto = datos.get("porcentaje"), datos.get("monto_fijo")
        if (porcentaje is None) == (monto is None):
            self.add_error(None, "Conserva exactamente una cobertura histórica.")
        if not datos.get("tercero_financiador"):
            self.add_error("tercero_financiador", "Identifica al tercero del registro histórico.")
        if datos.get("mes_inicial", 1) > datos.get("mes_final", 10):
            self.add_error("mes_final", "El mes final debe ser igual o posterior al inicial.")
        return datos
