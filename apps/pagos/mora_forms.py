from django import forms
from .mensual_forms import FormularioMensual

class ConfiguracionMoraForm(FormularioMensual):
    version = forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    habilitada = forms.BooleanField(label="Habilitar cobro de mora",required=False)
    accion_calendario = forms.ChoiceField(label="Días inhábiles",required=False,choices=(("","Conservar calendario"),("AGREGAR","Agregar fecha"),("RETIRAR","Retirar fecha")))
    fecha = forms.DateField(label="Fecha inhábil",required=False,widget=forms.DateInput(attrs={"type":"date"}))
    motivo_fecha = forms.CharField(label="Motivo del día inhábil",max_length=250,required=False)
    motivo = forms.CharField(label="Motivo del cambio",max_length=2000,widget=forms.Textarea(attrs={"rows":2}))
    confirmar = forms.BooleanField(label="Confirmo la configuración y su revisión institucional; no autoriza cargos retroactivos")

class LiquidacionMoraForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    accion = forms.ChoiceField(label="Acción",choices=(("REGISTRAR","Registrar cargo, sin recibir efectivo"),("COBRAR","Cobrar mora registrada"),("EXCEPTUAR","Registrar excepción institucional")))
    monto_mora = forms.DecimalField(label="Efectivo recibido para mora",required=False,min_value=0.01,max_value=25,decimal_places=2,max_digits=4)
    motivo = forms.CharField(label="Motivo de excepción (solo Dirección)",required=False,max_length=2000,widget=forms.Textarea(attrs={"rows":2}))
    confirmar = forms.BooleanField(label="Confirmo la acción seleccionada y, si es un cobro, que recibí el efectivo")
