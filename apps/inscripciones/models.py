"""Matrícula histórica; las transiciones requieren servicios autorizados."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import connection, models
from django.db.models import Q

from apps.academico.models import OfertaAcademica, TarifaAcademica


COLEGIO = "Colegio Santiago Apóstol"


def requiere_procedencia(oferta):
    """La excepción se identifica con códigos académicos, no con etiquetas UI."""
    return not (oferta.nivel.codigo == "preprimaria" and oferta.grado.codigo == "prekinder")


class InscripcionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Las fichas son de solo lectura. Los cambios requieren un flujo autorizado.")

    def delete(self):
        raise ValidationError("No se permite eliminar físicamente las inscripciones.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("Registra inscripciones mediante el servicio transaccional con pago completo.")


class Inscripcion(models.Model):
    class Estado(models.TextChoices):
        PREINSCRITO = "PREINSCRITO", "Preinscrito"
        INSCRITO = "INSCRITO", "Inscrito"
        ANULADO = "ANULADO", "Anulado"
        RETIRADO = "RETIRADO", "Retirado"

    class TipoIngreso(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de revisión"
        REINGRESO = "REINGRESO", "Reingreso desde el mismo colegio"
        NUEVO_ESTUDIOS = "NUEVO_ESTUDIOS", "Nuevo ingreso con estudios anteriores"
        PRIMER_INGRESO = "PRIMER_INGRESO", "Primer ingreso sin estudios anteriores"
        TRASLADO = "TRASLADO", "Traslado durante el ciclo"

    class TipoEstablecimiento(models.TextChoices):
        PUBLICO = "PUBLICO", "Público"
        PRIVADO = "PRIVADO", "Privado"

    estudiante = models.ForeignKey("estudiantes.Estudiante", on_delete=models.PROTECT, related_name="inscripciones")
    ciclo_escolar = models.ForeignKey("academico.CicloEscolar", on_delete=models.PROTECT, related_name="inscripciones")
    oferta = models.ForeignKey("academico.OfertaAcademica", on_delete=models.PROTECT, related_name="inscripciones")
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="preinscripciones_registradas")
    fecha_registro = models.DateTimeField(auto_now_add=True)
    fecha_formalizacion = models.DateTimeField(null=True, blank=True, editable=False)
    formalizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, editable=False, related_name="inscripciones_formalizadas")
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PREINSCRITO, editable=False)
    token_registro = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    estudia_en_colegio = models.BooleanField(default=False)
    tipo_ingreso = models.CharField(max_length=20, choices=TipoIngreso.choices, default=TipoIngreso.PENDIENTE)
    curso_grado_anterior = models.BooleanField("Cursó el grado anterior", null=True, blank=True)
    curso_preparatoria = models.BooleanField("Cursó Preparatoria", null=True, blank=True)
    dispone_codigo_personal = models.BooleanField("Dispone de código personal", null=True, blank=True)
    inicio_ciclo_en_origen = models.BooleanField("Inició este ciclo en el establecimiento de origen", default=False)
    fecha_traslado = models.DateField(null=True, blank=True)
    referencia_verificacion_traslado = models.CharField(max_length=255, blank=True)
    traslado_verificado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, editable=False, related_name="traslados_verificados")
    establecimiento_origen = models.CharField(max_length=255, blank=True)
    tipo_establecimiento = models.CharField(max_length=7, choices=TipoEstablecimiento.choices, blank=True)
    observaciones = models.TextField(blank=True, max_length=3000)
    tarifa = models.ForeignKey("academico.TarifaAcademica", on_delete=models.PROTECT, related_name="inscripciones")
    costo_inscripcion = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))], editable=False)
    costo_mensualidad = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))], editable=False)
    moneda = models.CharField(max_length=3, default="GTQ", editable=False)

    objects = InscripcionQuerySet.as_manager()

    class Meta:
        verbose_name = "inscripción"
        verbose_name_plural = "inscripciones"
        ordering = ("-fecha_registro", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("estudiante", "ciclo_escolar"), condition=~Q(estado="ANULADO"), name="inscripcion_estudiante_ciclo_vigente"),
            models.CheckConstraint(condition=Q(tipo_ingreso__in=("PENDIENTE", "REINGRESO", "NUEVO_ESTUDIOS", "PRIMER_INGRESO", "TRASLADO")), name="inscripcion_ingreso_valido"),
            models.CheckConstraint(condition=Q(estado__in=("PREINSCRITO", "INSCRITO", "ANULADO", "RETIRADO")), name="inscripcion_estado_valido"),
            models.CheckConstraint(condition=Q(costo_inscripcion__gte=0, costo_mensualidad__gte=0), name="inscripcion_costos_no_negativos"),
            models.CheckConstraint(condition=Q(moneda="GTQ"), name="inscripcion_moneda_gtq"),
            models.CheckConstraint(condition=Q(tipo_establecimiento__in=("", "PUBLICO", "PRIVADO")), name="inscripcion_tipo_origen_valido"),
            models.CheckConstraint(
                condition=Q(estado="PREINSCRITO", fecha_formalizacion__isnull=True, formalizado_por__isnull=True)
                | Q(estado__in=("INSCRITO", "RETIRADO"), fecha_formalizacion__isnull=False, formalizado_por__isnull=False)
                | (Q(estado="ANULADO") & (Q(fecha_formalizacion__isnull=True, formalizado_por__isnull=True) | Q(fecha_formalizacion__isnull=False, formalizado_por__isnull=False))),
                name="inscripcion_formalizacion_coherente",
            ),
        ]
        indexes = [models.Index(fields=("ciclo_escolar", "estado", "fecha_registro"), name="inscripcion_ciclo_estado_fecha")]

    def clean(self):
        super().clean()
        self.establecimiento_origen = " ".join(self.establecimiento_origen.split())
        if not self._state.adding:
            anterior = type(self).objects.filter(pk=self.pk).values().first()
            if anterior is None:
                raise ValidationError("La inscripción original no existe o su identificador fue modificado.")
            for field in self._meta.concrete_fields:
                if anterior[field.attname] != getattr(self, field.attname):
                    raise ValidationError("La inscripción registrada es de solo lectura; no se permiten cambios manuales.")
            return
        errores = {}
        integrada = getattr(self, "_alta_integrada", False) and connection.in_atomic_block
        historica = getattr(self, "_fixture_historica", False) and connection.vendor == "sqlite" and (
            str(connection.settings_dict["NAME"]) == ":memory:"
            or "mode=memory" in str(connection.settings_dict["NAME"])
        )
        if integrada:
            if self.estado != self.Estado.INSCRITO or self.fecha_formalizacion is None or self.formalizado_por_id is None:
                errores["estado"] = "La inscripción inicial requiere la recepción integrada completa."
        elif historica:
            if self.estado != self.Estado.PREINSCRITO or self.fecha_formalizacion is not None or self.formalizado_por_id is not None:
                errores["estado"] = "El registro histórico de prueba no debe formalizarse."
        else:
            errores["estado"] = "La inscripción nueva requiere el servicio de cobro integrado."
        if errores:
            raise ValidationError(errores)
        self._validar_datos_corregibles(validar_oferta=True)

    def _validar_datos_corregibles(self, *, validar_oferta=False):
        """Valida el candidato del servicio sin habilitar edición con save()."""
        self.establecimiento_origen = " ".join(self.establecimiento_origen.split())
        errores = {}
        oferta = OfertaAcademica.objects.select_related("nivel", "grado", "ciclo_escolar").filter(pk=self.oferta_id).first()
        if oferta:
            if self.ciclo_escolar_id != oferta.ciclo_escolar_id:
                errores["oferta"] = "La oferta no pertenece al ciclo escolar seleccionado."
            if validar_oferta and not OfertaAcademica.objects.disponibles().filter(pk=oferta.pk).exists():
                errores["oferta"] = "La oferta académica ya no está disponible."
            if self.estudia_en_colegio and self.tipo_ingreso != self.TipoIngreso.TRASLADO:
                self.establecimiento_origen = COLEGIO
                self.tipo_establecimiento = self.TipoEstablecimiento.PRIVADO
            elif self.tipo_ingreso != self.TipoIngreso.PRIMER_INGRESO and requiere_procedencia(oferta):
                if not self.establecimiento_origen:
                    errores["establecimiento_origen"] = "Indica el establecimiento de origen."
                if not self.tipo_establecimiento:
                    errores["tipo_establecimiento"] = "Selecciona Público o Privado."
            elif bool(self.establecimiento_origen) != bool(self.tipo_establecimiento):
                errores["establecimiento_origen"] = "Completa el establecimiento y su tipo, o deja ambos vacíos para Prekinder."
        from .ingreso import validar_procedencia
        try:
            validar_procedencia(self)
        except ValidationError as error:
            errores.update(error.message_dict)
        tarifa = TarifaAcademica.objects.filter(pk=self.tarifa_id).first() if validar_oferta else None
        if tarifa:
            if tarifa.oferta_id != self.oferta_id or not tarifa.activo:
                errores["tarifa"] = "La oferta debe tener una tarifa vigente."
            if (self.costo_inscripcion, self.costo_mensualidad, self.moneda) != (tarifa.inscripcion, tarifa.mensualidad, tarifa.moneda):
                errores["tarifa"] = "Los importes informativos deben proceder de la tarifa vigente."
        if self.estudiante_id and not self.estudiante.encargados.filter(principal=True).exists():
            errores["estudiante"] = "El expediente debe tener un encargado principal."
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("No se permite eliminar físicamente las inscripciones.")

    def _revertir_formalizacion_por_anulacion(self, *, reversion, autoridad):
        """Excepción privada: el último cobro revertido anula la vigencia de la matrícula.

        La evidencia previa ya pertenece a la reversión de la misma transacción;
        nunca admite campos arbitrarios ni modifica el registro original.
        """
        from django.contrib.auth import get_user_model
        from django.db import connection
        from apps.pagos.anulacion_models import ReversionPago
        from apps.pagos.anulacion_policy import puede_autorizar_anulacion
        from apps.pagos.models import PagoInscripcion, PagoMensualidad

        if not connection.in_atomic_block or not self.pk:
            raise ValidationError("La reversión de formalización requiere una transacción autorizada.")
        evidencia = ReversionPago.objects.select_related("solicitud").filter(pk=getattr(reversion, "pk", None), inscripcion_id=self.pk).first()
        autoridad_actual = get_user_model().objects.filter(pk=getattr(autoridad, "pk", None)).first()
        actual = type(self).objects.select_for_update().filter(pk=self.pk).first()
        if (
            evidencia is None or not evidencia.pago_inscripcion_id
            or autoridad_actual is None or not puede_autorizar_anulacion(autoridad_actual)
            or evidencia.autorizado_por_id != autoridad_actual.pk
            or evidencia.solicitud.resuelto_por_id != autoridad_actual.pk
            or evidencia.solicitud.estado != evidencia.solicitud.Estado.APROBADA
            or evidencia.ejecutado_por_id != evidencia.solicitud.solicitante_id
            or evidencia.estado_inscripcion_anterior != self.Estado.INSCRITO
            or evidencia.estado_inscripcion_posterior != self.Estado.ANULADO
            or actual is None or actual.estado != self.Estado.INSCRITO
            or evidencia.fecha_formalizacion_anterior != actual.fecha_formalizacion
            or evidencia.formalizado_por_anterior_id != actual.formalizado_por_id
            or evidencia.total_pagado_posterior != 0
        ):
            raise ValidationError("La evidencia no autoriza revertir esta formalización.")
        if PagoInscripcion.objects.filter(inscripcion=self, estado="CONFIRMADO", reversion__isnull=True).exists():
            raise ValidationError("La inscripción conserva otros pagos de inscripción válidos.")
        if PagoMensualidad.objects.filter(inscripcion=self, estado="CONFIRMADO", reversion__isnull=True).exists():
            raise ValidationError("La inscripción conserva pagos de mensualidades válidos.")
        modificadas = models.QuerySet(model=type(self)).filter(
            pk=self.pk, estado=self.Estado.INSCRITO,
            fecha_formalizacion=actual.fecha_formalizacion, formalizado_por_id=actual.formalizado_por_id,
        ).update(estado=self.Estado.ANULADO)
        if modificadas != 1:
            raise ValidationError("La formalización cambió durante la anulación.")
        self.estado = self.Estado.ANULADO

    def __str__(self):
        return f"{self.estudiante.codigo_expediente} · {self.ciclo_escolar} · {self.get_estado_display()}"


from .traslado_models import VerificacionTraslado
from .retiro_models import RetiroInscripcion
from .convenios_models import ConvenioEscolar
