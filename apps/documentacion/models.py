"""Requisitos versionados, listas congeladas y estados con auditoría completa."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class RegistroDocumentalQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Utiliza los servicios autorizados de documentación.")

    def delete(self):
        raise ValidationError("La información documental histórica no puede eliminarse.")

    def bulk_create(self, *args, **kwargs):
        raise ValidationError("La documentación se registra mediante su servicio transaccional.")


class RegistroDocumental(models.Model):
    objects = RegistroDocumentalQuerySet.as_manager()

    class Meta:
        abstract = True
        default_permissions = ()

    def proteger_registro(self):
        if not self._state.adding:
            anterior = type(self).objects.filter(pk=self.pk).values().first()
            if anterior is None or any(anterior[campo.attname] != getattr(self, campo.attname) for campo in self._meta.concrete_fields):
                raise ValidationError("El registro histórico solo puede modificarse mediante el servicio auditado.")
        elif self.pk is not None:
            raise ValidationError("El identificador se genera en el servidor.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La información documental histórica no puede eliminarse.")


class TipoDocumento(RegistroDocumental):
    class Ambito(models.TextChoices):
        ACADEMICO = "ACADEMICO", "Académico"
        ADMINISTRATIVO = "ADMINISTRATIVO", "Administrativo"

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    codigo = models.SlugField(max_length=60, unique=True)
    nombre = models.CharField(max_length=180)
    descripcion = models.TextField(max_length=2000, blank=True)
    activo = models.BooleanField(default=True)
    orden = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    ambito = models.CharField(max_length=14, choices=Ambito.choices)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tipos_documento_creados")
    fecha_creacion = models.DateTimeField(default=timezone.now, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    version = models.PositiveIntegerField(default=1, editable=False)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="tipos_documento_actualizados")
    fecha_actualizacion = models.DateTimeField(null=True, blank=True, editable=False)
    historial_cambios = models.JSONField(default=list, blank=True, editable=False)

    class Meta(RegistroDocumental.Meta):
        abstract = False
        verbose_name = "tipo de documento"
        verbose_name_plural = "tipos de documento"
        ordering = ("orden", "nombre", "pk")
        constraints = [
            models.CheckConstraint(condition=Q(orden__gte=1, version__gte=1), name="doc_tipo_orden_version_validos"),
            models.CheckConstraint(condition=Q(ambito__in=("ACADEMICO", "ADMINISTRATIVO")), name="doc_tipo_ambito_valido"),
            models.CheckConstraint(condition=Q(actualizado_por__isnull=True, fecha_actualizacion__isnull=True) | Q(actualizado_por__isnull=False, fecha_actualizacion__isnull=False), name="doc_tipo_actualizacion_coherente"),
        ]

    def clean(self):
        super().clean()
        self.proteger_registro()
        self.codigo = (self.codigo or "").strip().lower()
        self.nombre = " ".join((self.nombre or "").split())
        self.descripcion = (self.descripcion or "").strip()
        if not self.nombre:
            raise ValidationError({"nombre": "Indica el nombre del documento."})
        if self._state.adding and (self.version != 1 or self.actualizado_por_id or self.fecha_actualizacion or self.historial_cambios):
            raise ValidationError("El tipo nuevo comienza en su primera versión, sin modificaciones previas.")

    def __str__(self):
        return self.nombre


class RequisitoDocumental(RegistroDocumental):
    class Condicion(models.TextChoices):
        NUEVO = "NUEVO", "Estudiante nuevo"
        CONTINUA = "CONTINUA", "Continuidad"
        TODOS = "TODOS", "Todos"

    class Criterio(models.TextChoices):
        LEGADO = "LEGADO", "Regla histórica"
        SIEMPRE = "SIEMPRE", "Exigido según nivel y grado"
        GRADO_ANTERIOR = "GRADO_ANTERIOR", "Si cursó el grado anterior"
        CODIGO_DISPONIBLE = "CODIGO_DISPONIBLE", "Si dispone de código personal"
        CODIGO_PREPARATORIA = "CODIGO_PREPARATORIA", "Si cursó Preparatoria y dispone de código"

    criterio = models.CharField(max_length=24, choices=Criterio.choices, default=Criterio.LEGADO)

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    clave = models.UUIDField(default=uuid.uuid4, editable=False)
    version = models.PositiveIntegerField(default=1, editable=False)
    anterior = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="siguiente")
    tipo_documento = models.ForeignKey(TipoDocumento, on_delete=models.PROTECT, related_name="requisitos")
    ciclo_escolar = models.ForeignKey("academico.CicloEscolar", on_delete=models.PROTECT, related_name="requisitos_documentales")
    nivel = models.ForeignKey("academico.NivelEducativo", on_delete=models.PROTECT, null=True, blank=True, related_name="requisitos_documentales")
    carrera = models.ForeignKey("academico.Carrera", on_delete=models.PROTECT, null=True, blank=True, related_name="requisitos_documentales")
    grado = models.ForeignKey("academico.Grado", on_delete=models.PROTECT, null=True, blank=True, related_name="requisitos_documentales")
    condicion = models.CharField(max_length=8, choices=Condicion.choices, default=Condicion.TODOS)
    obligatorio = models.BooleanField(default=False)
    vigente = models.BooleanField(default=True)
    configuracion = models.JSONField(default=dict, blank=True, editable=False)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requisitos_documentales_creados")
    fecha_creacion = models.DateTimeField(default=timezone.now, editable=False)
    token_operacion = models.UUIDField(unique=True, editable=False)
    motivo = models.TextField(max_length=2000, blank=True)
    fecha_sustitucion = models.DateTimeField(null=True, blank=True, editable=False)
    sustituido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="requisitos_documentales_sustituidos")

    class Meta(RegistroDocumental.Meta):
        abstract = False
        verbose_name = "requisito documental"
        verbose_name_plural = "requisitos documentales"
        ordering = ("tipo_documento__orden", "tipo_documento__nombre", "-version")
        constraints = [
            models.UniqueConstraint(fields=("clave", "version"), name="doc_requisito_version_unica"),
            models.UniqueConstraint(fields=("clave",), condition=Q(vigente=True), name="doc_requisito_vigente_unico"),
            models.CheckConstraint(condition=Q(version__gte=1), name="doc_requisito_version_positiva"),
            models.CheckConstraint(condition=Q(condicion__in=("NUEVO", "CONTINUA", "TODOS")), name="doc_requisito_condicion_valida"),
            models.CheckConstraint(condition=(Q(carrera__isnull=True) & Q(grado__isnull=True)) | Q(nivel__isnull=False), name="doc_requisito_nivel_necesario"),
            models.CheckConstraint(condition=Q(fecha_sustitucion__isnull=True, sustituido_por__isnull=True) | Q(fecha_sustitucion__isnull=False, sustituido_por__isnull=False, vigente=False), name="doc_requisito_retiro_coherente"),
            models.CheckConstraint(condition=Q(anterior__isnull=True, version=1) | (Q(anterior__isnull=False, version__gt=1) & ~Q(motivo="")), name="doc_requisito_version_motivo"),
        ]

    def clean(self):
        super().clean()
        self.proteger_registro()
        self.motivo = (self.motivo or "").strip()
        if self.carrera_id and (not self.nivel_id or self.carrera.nivel_id != self.nivel_id):
            raise ValidationError({"carrera": "La carrera debe pertenecer al nivel seleccionado."})
        if self.grado_id and (not self.nivel_id or self.grado.nivel_id != self.nivel_id):
            raise ValidationError({"grado": "El grado debe pertenecer al nivel seleccionado."})
        if self.carrera_id and self.grado_id and not self.carrera.ordinal_inicial <= self.grado.ordinal <= self.carrera.ordinal_final:
            raise ValidationError({"grado": "El grado está fuera de la duración de la carrera."})
        if self.anterior_id and (
            self.anterior.clave != self.clave or self.anterior.version + 1 != self.version
            or self.anterior.tipo_documento_id != self.tipo_documento_id
        ):
            raise ValidationError("La nueva versión debe conservar la identidad y el tipo del requisito anterior.")
        if self._state.adding and (self.fecha_sustitucion or self.sustituido_por_id):
            raise ValidationError("La nueva versión todavía no tiene una sustitución posterior.")

    def __str__(self):
        return f"{self.tipo_documento} · {self.ciclo_escolar} · v{self.version}"


class ListaDocumental(RegistroDocumental):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    inscripcion = models.ForeignKey("inscripciones.Inscripcion", on_delete=models.PROTECT, related_name="lista_documental")
    version = models.PositiveIntegerField(default=1, editable=False)
    vigente = models.BooleanField(default=True, editable=False)
    anterior = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="siguiente")
    motivo = models.TextField(max_length=2000, blank=True)
    finalidad = models.CharField(max_length=10, choices=(("ENTREGA", "Entrega física"), ("ARCHIVO", "Verificación en archivo")), default="ENTREGA")
    huella_revision = models.CharField(max_length=64, blank=True, editable=False)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="listas_documentales_creadas")
    fecha_creacion = models.DateTimeField(default=timezone.now, editable=False)
    snapshot = models.JSONField(editable=False)
    configurada = models.BooleanField(default=False, editable=False)
    snapshot_configuracion = models.JSONField(default=dict, blank=True, editable=False)
    preparada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="listas_documentales_preparadas")
    fecha_configuracion = models.DateTimeField(null=True, blank=True, editable=False)
    token_preparacion = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta(RegistroDocumental.Meta):
        abstract = False
        verbose_name = "lista documental de inscripción"
        verbose_name_plural = "listas documentales de inscripciones"
        ordering = ("-fecha_creacion", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("inscripcion",), condition=Q(vigente=True), name="doc_lista_vigente_unica"),
            models.UniqueConstraint(fields=("inscripcion", "version"), name="doc_lista_revision_unica"),
            models.CheckConstraint(condition=Q(anterior__isnull=True, version=1) | (Q(anterior__isnull=False, version__gt=1) & ~Q(motivo="")), name="doc_lista_revision_motivo"),
            models.CheckConstraint(condition=Q(finalidad__in=("ENTREGA", "ARCHIVO")), name="doc_lista_finalidad_valida"),
            models.CheckConstraint(condition=Q(configurada=False, preparada_por__isnull=True, fecha_configuracion__isnull=True) | Q(configurada=True, preparada_por__isnull=False, fecha_configuracion__isnull=False), name="doc_lista_configuracion_coherente"),
        ]

    def clean(self):
        super().clean()
        self.proteger_registro()
        if not isinstance(self.snapshot, dict) or not self.snapshot:
            raise ValidationError("La lista debe conservar su contexto original de inscripción.")
        if self.configurada and not self.snapshot_configuracion:
            raise ValidationError("La lista preparada debe conservar la configuración aplicada.")

    def __str__(self):
        return f"Documentación {self.identificador}"


class DocumentoInscripcion(RegistroDocumental):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        RECIBIDO = "RECIBIDO", "Recibido"
        VERIFICADO = "VERIFICADO", "Verificado en archivo"
        EN_PODER_COLEGIO = "EN_PODER_COLEGIO", "En poder del colegio"
        NO_LOCALIZADO = "NO_LOCALIZADO", "No localizado"
        OBSERVADO = "OBSERVADO", "Observado"
        NO_APLICA = "NO_APLICA", "No aplica"

    class Aplicabilidad(models.TextChoices):
        EXIGIDO = "EXIGIDO", "Exigido según regla"
        CONDICIONAL = "CONDICIONAL", "Condicional: corresponde"
        NO_APLICA = "NO_APLICA", "No aplica según antecedentes"
        POR_DEFINIR = "POR_DEFINIR", "Pendiente de definir requisito"

    aplicabilidad = models.CharField(max_length=12, choices=Aplicabilidad.choices, default=Aplicabilidad.EXIGIDO)
    motivo_aplicabilidad = models.CharField(max_length=255, blank=True)
    evidencia_anterior = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="continuidades")

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    lista = models.ForeignKey(ListaDocumental, on_delete=models.PROTECT, related_name="documentos")
    requisito = models.ForeignKey(RequisitoDocumental, on_delete=models.PROTECT, related_name="documentos_inscripcion")
    tipo_documento = models.ForeignKey(TipoDocumento, on_delete=models.PROTECT, related_name="documentos_inscripcion")
    nombre_snapshot = models.CharField(max_length=180, editable=False)
    descripcion_snapshot = models.TextField(max_length=2000, blank=True, editable=False)
    ambito_snapshot = models.CharField(max_length=14, choices=TipoDocumento.Ambito.choices, editable=False)
    obligatorio = models.BooleanField(editable=False)
    orden_snapshot = models.PositiveIntegerField(editable=False)
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.PENDIENTE, editable=False)
    fecha_recepcion = models.DateTimeField(null=True, blank=True, editable=False)
    verificado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="documentos_fisicos_recibidos")
    observaciones = models.TextField(max_length=2000, blank=True)
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta(RegistroDocumental.Meta):
        abstract = False
        verbose_name = "documento de inscripción"
        verbose_name_plural = "documentos de inscripción"
        ordering = ("orden_snapshot", "nombre_snapshot", "pk")
        constraints = [
            models.UniqueConstraint(fields=("lista", "tipo_documento"), name="doc_lista_tipo_sin_duplicar"),
            models.CheckConstraint(condition=Q(aplicabilidad__in=("EXIGIDO", "CONDICIONAL", "NO_APLICA", "POR_DEFINIR")), name="doc_item_aplicabilidad_valida"),
            models.CheckConstraint(condition=Q(version__gte=1, orden_snapshot__gte=1), name="doc_item_version_orden_validos"),
            models.CheckConstraint(condition=Q(estado__in=("PENDIENTE", "RECIBIDO", "OBSERVADO", "NO_APLICA", "VERIFICADO", "NO_LOCALIZADO", "EN_PODER_COLEGIO")), name="doc_item_estado_valido"),
            models.CheckConstraint(
                condition=Q(estado__in=("RECIBIDO", "VERIFICADO", "EN_PODER_COLEGIO"), fecha_recepcion__isnull=False, verificado_por__isnull=False)
                | Q(estado="PENDIENTE", fecha_recepcion__isnull=True, verificado_por__isnull=True)
                | Q(estado__in=("OBSERVADO", "NO_APLICA", "NO_LOCALIZADO"), fecha_recepcion__isnull=True, verificado_por__isnull=False),
                name="doc_item_recepcion_coherente",
            ),
            models.CheckConstraint(condition=~Q(estado="OBSERVADO") | ~Q(observaciones=""), name="doc_item_observacion_requerida"),
        ]

    def clean(self):
        super().clean()
        self.proteger_registro()
        if self.requisito_id and self.tipo_documento_id != self.requisito.tipo_documento_id:
            raise ValidationError("El documento debe conservar el tipo de su requisito histórico.")
        if self._state.adding and (self.estado != self.Estado.PENDIENTE or self.fecha_recepcion or self.verificado_por_id or self.observaciones or self.version != 1):
            raise ValidationError("Un documento nuevo comienza pendiente, sin recepción ni cambios previos.")

    def __str__(self):
        return self.nombre_snapshot


class HistorialDocumento(RegistroDocumental):
    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    documento = models.ForeignKey(DocumentoInscripcion, on_delete=models.PROTECT, related_name="historial")
    version = models.PositiveIntegerField(editable=False)
    estado_anterior = models.CharField(max_length=16, choices=DocumentoInscripcion.Estado.choices)
    estado_posterior = models.CharField(max_length=16, choices=DocumentoInscripcion.Estado.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cambios_documentales_registrados")
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    motivo = models.TextField(max_length=2000, blank=True)
    observaciones = models.TextField(max_length=2000, blank=True)
    observaciones_anteriores = models.TextField(max_length=2000, blank=True)
    fecha_recepcion_anterior = models.DateTimeField(null=True, blank=True, editable=False)
    fecha_recepcion_posterior = models.DateTimeField(null=True, blank=True, editable=False)
    verificado_por_anterior = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="recepciones_documentales_anteriores")
    verificado_por_posterior = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="recepciones_documentales_posteriores")
    token_operacion = models.UUIDField(unique=True, editable=False)

    class Meta(RegistroDocumental.Meta):
        abstract = False
        verbose_name = "historial documental"
        verbose_name_plural = "historial documental"
        ordering = ("-fecha", "-pk")
        constraints = [
            models.UniqueConstraint(fields=("documento", "version"), name="doc_historial_version_unica"),
            models.CheckConstraint(condition=Q(version__gte=2), name="doc_historial_version_valida"),
            models.CheckConstraint(condition=Q(estado_anterior__in=("PENDIENTE", "RECIBIDO", "OBSERVADO", "NO_APLICA", "VERIFICADO", "NO_LOCALIZADO", "EN_PODER_COLEGIO"), estado_posterior__in=("PENDIENTE", "RECIBIDO", "OBSERVADO", "NO_APLICA", "VERIFICADO", "NO_LOCALIZADO", "EN_PODER_COLEGIO")), name="doc_historial_estados_validos"),
        ]

    def clean(self):
        super().clean()
        self.proteger_registro()

    def __str__(self):
        return f"Cambio documental {self.identificador}"
