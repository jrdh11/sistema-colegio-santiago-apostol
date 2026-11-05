"""Formularios institucionales cerrados, sin campos de carga de archivos."""

from django import forms

from apps.academico.models import Carrera, CicloEscolar, Grado, NivelEducativo

from .models import DocumentoInscripcion, RequisitoDocumental, TipoDocumento
from .policy import puede_configurar_requisitos, puede_corregir_documentacion


class FormularioDocumental(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            if not isinstance(campo.widget, forms.HiddenInput):
                campo.widget.attrs.setdefault(
                    "class", "form-check-input" if isinstance(campo.widget, forms.CheckboxInput)
                    else "form-select" if isinstance(campo.widget, forms.Select) else "form-control",
                )

    def clean(self):
        datos = super().clean()
        if self.is_bound:
            if set(self.data) - {*self.fields, "csrfmiddlewaretoken"}:
                raise forms.ValidationError("El formulario contiene campos no permitidos.")
            if hasattr(self.data, "getlist") and any(len(self.data.getlist(key)) > 1 for key in self.data):
                raise forms.ValidationError("El formulario contiene campos repetidos.")
        return datos

    def preparar_campos(self):
        for nombre, campo in self.fields.items():
            if campo.help_text:
                campo.widget.attrs["aria-describedby"] = f"{nombre}-help"
        if self.is_bound:
            for nombre in self.errors:
                if nombre in self.fields:
                    ayuda = f"{nombre}-help " if self.fields[nombre].help_text else ""
                    self.fields[nombre].widget.attrs.update({"aria-invalid": "true", "aria-describedby": f"{ayuda}{nombre}-errors"})


class PrepararListaForm(FormularioDocumental):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    confirmado = forms.BooleanField(label="Confirmo la preparación de los requisitos aplicables", required=True)


class TipoDocumentoForm(FormularioDocumental):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    codigo = forms.SlugField(label="Código", max_length=60)
    nombre = forms.CharField(label="Nombre", max_length=180)
    descripcion = forms.CharField(label="Descripción", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    ambito = forms.ChoiceField(label="Ámbito")
    orden = forms.IntegerField(label="Orden", min_value=1, initial=1)
    activo = forms.BooleanField(label="Activo", required=False, initial=True)

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ambito"].choices = [
            (valor, etiqueta) for valor, etiqueta in TipoDocumento._meta.get_field("ambito").choices
            if puede_configurar_requisitos(actor, valor)
        ]


class EditarTipoDocumentoForm(FormularioDocumental):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    version_revisada = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    nombre = forms.CharField(label="Nombre", max_length=180)
    descripcion = forms.CharField(label="Descripción", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    orden = forms.IntegerField(label="Orden", min_value=1)
    activo = forms.BooleanField(label="Activo", required=False)
    motivo = forms.CharField(label="Motivo del cambio", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))


class RequisitoForm(FormularioDocumental):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    tipo_documento = forms.ModelChoiceField(label="Documento", queryset=TipoDocumento.objects.none())
    ciclo_escolar = forms.ModelChoiceField(label="Ciclo escolar", queryset=CicloEscolar.objects.none())
    nivel = forms.ModelChoiceField(label="Nivel", queryset=NivelEducativo.objects.none(), required=False, empty_label="Todos los niveles")
    carrera = forms.ModelChoiceField(label="Carrera", queryset=Carrera.objects.none(), required=False, empty_label="Todas las carreras aplicables")
    grado = forms.ModelChoiceField(label="Grado", queryset=Grado.objects.none(), required=False, empty_label="Todos los grados aplicables")
    condicion = forms.ChoiceField(label="Condición del estudiante")
    obligatorio = forms.BooleanField(
        label="Requisito obligatorio", required=False, initial=False,
        help_text="Marca esta opción únicamente con confirmación institucional.",
    )
    vigente = forms.BooleanField(label="Regla vigente", required=False, initial=True)
    motivo = forms.CharField(label="Motivo de la nueva versión", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, actor, requisito=None, **kwargs):
        self.requisito = requisito
        super().__init__(*args, **kwargs)
        ambitos = [
            valor for valor, _ in TipoDocumento._meta.get_field("ambito").choices
            if puede_configurar_requisitos(actor, valor)
        ]
        self.fields["tipo_documento"].queryset = TipoDocumento.objects.filter(ambito__in=ambitos).order_by("orden", "nombre")
        self.fields["ciclo_escolar"].queryset = CicloEscolar.objects.order_by("-anio")
        self.fields["nivel"].queryset = NivelEducativo.objects.order_by("orden", "nombre")
        self.fields["carrera"].queryset = Carrera.objects.select_related("nivel").order_by("nivel__orden", "nombre")
        self.fields["grado"].queryset = Grado.objects.select_related("nivel").order_by("nivel__orden", "orden", "nombre")
        self.fields["condicion"].choices = RequisitoDocumental._meta.get_field("condicion").choices
        if requisito:
            self.fields["motivo"].required = True
            for nombre in ("tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado", "condicion"):
                self.fields[nombre].disabled = True
        else:
            self.fields.pop("motivo")

    def clean(self):
        datos = super().clean()
        nivel, carrera, grado = (datos.get(campo) for campo in ("nivel", "carrera", "grado"))
        if carrera and (nivel is None or carrera.nivel_id != nivel.pk):
            self.add_error("carrera", "La carrera debe pertenecer al nivel seleccionado.")
        if grado and (nivel is None or grado.nivel_id != nivel.pk):
            self.add_error("grado", "El grado debe pertenecer al nivel seleccionado.")
        return datos


class EstadoDocumentoForm(FormularioDocumental):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    version_revisada = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    estado = forms.ChoiceField(label="Estado")
    observaciones = forms.CharField(label="Observaciones", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    motivo = forms.CharField(label="Motivo de la corrección", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    confirmado = forms.BooleanField(label="Confirmo la corrección de este registro", required=False)

    def __init__(self, *args, actor, documento, **kwargs):
        self.documento = documento
        self.puede_corregir = puede_corregir_documentacion(actor)
        super().__init__(*args, **kwargs)
        permitidos = {"PENDIENTE", "RECIBIDO", "EN_PODER_COLEGIO", "OBSERVADO", "NO_APLICA"} if self.puede_corregir else {"RECIBIDO", "EN_PODER_COLEGIO", "OBSERVADO"}
        if documento.lista.finalidad == "ARCHIVO":
            permitidos = {"PENDIENTE", "VERIFICADO", "EN_PODER_COLEGIO", "NO_LOCALIZADO", "NO_APLICA"} if self.puede_corregir else {"VERIFICADO", "EN_PODER_COLEGIO", "NO_LOCALIZADO"}
        self.fields["estado"].choices = [
            (valor, etiqueta) for valor, etiqueta in DocumentoInscripcion._meta.get_field("estado").choices
            if valor in permitidos
        ]
        if not self.puede_corregir:
            self.fields.pop("motivo")
            self.fields.pop("confirmado")
            if documento.estado in {"RECIBIDO", "VERIFICADO", "EN_PODER_COLEGIO", "NO_APLICA"}:
                self.fields["estado"].choices = [(documento.estado, documento.get_estado_display())]
                self.fields["estado"].disabled = True

    def clean(self):
        datos = super().clean()
        destino = datos.get("estado")
        if destino in ("OBSERVADO", "NO_LOCALIZADO") and not datos.get("observaciones"):
            self.add_error("observaciones", "Indica la observación del documento.")
        correccion = destino != self.documento.estado and (
            self.documento.estado in {"RECIBIDO", "VERIFICADO", "EN_PODER_COLEGIO", "NO_APLICA"} or destino in {"PENDIENTE", "NO_APLICA"}
        )
        if correccion and self.puede_corregir:
            if not datos.get("motivo"):
                self.add_error("motivo", "Justifica la corrección del registro documental.")
            if not datos.get("confirmado"):
                self.add_error("confirmado", "Confirma la corrección antes de guardar.")
        return datos


class RevisionListaForm(FormularioDocumental):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    huella = forms.CharField(max_length=64, widget=forms.HiddenInput)
    motivo = forms.CharField(label="Motivo de actualización", max_length=2000, widget=forms.Textarea(attrs={"rows":2}))
    confirmado = forms.BooleanField(label="Confirmo las diferencias y la conservación del historial")
