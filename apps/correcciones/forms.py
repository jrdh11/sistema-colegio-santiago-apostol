"""Propuestas de corrección con un catálogo cerrado y valores actuales visibles."""

from datetime import date

from django import forms
from django.db.models import TextField
from django.utils import timezone

from apps.academico.models import OfertaAcademica
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado
from apps.inscripciones.models import Inscripcion

from .catalog import CAMPOS_CORREGIBLES, valores_actuales


MODELOS_POR_ENTIDAD = {
    "estudiante": Estudiante, "encargado": Encargado,
    "relacion": EstudianteEncargado, "inscripcion": Inscripcion,
}
TITULOS_SECCIONES = {
    "estudiante": "Datos del estudiante", "encargado": "Encargado principal",
    "relacion": "Parentesco", "inscripcion": "Inscripción",
}


def nombre_campo(clave):
    return clave.replace(".", "_")


def valor_serializable(valor):
    if isinstance(valor, date):
        return valor.isoformat()
    if hasattr(valor, "pk"):
        return valor.pk
    return valor


def presentar_valor(clave, valor, inscripcion=None):
    """Presentación de valores auditados, sin mostrar estructuras JSON."""
    if valor in (None, ""):
        return "—"
    if clave == "encargado.cui":
        return "•••••••••" + str(valor)[-4:]
    if clave == "inscripcion.estudia_en_colegio":
        return "Sí" if valor else "No"
    if clave == "estudiante.fecha_nacimiento":
        try:
            return date.fromisoformat(str(valor)).strftime("%d/%m/%Y")
        except ValueError:
            return str(valor)
    if clave == "inscripcion.oferta":
        oferta = OfertaAcademica.objects.select_related(
            "ciclo_escolar", "jornada", "nivel", "carrera", "grado",
        ).filter(pk=valor).first()
        return str(oferta) if oferta else "Oferta no disponible"
    entidad, atributo = clave.split(".", 1)
    campo = MODELOS_POR_ENTIDAD[entidad]._meta.get_field(atributo)
    return dict(campo.choices).get(valor, valor) if campo.choices else valor


class FormularioCerrado(forms.Form):
    def clean(self):
        datos = super().clean()
        if self.is_bound:
            permitidos = {self.add_prefix(nombre) for nombre in self.fields} | {"csrfmiddlewaretoken"}
            duplicados = hasattr(self.data, "getlist") and any(
                len(self.data.getlist(nombre)) != 1 for nombre in self.data
            )
            if set(self.data) - permitidos or duplicados:
                raise forms.ValidationError("La solicitud contiene campos no permitidos.")
        return datos

    def preparar_campos(self):
        for nombre, campo in self.fields.items():
            campo.widget.attrs.setdefault(
                "class", "form-check-input" if isinstance(campo.widget, forms.CheckboxInput)
                else "form-select" if isinstance(campo.widget, forms.Select) else "form-control",
            )
            if self.is_bound and nombre in self.errors:
                campo.widget.attrs.update({
                    "aria-invalid": "true", "aria-describedby": f"{self[nombre].id_for_label}-errors",
                })


class SolicitudCorreccionForm(FormularioCerrado):
    motivo = forms.CharField(
        label="Motivo de la corrección", max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Indica el motivo de la corrección."},
    )

    def __init__(self, *args, inscripcion, **kwargs):
        self.inscripcion = inscripcion
        self.datos_actuales = valores_actuales(inscripcion)
        self.propuestas = {}
        super().__init__(*args, **kwargs)
        campos_formulario = {clave: definicion for clave, definicion in CAMPOS_CORREGIBLES.items()
                             if clave != "inscripcion.oferta"}
        for clave, definicion in campos_formulario.items():
            entidad, atributo = clave.split(".", 1)
            campo_modelo = MODELOS_POR_ENTIDAD[entidad]._meta.get_field(atributo)
            opciones = {"label": definicion.etiqueta}
            if clave == "estudiante.fecha_nacimiento":
                opciones["widget"] = forms.DateInput(
                    format="%Y-%m-%d",
                    attrs={"type": "date", "max": timezone.localdate().isoformat()},
                )
            elif isinstance(campo_modelo, TextField):
                opciones["widget"] = forms.Textarea(attrs={"rows": 2})
            campo = campo_modelo.formfield(**opciones)
            if clave in ("encargado.nombres", "encargado.apellidos"):
                campo.widget = forms.HiddenInput()
                campo.disabled = True
            if clave == "encargado.nombre_completo":
                campo.required = True
            if clave == "encargado.cui":
                campo.widget.attrs.update({"autocomplete": "off", "inputmode": "numeric", "maxlength": 13})
                campo.help_text = "Escribe el CUI corregido de 13 dígitos. El actual se muestra parcialmente. Deja vacío si no lo modificarás."
            nombre = nombre_campo(clave)
            self.fields[nombre] = campo
            self.initial[nombre] = "" if clave == "encargado.cui" else self.datos_actuales.get(clave)
        # El motivo se presenta después de los datos propuestos.
        self.order_fields([nombre_campo(clave) for clave in campos_formulario] + ["motivo"])
        self.preparar_campos()

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        for clave in CAMPOS_CORREGIBLES:
            if clave == "inscripcion.oferta":
                continue
            valor = valor_serializable(datos[nombre_campo(clave)])
            if clave == "encargado.cui" and not valor:
                continue
            if clave == "estudiante.codigo_personal":
                valor = (valor or "").strip().upper() or None
            if valor != self.datos_actuales.get(clave):
                self.propuestas[clave] = valor
        if not self.propuestas:
            raise forms.ValidationError("Modifica al menos un dato para solicitar una corrección.")
        return datos

    @property
    def secciones(self):
        resultado = []
        for entidad, titulo in TITULOS_SECCIONES.items():
            campos = [
                {
                    "campo": self[nombre_campo(clave)],
                    "actual": presentar_valor(clave, self.datos_actuales.get(clave), self.inscripcion),
                }
                for clave in CAMPOS_CORREGIBLES if clave in self.datos_actuales
                and nombre_campo(clave) in self.fields and clave.startswith(f"{entidad}.")
                and clave not in ("encargado.nombres", "encargado.apellidos")
            ]
            if campos:
                resultado.append({"titulo": titulo, "campos": campos})
        return resultado


class ObservacionesForm(FormularioCerrado):
    observaciones = forms.CharField(
        label="Observaciones de resolución", required=False, max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    def __init__(self, *args, requiere_identidad=False, **kwargs):
        super().__init__(*args, **kwargs)
        if requiere_identidad:
            self.fields["observaciones"].required = True
            self.fields["observaciones"].label = "Cómo se verificó la identidad (sin repetir el CUI)"
            self.fields["identidad_verificada"] = forms.BooleanField(
                label="Verifiqué institucionalmente la identidad del encargado y el CUI corregido",
                required=True,
            )
        self.preparar_campos()


class RechazoForm(ObservacionesForm):
    observaciones = forms.CharField(
        label="Motivo del rechazo", max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Indica el motivo del rechazo."},
    )
