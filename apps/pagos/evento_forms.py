"""Formulario de aportaciones voluntarias con selección de ofertas por grupo."""
from django import forms
from django.db.models import Q
from django.utils import timezone
from apps.academico.models import CicloEscolar, OfertaAcademica, Jornada, NivelEducativo
from .mensual_forms import FormularioMensual
from .evento_models import Evento
from .forms import _estilizar


class EventoForm(FormularioMensual):
    nombre = forms.CharField(max_length=150)
    descripcion = forms.CharField(label="Descripción", max_length=500, required=False)
    ciclo = forms.ModelChoiceField(queryset=CicloEscolar.objects.filter(activo=True))
    fecha_evento = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    fecha_limite = forms.DateField(label="Fecha límite para aportar", widget=forms.DateInput(attrs={"type": "date"}))
    monto = forms.DecimalField(label="Importe fijo Q", max_digits=9, decimal_places=2, min_value=.01)
    modalidad = forms.ChoiceField(choices=(("ESTUDIANTE", "Por estudiante"), ("FAMILIA", "Por familia")))
    alcance = forms.ChoiceField(choices=Evento._meta.get_field("alcance").choices)
    jornadas = forms.ModelMultipleChoiceField(
        label="Seleccionar por jornada", queryset=Jornada.objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "event-offer-options"}),
        help_text="Incluye todos los grados disponibles de las jornadas seleccionadas.",
    )
    niveles = forms.ModelMultipleChoiceField(
        label="Seleccionar por nivel", queryset=NivelEducativo.objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "event-offer-options"}),
        help_text="Incluye todos los grados disponibles de los niveles seleccionados.",
    )
    ofertas = forms.ModelMultipleChoiceField(
        label="Seleccionar por grado o carrera", queryset=OfertaAcademica.objects.none(),
        required=False, widget=forms.CheckboxSelectMultiple(attrs={"class": "event-offer-options"}),
        help_text="Se puede combinar jornadas, niveles y grados; se incluirá cada oferta una sola vez.",
    )
    voluntaria = forms.BooleanField(
        label="Aportación voluntaria: no condiciona matrícula, notas, documentos ni servicios educativos"
    )
    observaciones = forms.CharField(max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    version = forms.IntegerField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, **kwargs):
        initial = kwargs.get("initial") or {}
        forms.Form.__init__(self, *args, **kwargs)
        if initial.get("modalidad") == "ENCARGADO":
            self.fields["modalidad"].choices += [("ENCARGADO", "Por encargado principal (histórico)")]

        # Por defecto, usar el año actual cuando esté activo; en otro caso,
        # el ciclo activo más reciente. La selección sigue siendo editable.
        if not self.is_bound and not initial.get("ciclo"):
            ciclos = CicloEscolar.objects.filter(activo=True)
            elegido = ciclos.filter(anio=timezone.localdate().year).first() or ciclos.order_by("-anio").first()
            if elegido:
                self.initial["ciclo"] = elegido.pk

        ciclo = self.data.get("ciclo") if self.is_bound else self.initial.get("ciclo")
        ciclo_id = getattr(ciclo, "pk", ciclo)
        try:
            ciclo_id = int(ciclo_id)
        except (TypeError, ValueError):
            ciclo_id = None
        ofertas = OfertaAcademica.objects.filter(
            ciclo_escolar_id=ciclo_id, disponible=True, ciclo_escolar__activo=True,
        ).select_related("jornada", "nivel", "carrera", "grado")
        self.fields["ofertas"].queryset = ofertas
        self.fields["jornadas"].queryset = Jornada.objects.filter(
            activo=True, ofertas__in=ofertas,
        ).distinct().order_by("nombre")
        self.fields["niveles"].queryset = NivelEducativo.objects.filter(
            activo=True, ofertas__in=ofertas,
        ).distinct().order_by("orden", "nombre")
        _estilizar(self)

    def clean(self):
        # Solo ofertas/jornadas/niveles permiten múltiples valores.
        datos = forms.Form.clean(self)
        if set(self.data) - set(self.fields) - {"csrfmiddlewaretoken"}:
            raise forms.ValidationError("Campos desconocidos.")
        multiples = {"ofertas", "jornadas", "niveles"}
        if hasattr(self.data, "getlist") and any(
            len(self.data.getlist(k)) > 1 for k in self.data if k not in multiples
        ):
            raise forms.ValidationError("Campos repetidos.")

        if self.errors:
            return datos
        seleccionados = list(datos.get("ofertas") or ())
        jornadas = datos.get("jornadas")
        niveles = datos.get("niveles")
        if datos.get("alcance") == "GENERAL":
            if seleccionados or jornadas or niveles:
                raise forms.ValidationError("El alcance general no requiere seleccionar ofertas académicas.")
            return datos
        if datos.get("alcance") == "OFERTAS":
            filtros = Q(pk__in=[item.pk for item in seleccionados])
            if jornadas:
                filtros |= Q(jornada__in=jornadas)
            if niveles:
                filtros |= Q(nivel__in=niveles)
            # Expandir únicamente a ofertas disponibles del ciclo seleccionado.
            elegibles = self.fields["ofertas"].queryset.filter(filtros).distinct()
            if not elegibles.exists():
                self.add_error("ofertas", "Seleccioná al menos una jornada, nivel o grado.")
            datos["ofertas"] = list(elegibles)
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
