"""Formularios con listas cerradas de campos y roles institucionales."""

from django import forms
from django.contrib.auth import get_user_model

from .caja import HabilitacionCaja
from .evento_permisos import PERMISOS_EVENTO
from .personal_policy import puede_administrar_personal, roles_permitidos


class PersonalForm(forms.Form):
    def clean(self):
        datos = super().clean()
        if self.is_bound:
            permitidos = set(self.fields) | {"csrfmiddlewaretoken"}
            if set(self.data) - permitidos or any(
                len(self.data.getlist(nombre)) != 1
                for nombre in self.data if hasattr(self.data, "getlist")
            ):
                raise forms.ValidationError("La solicitud contiene campos no permitidos.")
        return datos

    def preparar_campos(self):
        for nombre, campo in self.fields.items():
            if not isinstance(campo.widget, forms.HiddenInput):
                campo.widget.attrs.setdefault(
                    "class", "form-check-input" if isinstance(campo.widget, forms.CheckboxInput)
                    else "form-select" if isinstance(campo.widget, forms.Select) else "form-control",
                )
            if self.is_bound and nombre in self.errors:
                campo.widget.attrs.update({
                    "aria-invalid": "true", "aria-describedby": f"id_{nombre}-errors",
                })


class CrearPersonalForm(PersonalForm):
    first_name = forms.CharField(label="Nombres", max_length=150)
    last_name = forms.CharField(label="Apellidos", max_length=150)
    username = get_user_model()._meta.get_field("username").formfield(label="Nombre de usuario")
    email = forms.EmailField(label="Correo electrónico", required=False, max_length=254)
    rol = forms.ChoiceField(label="Rol institucional")
    is_active = forms.BooleanField(label="Cuenta activa", required=False, initial=True)

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rol"].choices = [
            (rol, rol) for rol in roles_permitidos(actor)
            if puede_administrar_personal(actor, "crear", rol=rol)
        ]
        self.fields["username"].help_text = ""
        self.fields["username"].widget.attrs.update({"autocomplete": "off", "autocapitalize": "none"})
        self.preparar_campos()

    def clean_first_name(self):
        return " ".join(self.cleaned_data["first_name"].split())

    def clean_last_name(self):
        return " ".join(self.cleaned_data["last_name"].split())

    def clean_username(self):
        valor = get_user_model().normalize_username(self.cleaned_data["username"])
        if get_user_model().objects.filter(username=valor).exists():
            raise forms.ValidationError("Este nombre de usuario ya está registrado.")
        return valor


class EstadoPersonalForm(PersonalForm):
    is_active = forms.ChoiceField(
        label="Estado", choices=(("true", "Activa"), ("false", "Inactiva")),
        widget=forms.HiddenInput,
    )

    def __init__(self, *args, actor, cuenta, **kwargs):
        self.actor, self.cuenta = actor, cuenta
        kwargs.setdefault("initial", {"is_active": "false" if cuenta.is_active else "true"})
        super().__init__(*args, **kwargs)
        self.preparar_campos()

    def clean_is_active(self):
        return self.cleaned_data["is_active"] == "true"


class ConfirmarCredencialesForm(PersonalForm):
    confirmacion = forms.BooleanField(
        label="Restablecer la contraseña de esta cuenta",
        error_messages={"required": "Confirma el restablecimiento de credenciales."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparar_campos()


class ConfirmarCajaForm(PersonalForm):
    habilitada = forms.ChoiceField(
        choices=(("true", "Habilitar"), ("false", "Revocar")), widget=forms.HiddenInput,
    )
    confirmacion = forms.BooleanField(
        label="Confirmo la autorización de cobro de inscripción",
        error_messages={"required": "Confirma la decisión de autorización de caja."},
    )
    accion = forms.ChoiceField(
        choices=(("GUARDAR", "Guardar autorización"), ("REVOCAR", "Revocar caja")),
        required=False, widget=forms.HiddenInput,
    )
    actualizar_anulaciones = forms.BooleanField(required=False, initial=True, widget=forms.HiddenInput)
    permitir_anulaciones = forms.BooleanField(
        label="Solicitar y ejecutar anulaciones autorizadas", required=False,
    )

    def __init__(
        self, *args, habilitada=False, permite_anulaciones=False,
        tipo_cobro=HabilitacionCaja.TipoCobro.INSCRIPCION, **kwargs,
    ):
        kwargs.setdefault("initial", {
            "habilitada": "false" if habilitada else "true",
            "permitir_anulaciones": permite_anulaciones,
        })
        kwargs.setdefault("auto_id", f"id_caja_{tipo_cobro.lower()}_%s")
        super().__init__(*args, **kwargs)
        if tipo_cobro == HabilitacionCaja.TipoCobro.MENSUALIDAD:
            self.fields["confirmacion"].label = "Confirmo la autorización de cobro de mensualidades"
        if tipo_cobro == "EVENTO":
            self.fields["confirmacion"].label = "Confirmo la autorización independiente para cobrar cuotas extraordinarias"
        self.preparar_campos()
    def clean_habilitada(self):
        return self.cleaned_data["habilitada"] == "true"

    def clean(self):
        datos = super().clean()
        accion = datos.get("accion")
        if accion:
            datos["habilitada"] = accion == "GUARDAR"
        if accion == "REVOCAR":
            datos["permitir_anulaciones"] = False
        elif not datos.get("actualizar_anulaciones") and "permitir_anulaciones" not in self.data:
            # Los envíos anteriores no conceden ni revocan esta autorización.
            datos["permitir_anulaciones"] = None
        return datos


class DelegarCierreForm(PersonalForm):
    accion = forms.ChoiceField(choices=(("HABILITAR", "Habilitar supervisión"),
                                        ("REVOCAR", "Revocar supervisión")))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparar_campos()


class DelegarEventoForm(PersonalForm):
    codigo = forms.ChoiceField(choices=PERMISOS_EVENTO, widget=forms.HiddenInput)
    accion = forms.ChoiceField(choices=(("HABILITAR", "Habilitar"), ("REVOCAR", "Revocar")))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparar_campos()


class PermisosUnificadosForm(forms.Form):
    permisos = forms.MultipleChoiceField(required=False, widget=forms.CheckboxSelectMultiple)
    version = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, editables=(), version="", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["permisos"].choices = [(codigo, codigo) for codigo in sorted(editables)]
        if not self.is_bound:
            self.fields["version"].initial = version

    def clean(self):
        datos = super().clean()
        if self.is_bound and (set(self.data) - {"permisos", "version", "csrfmiddlewaretoken"}
                              or len(self.data.getlist("version")) != 1
                              or len(self.data.getlist("permisos")) != len(set(self.data.getlist("permisos")))):
            raise forms.ValidationError("La solicitud contiene campos no permitidos.")
        return datos
