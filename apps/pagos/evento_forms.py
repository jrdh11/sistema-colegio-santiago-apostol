from django import forms
from apps.academico.models import CicloEscolar,OfertaAcademica
from .mensual_forms import FormularioMensual
from .evento_models import Evento

class EventoForm(FormularioMensual):
    nombre=forms.CharField(max_length=150)
    descripcion=forms.CharField(label="Descripción",max_length=500,required=False)
    ciclo=forms.ModelChoiceField(queryset=CicloEscolar.objects.filter(activo=True))
    fecha_evento=forms.DateField(required=False,widget=forms.DateInput(attrs={"type":"date"}))
    fecha_limite=forms.DateField(label="Fecha límite para aportar",widget=forms.DateInput(attrs={"type":"date"}))
    monto=forms.DecimalField(label="Importe fijo Q",max_digits=9,decimal_places=2,min_value=.01)
    modalidad=forms.ChoiceField(choices=(("ESTUDIANTE", "Por estudiante"), ("FAMILIA", "Por familia")))
    alcance=forms.ChoiceField(choices=Evento._meta.get_field("alcance").choices)
    ofertas=forms.ModelMultipleChoiceField(label="Ofertas académicas (grado, carrera y jornada)",queryset=OfertaAcademica.objects.filter(disponible=True),required=False,widget=forms.CheckboxSelectMultiple(attrs={"class":"event-offer-options"}))
    voluntaria=forms.BooleanField(label="Aportación voluntaria: no condiciona matrícula, notas, documentos ni servicios educativos")
    fundamento=forms.CharField(label="Referencia de verificación institucional de procedencia normativa",max_length=1000,widget=forms.Textarea(attrs={"rows":2}))
    observaciones=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={"rows":2}))
    version=forms.IntegerField(widget=forms.HiddenInput,required=False)
    def __init__(self, *args, **kwargs):
        initial = kwargs.get("initial") or {}
        super().__init__(*args, **kwargs)
        if initial.get("modalidad") == "ENCARGADO":
            self.fields["modalidad"].choices += [("ENCARGADO", "Por encargado principal (histórico)")]
    def clean(self):
        # Selección múltiple legítima de ofertas, sin admitir parámetros ajenos.
        datos=forms.Form.clean(self)
        if set(self.data)-set(self.fields)-{"csrfmiddlewaretoken"}:raise forms.ValidationError("Campos desconocidos.")
        if hasattr(self.data,"getlist") and any(len(self.data.getlist(k))>1 for k in self.data if k!="ofertas"):raise forms.ValidationError("Campos repetidos.")
        return datos

class ConfirmacionForm(FormularioMensual):
    token=forms.CharField(widget=forms.HiddenInput)
    confirmar=forms.BooleanField(label="Confirmo la publicación voluntaria y los destinatarios revisados")

class AccionForm(FormularioMensual):
    accion=forms.ChoiceField(choices=[(x,x.title()) for x in ("CERRADO","CANCELADO","AMPLIAR","ACEPTADA","NO_PARTICIPA","SOLICITAR","APROBAR","RECHAZAR","EJECUTAR")])
    motivo=forms.CharField(max_length=2000,widget=forms.Textarea(attrs={"rows":2}))
    fecha=forms.DateField(required=False,widget=forms.DateInput(attrs={"type":"date"}))
    version=forms.IntegerField(required=False,widget=forms.HiddenInput)
    confirmar=forms.BooleanField(label="Confirmo esta operación")

class CobroEventoForm(FormularioMensual):
    token=forms.UUIDField(widget=forms.HiddenInput)
    confirmar=forms.BooleanField(label="Confirmo que recibí todo el importe en efectivo")
