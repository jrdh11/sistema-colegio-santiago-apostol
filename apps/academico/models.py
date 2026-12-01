"""Catálogos académicos y tarifas históricas; no representan alumnos ni cobros."""

from decimal import Decimal
import uuid
from django.conf import settings

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from datetime import time


class ModeloValidado(models.Model):
    """Los escritores ordinarios validan antes de guardar; no usar bulk/update."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def proteger_campos(self, campos, relacion=None):
        if not self.pk:
            return
        anterior = type(self).objects.filter(pk=self.pk).values(*campos).first()
        if anterior is None or (relacion and not getattr(self, relacion).exists()):
            return
        errores = {
            campo.removesuffix("_id"): "Este dato tiene referencias históricas y no puede modificarse."
            for campo in campos if anterior[campo] != getattr(self, campo)
        }
        if errores:
            raise ValidationError(errores)


class CicloEscolar(ModeloValidado):
    anio = models.PositiveSmallIntegerField(
        "año", unique=True, validators=[MinValueValidator(1000), MaxValueValidator(9999)],
    )
    activo = models.BooleanField(default=True)
    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_fin = models.DateField(null=True, blank=True)
    fecha_limite_ordinaria = models.DateField("Fecha límite de inscripción ordinaria", null=True, blank=True)
    referencia_calendario = models.CharField("Referencia del calendario verificado", max_length=255, blank=True)
    calendario_validado = models.BooleanField("Calendario validado institucionalmente", default=False)
    fecha_limite_traslado = models.DateField("Fecha límite de traslados según calendario aplicable", null=True, blank=True)
    mes_inicio_mensualidades = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    mes_fin_mensualidades = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(12)],
    )

    class Meta:
        verbose_name = "ciclo escolar"
        verbose_name_plural = "ciclos escolares"
        ordering = ["-anio"]
        constraints = [
            models.CheckConstraint(condition=Q(anio__gte=1000, anio__lte=9999), name="acad_ciclo_anio_valido"),
            models.CheckConstraint(
                condition=Q(fecha_inicio__isnull=True) | Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=F("fecha_inicio")),
                name="acad_ciclo_fechas_validas",
            ),
            models.CheckConstraint(
                condition=Q(mes_inicio_mensualidades__gte=1, mes_fin_mensualidades__lte=12)
                & Q(mes_fin_mensualidades__gte=F("mes_inicio_mensualidades")),
                name="acad_ciclo_meses_validos",
            ),
        ]

    def clean(self):
        super().clean()
        if self.calendario_validado and not self.referencia_calendario.strip():
            raise ValidationError({"referencia_calendario": "Indica la referencia oficial verificada por Dirección."})
        for nombre in ("fecha_limite_ordinaria", "fecha_limite_traslado"):
            fecha = getattr(self, nombre)
            if fecha and fecha.year != self.anio:
                raise ValidationError({nombre: "La fecha debe pertenecer al ciclo escolar."})
        self.proteger_campos(
            ("anio", "mes_inicio_mensualidades", "mes_fin_mensualidades"), "ofertas",
        )

    @property
    def meses_mensualidad(self):
        return tuple(range(self.mes_inicio_mensualidades, self.mes_fin_mensualidades + 1))

    def __str__(self):
        return str(self.anio)


class CatalogoBase(ModeloValidado):
    codigo = models.SlugField("código", max_length=60, unique=True)
    nombre = models.CharField(max_length=255, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.nombre


class Jornada(CatalogoBase):
    class Meta:
        verbose_name = "jornada"
        verbose_name_plural = "jornadas"
        ordering = ["nombre"]

    def clean(self):
        super().clean()
        self.proteger_campos(("codigo",), "ofertas")


class NivelEducativo(CatalogoBase):
    orden = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    requiere_carrera = models.BooleanField(default=False)
    jornadas_permitidas = models.ManyToManyField(Jornada, related_name="niveles")

    class Meta:
        verbose_name = "nivel educativo"
        verbose_name_plural = "niveles educativos"
        ordering = ["orden", "nombre"]
        constraints = [models.CheckConstraint(condition=Q(orden__gte=1), name="acad_nivel_orden_positivo")]

    def clean(self):
        super().clean()
        self.proteger_campos(("codigo", "requiere_carrera"), "ofertas")
        if self.pk and not self.requiere_carrera and self.carreras.exists():
            raise ValidationError({"requiere_carrera": "El nivel ya tiene carreras registradas."})


HORARIOS_INICIALES_2027 = {
    "preprimaria": (time(7, 50), time(12, 0)),
    "primaria": (time(7, 20), time(12, 10)),
    "basico": (time(7, 20), time(12, 20)),
    "diversificado": (time(13, 20), time(18, 0)),
}


class HorarioAcademico(models.Model):
    ciclo = models.ForeignKey(CicloEscolar, on_delete=models.PROTECT, related_name="horarios")
    nivel = models.ForeignKey(NivelEducativo, on_delete=models.PROTECT, related_name="horarios")
    entrada = models.TimeField()
    salida = models.TimeField()
    version = models.PositiveIntegerField(default=1)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("ciclo", "nivel"), name="acad_horario_ciclo_nivel_unico"),
            models.CheckConstraint(condition=Q(salida__gt=F("entrada")), name="acad_horario_orden_valido"),
        ]

    def clean(self):
        if self.entrada and self.salida and self.salida <= self.entrada:
            raise ValidationError({"salida": "La hora de salida debe ser posterior a la entrada."})


class CambioHorarioAcademico(models.Model):
    horario = models.ForeignKey(HorarioAcademico, on_delete=models.PROTECT, related_name="cambios")
    anterior_entrada = models.TimeField()
    anterior_salida = models.TimeField()
    nueva_entrada = models.TimeField()
    nueva_salida = models.TimeField()
    motivo = models.CharField(max_length=500)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado_en = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("El historial de horarios es inmutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("El historial de horarios no se elimina.")


class Carrera(CatalogoBase):
    nivel = models.ForeignKey(NivelEducativo, on_delete=models.PROTECT, related_name="carreras")
    duracion_anios = models.PositiveSmallIntegerField("duración en años", validators=[MinValueValidator(1)])
    ordinal_inicial = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = "carrera"
        verbose_name_plural = "carreras"
        ordering = ["nivel__orden", "nombre"]
        constraints = [
            models.CheckConstraint(condition=Q(duracion_anios__gte=1), name="acad_carrera_duracion_positiva"),
            models.CheckConstraint(condition=Q(ordinal_inicial__gte=1), name="acad_carrera_inicio_positivo"),
        ]

    @property
    def ordinal_final(self):
        return self.ordinal_inicial + self.duracion_anios - 1

    def clean(self):
        super().clean()
        nivel = NivelEducativo.objects.filter(pk=self.nivel_id).first()
        if nivel and not nivel.requiere_carrera:
            raise ValidationError({"nivel": "Este nivel no admite carreras."})
        self.proteger_campos(("codigo", "nivel_id", "duracion_anios", "ordinal_inicial"), "ofertas")


class Grado(ModeloValidado):
    codigo = models.SlugField("código", max_length=40)
    nombre = models.CharField(max_length=64)
    ordinal = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    nivel = models.ForeignKey(NivelEducativo, on_delete=models.PROTECT, related_name="grados")
    orden = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "grado"
        verbose_name_plural = "grados"
        ordering = ["nivel__orden", "orden", "nombre"]
        constraints = [
            models.UniqueConstraint(fields=["nivel", "codigo"], name="acad_grado_codigo_unico"),
            models.UniqueConstraint(fields=["nivel", "ordinal"], name="acad_grado_ordinal_unico"),
            models.UniqueConstraint(fields=["nivel", "nombre"], name="acad_grado_nombre_unico"),
            models.CheckConstraint(condition=Q(ordinal__gte=1), name="acad_grado_ordinal_positivo"),
            models.CheckConstraint(condition=Q(orden__gte=1), name="acad_grado_orden_positivo"),
        ]

    def clean(self):
        super().clean()
        self.proteger_campos(("codigo", "ordinal", "nivel_id"), "ofertas")

    def __str__(self):
        return f"{self.nivel}: {self.nombre}"


class OfertaAcademicaQuerySet(models.QuerySet):
    def disponibles(self):
        """Selección futura: una baja en cualquier catálogo retira la oferta."""
        return self.filter(
            disponible=True, ciclo_escolar__activo=True, jornada__activo=True,
            nivel__activo=True, grado__activo=True,
        ).filter(Q(carrera__isnull=True) | Q(carrera__activo=True)).select_related(
            "ciclo_escolar", "jornada", "nivel", "carrera", "grado",
        )


class OfertaAcademica(ModeloValidado):
    ciclo_escolar = models.ForeignKey(CicloEscolar, on_delete=models.PROTECT, related_name="ofertas")
    jornada = models.ForeignKey(Jornada, on_delete=models.PROTECT, related_name="ofertas")
    nivel = models.ForeignKey(NivelEducativo, on_delete=models.PROTECT, related_name="ofertas")
    carrera = models.ForeignKey(Carrera, on_delete=models.PROTECT, related_name="ofertas", null=True, blank=True)
    grado = models.ForeignKey(Grado, on_delete=models.PROTECT, related_name="ofertas")
    disponible = models.BooleanField(default=True)

    objects = OfertaAcademicaQuerySet.as_manager()

    class Meta:
        verbose_name = "oferta académica"
        verbose_name_plural = "ofertas académicas"
        ordering = ["-ciclo_escolar__anio", "jornada__nombre", "nivel__orden", "carrera__nombre", "grado__orden"]
        constraints = [
            # SQLite permite repetir NULL en UNIQUE; ambos casos tienen su índice.
            models.UniqueConstraint(
                fields=["ciclo_escolar", "jornada", "nivel", "grado"],
                condition=Q(carrera__isnull=True), name="acad_oferta_sin_carrera_unica",
            ),
            models.UniqueConstraint(
                fields=["ciclo_escolar", "jornada", "carrera", "grado"],
                condition=Q(carrera__isnull=False), name="acad_oferta_con_carrera_unica",
            ),
        ]

    def clean(self):
        super().clean()
        errores = {}
        nivel = NivelEducativo.objects.filter(pk=self.nivel_id).first()
        grado = Grado.objects.filter(pk=self.grado_id).first()
        carrera = Carrera.objects.filter(pk=self.carrera_id).first() if self.carrera_id else None
        if grado and grado.nivel_id != self.nivel_id:
            errores["grado"] = "El grado no pertenece al nivel de la oferta."
        if nivel:
            if nivel.requiere_carrera and not self.carrera_id:
                errores["carrera"] = "Este nivel requiere una carrera."
            elif not nivel.requiere_carrera and self.carrera_id:
                errores["carrera"] = "Este nivel no admite carreras."
            if self.jornada_id and not nivel.jornadas_permitidas.filter(pk=self.jornada_id).exists():
                errores["jornada"] = "La jornada no está permitida para este nivel."
        if carrera:
            if carrera.nivel_id != self.nivel_id:
                errores["carrera"] = "La carrera no pertenece al nivel de la oferta."
            if grado and not carrera.ordinal_inicial <= grado.ordinal <= carrera.ordinal_final:
                errores["grado"] = "El grado está fuera de la duración de la carrera."
        if errores:
            raise ValidationError(errores)
        self.proteger_campos(
            ("ciclo_escolar_id", "jornada_id", "nivel_id", "carrera_id", "grado_id"), "tarifas",
        )

    @property
    def tarifa_vigente(self):
        return self.tarifas.filter(activo=True).first()

    def __str__(self):
        programa = self.carrera.nombre if self.carrera_id else self.nivel.nombre
        return f"{self.ciclo_escolar} · {self.jornada} · {programa} · {self.grado.nombre}"


class TarifaAcademica(ModeloValidado):
    oferta = models.ForeignKey(OfertaAcademica, on_delete=models.PROTECT, related_name="tarifas")
    revision = models.PositiveSmallIntegerField("revisión", default=1, validators=[MinValueValidator(1)])
    inscripcion = models.DecimalField("inscripción", max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    mensualidad = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    moneda = models.CharField(max_length=3, default="GTQ", choices=[("GTQ", "Quetzales (GTQ)")])
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "tarifa académica"
        verbose_name_plural = "tarifas académicas"
        ordering = ["oferta", "-revision"]
        constraints = [
            models.UniqueConstraint(fields=["oferta", "revision"], name="acad_tarifa_revision_unica"),
            models.UniqueConstraint(fields=["oferta"], condition=Q(activo=True), name="acad_tarifa_activa_unica"),
            models.CheckConstraint(condition=Q(revision__gte=1), name="acad_tarifa_revision_positiva"),
            models.CheckConstraint(condition=Q(inscripcion__gte=0), name="acad_tarifa_inscripcion_valida"),
            models.CheckConstraint(condition=Q(mensualidad__gte=0), name="acad_tarifa_mensualidad_valida"),
            models.CheckConstraint(condition=Q(moneda="GTQ"), name="acad_tarifa_moneda_gtq"),
        ]

    def clean(self):
        super().clean()
        self.proteger_campos(("oferta_id", "revision", "inscripcion", "mensualidad", "moneda"))

    def valores_para_obligacion(self):
        """Valores que un futuro pago deberá copiar, además de referenciar la tarifa."""
        return {
            "tarifa_id": self.pk, "revision": self.revision,
            "inscripcion": self.inscripcion, "mensualidad": self.mensualidad,
            "moneda": self.moneda, "meses": self.oferta.ciclo_escolar.meses_mensualidad,
        }

    def __str__(self):
        return f"{self.oferta} · revisión {self.revision}"


class HistorialTarifaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError('El historial tarifario es inmutable.')
    def delete(self):
        raise ValidationError('No se elimina el historial tarifario.')
    def bulk_create(self, *args, **kwargs):
        raise ValidationError('Utiliza la actualización tarifaria autorizada.')


class ActualizacionTarifaria(models.Model):
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(auto_now_add=True)
    motivo = models.TextField(max_length=2000)
    detalle = models.JSONField(default=list, blank=True)
    objects = HistorialTarifaQuerySet.as_manager()

    class Meta:
        default_permissions = ()

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('El historial tarifario es inmutable.')
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('No se elimina el historial tarifario.')
