"""Entrada cerrada de apertura, conteo físico y confirmación de cierre."""

from decimal import Decimal

from django import forms

from .mensual_forms import FormularioMensual
from .forms import _estilizar
from .denominaciones import DENOMINACIONES, MAX_CANTIDAD, cantidad_validada, normalizar_desglose, total_desglose, totales_desglose
from .caja_control_services import ENTIDADES_DEPOSITO_CORTE


def campo_importe(etiqueta):
    return forms.DecimalField(
        label=etiqueta, max_digits=10, decimal_places=2, min_value=Decimal("0.00"),
        widget=forms.NumberInput(attrs={"min": "0.00", "step": "0.01", "inputmode": "decimal"}),
    )


class AperturaCajaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    fondo_inicial = campo_importe("Fondo inicial en efectivo")
    autorizacion_fondo = forms.ChoiceField(label="Fondo excepcional autorizado", choices=(), required=False)
    confirmado = forms.BooleanField(label="Confirmo el fondo inicial y la apertura", required=True)
    confirmar_excepcional = forms.BooleanField(label="Confirmo una nueva jornada en esta misma fecha", required=False)
    motivo_excepcional = forms.CharField(
        label="Motivo excepcional", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, *args, propuesto=None, autorizaciones=(), **kwargs):
        # Configurar los campos antes de que el estilizador consulte form.errors
        # y dispare la validación de un POST ligado.
        forms.Form.__init__(self, *args, **kwargs)
        if propuesto is not None:
            self.fields["fondo_inicial"].disabled = True
            self.fields["fondo_inicial"].initial = propuesto
        self.fields["autorizacion_fondo"].choices = [("", "Seleccionar autorización")] + [
            (str(registro.identificador), f"Q{registro.fondo_autorizado:.2f} · {registro.motivo[:60]}")
            for registro in autorizaciones
        ]
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        if datos.get("confirmar_excepcional") and not datos.get("motivo_excepcional"):
            self.add_error("motivo_excepcional", "Indica el motivo para abrir otra jornada del mismo día.")
        return datos


class CantidadDenominacionField(forms.IntegerField):
    def to_python(self, value):
        return cantidad_validada(value)


class ArqueoCajaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    observaciones = forms.CharField(
        label="Observaciones del arqueo", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    confirmado = forms.BooleanField(label="Confirmo el conteo físico de la caja", required=True)

    def __init__(self, *args, esperado=None, **kwargs):
        self.esperado = esperado
        # Los campos cerrados deben existir antes del primer full_clean que
        # realiza el estilizador al consultar los errores del formulario.
        forms.Form.__init__(self, *args, **kwargs)
        for denominacion in DENOMINACIONES:
            self.fields[denominacion.campo] = CantidadDenominacionField(
                label=f"Cantidad de {denominacion.tipo.lower()} {denominacion.etiqueta}",
                required=False, min_value=0, max_value=MAX_CANTIDAD,
                widget=forms.NumberInput(attrs={
                    "min": "0", "max": str(MAX_CANTIDAD), "step": "1", "inputmode": "numeric",
                    "placeholder": "0", "data-denominacion": denominacion.centavos,
                    "data-tipo": denominacion.tipo, "autocomplete": "off",
                }),
            )
        _estilizar(self)

    def _cantidades_visibles(self):
        cantidades = {}
        for denominacion in DENOMINACIONES:
            valor = self[denominacion.campo].value()
            try:
                cantidades[denominacion.campo] = cantidad_validada(valor)
            except forms.ValidationError:
                cantidades[denominacion.campo] = 0
        return cantidades

    @property
    def grupos_denominaciones(self):
        cantidades = self._cantidades_visibles()
        return [{
            "titulo": titulo, "tipo": tipo,
            "filas": [{
                "campo": self[denominacion.campo], "etiqueta": denominacion.etiqueta,
                "centavos": denominacion.centavos, "tipo": tipo,
                "subtotal": denominacion.valor * cantidades[denominacion.campo],
            } for denominacion in DENOMINACIONES if denominacion.tipo == tipo],
        } for tipo, titulo in (("BILLETE", "Billetes"), ("MONEDA", "Monedas"))]

    @property
    def totales(self):
        totales = totales_desglose(self._cantidades_visibles())
        return {**totales, "diferencia": totales["total"] - (self.esperado or Decimal("0.00"))}

    def clean(self):
        datos = super().clean()
        if all(denominacion.campo in datos for denominacion in DENOMINACIONES):
            datos["desglose"] = normalizar_desglose({denominacion.campo: datos[denominacion.campo] for denominacion in DENOMINACIONES})
            datos["total_contado"] = total_desglose(datos["desglose"])
        contado = datos.get("total_contado")
        if contado is not None and self.esperado is not None and contado != self.esperado and not datos.get("observaciones"):
            self.add_error("observaciones", "Justifica la diferencia entre el efectivo contado y el esperado.")
        return datos


class ArqueoCierreUnificadoForm(ArqueoCajaForm):
    confirmado = None
    observaciones = forms.CharField(
        label="Observaciones del cierre", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    motivo_fuera_fecha = forms.CharField(
        label="Motivo del cierre fuera de la fecha operativa", max_length=2000,
        required=False, widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, *args, conciliacion_pendiente=False, fuera_fecha=False, **kwargs):
        self.conciliacion_pendiente = conciliacion_pendiente
        self.fuera_fecha = fuera_fecha
        super().__init__(*args, **kwargs)

    def clean(self):
        datos = super().clean()
        if self.conciliacion_pendiente and not datos.get("observaciones"):
            self.add_error("observaciones", "Justifica el importe pendiente de conciliación.")
        if self.fuera_fecha and not datos.get("motivo_fuera_fecha"):
            self.add_error("motivo_fuera_fecha", "Indica por qué se solicita el cierre fuera de la fecha operativa.")
        return datos


class CompletarSolicitudCierreForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    arqueo_revisado = forms.UUIDField(widget=forms.HiddenInput)
    observaciones = forms.CharField(
        label="Observaciones del cierre", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    motivo_fuera_fecha = forms.CharField(
        label="Motivo del cierre fuera de la fecha operativa", max_length=2000,
        required=False, widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, *args, incidencias=False, fuera_fecha=False, **kwargs):
        self.incidencias = incidencias
        self.fuera_fecha = fuera_fecha
        super().__init__(*args, **kwargs)

    def clean(self):
        datos = super().clean()
        if self.incidencias and not datos.get("observaciones"):
            self.add_error("observaciones", "Justifica la diferencia o el importe pendiente de conciliación.")
        if self.fuera_fecha and not datos.get("motivo_fuera_fecha"):
            self.add_error("motivo_fuera_fecha", "Indica por qué se solicita el cierre fuera de la fecha operativa.")
        return datos


class CierreCajaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    arqueo_revisado = forms.UUIDField(widget=forms.HiddenInput)
    confirmado = forms.BooleanField(label="Confirmo el cierre definitivo de esta jornada", required=True)
    confirmar_incidencias = forms.BooleanField(label="Confirmo la revisión de las diferencias y los importes por conciliar", required=False)
    observaciones = forms.CharField(
        label="Observaciones del cierre", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    motivo_fuera_fecha = forms.CharField(
        label="Motivo del cierre fuera de la fecha operativa", max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, *args, incidencias=False, fuera_fecha=False, **kwargs):
        self.incidencias = incidencias
        self.fuera_fecha = fuera_fecha
        super().__init__(*args, **kwargs)

    def clean(self):
        datos = super().clean()
        if self.incidencias:
            if not datos.get("confirmar_incidencias"):
                self.add_error("confirmar_incidencias", "Confirma que revisaste las diferencias y los importes por conciliar.")
            if not datos.get("observaciones"):
                self.add_error("observaciones", "Justifica el cierre con diferencias o importes por conciliar.")
        if self.fuera_fecha and not datos.get("motivo_fuera_fecha"):
            self.add_error("motivo_fuera_fecha", "Indica por qué la jornada se cierra fuera de su fecha operativa.")
        return datos


class DecisionCierreForm(FormularioMensual):
    motivo_aprobacion_fuera_fecha = forms.CharField(
        label="Motivo de aprobación fuera de fecha",
        max_length=2000, required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    decision = forms.ChoiceField(choices=(("APROBAR", "Aprobar cierre"), ("RECHAZAR", "Rechazar cierre")))
    motivo = forms.CharField(label="Motivo del rechazo", max_length=2000, required=False,
                             widget=forms.Textarea(attrs={"rows": 2}))
    confirmado = forms.BooleanField(required=False, widget=forms.HiddenInput)

    def clean(self):
        datos = super().clean()
        if datos.get("decision") == "RECHAZAR" and not datos.get("motivo", "").strip():
            self.add_error("motivo", "Explica el rechazo.")
        return datos


class CancelarCierreForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    motivo = forms.CharField(label="Motivo de cancelación", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
    confirmado = forms.BooleanField(label="Confirmo la cancelación del arqueo final", required=True)


class CorteCajaForm(ArqueoCajaForm):
    observaciones = forms.CharField(label="Observaciones del corte", max_length=2000, required=False,
                                    widget=forms.Textarea(attrs={"rows": 2}))
    retirar_deposito = forms.BooleanField(label="Realizar retiro para depósito bancario", required=False)
    monto_retiro = forms.DecimalField(label="Monto del retiro", max_digits=10, decimal_places=2,
                                      min_value=Decimal("0.01"), required=False,
                                      widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}))
    entidad_financiera = forms.ChoiceField(
        label="Entidad financiera", required=False,
        choices=[("", "Selecciona una entidad financiera")] + [(nombre, nombre) for nombre in ENTIDADES_DEPOSITO_CORTE],
    )
    observaciones_retiro = forms.CharField(label="Observaciones del retiro", max_length=2000,
                                           required=False, widget=forms.Textarea(attrs={"rows": 2}))
    confirmado = forms.BooleanField(label="Confirmo el registro del corte de caja", required=True)

    def clean(self):
        datos = super().clean()
        if datos.get("retirar_deposito"):
            if datos.get("monto_retiro") is None and "monto_retiro" not in self.errors:
                self.add_error("monto_retiro", "Indica el monto del retiro bancario.")
            if not datos.get("entidad_financiera"):
                self.add_error("entidad_financiera", "Indica la entidad financiera.")
        elif any(datos.get(campo) for campo in ("monto_retiro", "entidad_financiera", "observaciones_retiro")):
            self.add_error("retirar_deposito", "Selecciona el retiro bancario para registrar sus datos.")
        return datos


class RetiroCajaForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    monto = forms.DecimalField(label="Monto del retiro", max_digits=10, decimal_places=2, min_value=Decimal("0.01"),
                               widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}))
    destinatario = forms.CharField(label="Entidad financiera", max_length=200)
    observaciones = forms.CharField(label="Observaciones", max_length=2000, required=False,
                                    widget=forms.Textarea(attrs={"rows": 2}))
    confirmado = forms.BooleanField(label="Confirmo la entrega física de este efectivo", required=True)

class EvidenciaDepositoForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    numero_boleta = forms.CharField(label="Número de boleta bancaria", max_length=120)
    fecha_deposito = forms.DateField(label="Fecha del depósito", widget=forms.DateInput(attrs={"type": "date"}))
    monto_depositado = forms.DecimalField(label="Monto depositado", max_digits=10, decimal_places=2,
                                          min_value=Decimal("0.01"), widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}))
    referencia_bancaria = forms.CharField(label="Referencia bancaria (opcional)", max_length=120, required=False)
    observaciones = forms.CharField(label="Observaciones", max_length=2000, required=False)
    confirmado = forms.BooleanField(label="Confirmo la evidencia bancaria", required=True)


class AutorizacionFondoForm(FormularioMensual):
    token_operacion = forms.UUIDField(widget=forms.HiddenInput)
    fondo = campo_importe("Fondo físico autorizado")
    motivo = forms.CharField(label="Justificación de la diferencia", max_length=2000,
                             widget=forms.Textarea(attrs={"rows": 2}))
    confirmado = forms.BooleanField(label="Autorizo expresamente este fondo excepcional", required=True)


class FiltrosCajaForm(FormularioMensual):
    desde = forms.DateField(label="Desde", widget=forms.DateInput(attrs={"type": "date"}), required=False)
    hasta = forms.DateField(label="Hasta", widget=forms.DateInput(attrs={"type": "date"}), required=False)
    cajero = forms.ChoiceField(label="Cajero", choices=(), required=False)
    tipo = forms.ChoiceField(
        label="Tipo", required=False,
        choices=(("", "Todos"), ("INSCRIPCION", "Inscripción"), ("MENSUALIDAD", "Mensualidad"), ("EVENTO", "Cuotas extraordinarias / eventos"), ("DEPOSITO", "Depósito bancario"), ("PROVEEDOR", "Pago a proveedor")),
    )
    estado = forms.ChoiceField(
        label="Estado administrativo", required=False,
        choices=(("", "Todos"), ("CONFIRMADO", "Confirmado"), ("ANULADO", "Anulado")),
    )

    def __init__(self, *args, cajeros=(), direccion=False, **kwargs):
        forms.Form.__init__(self, *args, **kwargs)
        choices = [(str(cuenta.pk), cuenta.get_full_name() or cuenta.username) for cuenta in cajeros]
        self.fields["cajero"].choices = ([("", "Todos")] if direccion else []) + choices
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        if datos.get("desde") and datos.get("hasta") and datos["desde"] > datos["hasta"]:
            self.add_error("hasta", "La fecha final no puede ser anterior a la fecha inicial.")
        return datos


class FiltrosDepositosForm(FormularioMensual):
    desde = forms.DateField(label="Desde", widget=forms.DateInput(attrs={"type": "date"}), required=False)
    hasta = forms.DateField(label="Hasta", widget=forms.DateInput(attrs={"type": "date"}), required=False)
    responsable = forms.ChoiceField(label="Responsable", required=False)
    estado = forms.ChoiceField(label="Estado", required=False, choices=(
        ("", "Todos"), ("PENDIENTE", "Pendiente"), ("COMPROBADO", "Comprobado"),
    ))

    def __init__(self, *args, responsables=(), **kwargs):
        forms.Form.__init__(self, *args, **kwargs)
        self.fields["responsable"].choices = [("", "Todos")] + [
            (str(usuario.pk), usuario.get_full_name() or usuario.username) for usuario in responsables
        ]
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        if datos.get("desde") and datos.get("hasta") and datos["desde"] > datos["hasta"]:
            self.add_error("hasta", "La fecha final no puede ser anterior a la fecha inicial.")
        return datos


class RangoCajaForm(FormularioMensual):
    desde = forms.DateField(label="Desde", widget=forms.DateInput(attrs={"type": "date"}))
    hasta = forms.DateField(label="Hasta", widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        datos = super().clean()
        if datos.get("desde") and datos.get("hasta") and datos["desde"] > datos["hasta"]:
            self.add_error("hasta", "La fecha final no puede ser anterior a la fecha inicial.")
        return datos
