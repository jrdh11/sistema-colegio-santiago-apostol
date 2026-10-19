"""Confirmaciones de control y custodia; el corte y los importes son del servidor."""

from django import forms
from django.contrib.auth import get_user_model

from .caja_forms import ArqueoCajaForm
from .forms import _estilizar
from .mensual_forms import FormularioMensual


class IniciarControlForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    confirmado = forms.BooleanField(label="Confirmo el inicio del control de caja")


class IniciarEntregaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    receptor = forms.ModelChoiceField(label="Responsable que recibe", queryset=None, empty_label="Selecciona una cuenta autorizada")
    confirmado = forms.BooleanField(label="Confirmo el inicio de la entrega de custodia")

    def __init__(self, *args, receptores, **kwargs):
        forms.Form.__init__(self, *args, **kwargs)
        self.fields["receptor"].queryset = get_user_model().objects.filter(pk__in=[cuenta.pk for cuenta in receptores]).order_by("first_name", "last_name", "pk")
        self.fields["receptor"].label_from_instance = lambda cuenta: cuenta.get_full_name() or cuenta.username
        _estilizar(self)


class InicializarCustodiaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    responsable = forms.ModelChoiceField(label="Responsable inicial de custodia", queryset=None, empty_label="Selecciona una cuenta autorizada")
    motivo = forms.CharField(label="Motivo de la asignación inicial", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    confirmado = forms.BooleanField(label="Confirmo la asignación inicial de custodia")

    def __init__(self, *args, responsables, **kwargs):
        forms.Form.__init__(self, *args, **kwargs)
        self.fields["responsable"].queryset = get_user_model().objects.filter(pk__in=[cuenta.pk for cuenta in responsables]).order_by("first_name", "last_name", "pk")
        self.fields["responsable"].label_from_instance = lambda cuenta: cuenta.get_full_name() or cuenta.username
        _estilizar(self)


class ConteoOperacionForm(ArqueoCajaForm):
    """Reutiliza la entrada cerrada y el cálculo de las trece denominaciones."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["observaciones"].label = "Observaciones del conteo"


class ConfirmarRecepcionForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    conciliacion = forms.UUIDField(required=False, widget=forms.HiddenInput)
    confirmar_separados = forms.BooleanField(required=False, label="Confirmo personalmente el conteo de los ingresos posteriores separados y el total recibido")
    confirmado = forms.BooleanField(label="Confirmo personalmente la recepción de la totalidad del efectivo contado")


class ConteoEntregaForm(ConteoOperacionForm):
    fondos_separados = forms.BooleanField(required=False, label="Los ingresos posteriores permanecieron separados del efectivo de este conteo")


class ConciliarEntregaForm(ConteoOperacionForm):
    separados = forms.BooleanField(label="Confirmo que estos ingresos posteriores permanecieron físicamente separados del conteo original")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["observaciones"].required = True
        self.fields["observaciones"].label = "Justificación de la separación y conciliación"


class CancelarEntregaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput(attrs={"id": "id_cancelar_token_operacion"}))
    motivo = forms.CharField(label="Motivo de cancelación", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    confirmado = forms.BooleanField(label="Confirmo la cancelación de esta entrega", widget=forms.CheckboxInput(attrs={"id": "id_cancelar_confirmado"}))
