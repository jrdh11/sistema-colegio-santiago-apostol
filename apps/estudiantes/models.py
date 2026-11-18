"""Identidad permanente y contactos; las inscripciones pertenecen a otro dominio."""

from datetime import date
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .fotografias import preparar_fotografia, validar_fotografia
from .storage import FotografiasPrivadasStorage, ruta_fotografia

telefono_guatemala = RegexValidator(r"^[0-9]{8}$", "Introduce un teléfono de Guatemala de ocho dígitos.")
cui_guatemala = RegexValidator(r"^[0-9]{13}$", "Introduce un CUI de trece dígitos.")


def normalizar_nombre(valor):
    return " ".join((valor or "").split())


def calcular_edad(fecha_nacimiento, fecha_referencia=None):
    referencia = fecha_referencia or timezone.localdate()
    return referencia.year - fecha_nacimiento.year - (
        (referencia.month, referencia.day) < (fecha_nacimiento.month, fecha_nacimiento.day)
    )


class ExpedienteValidado(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Los expedientes y contactos no se eliminan mediante operaciones ordinarias.")

    def proteger_datos(self, campos, utilizado=True):
        if not self.pk or not utilizado:
            return
        anterior = type(self).objects.filter(pk=self.pk).values(*campos).first()
        if anterior and any(anterior[campo] != getattr(self, campo) for campo in campos):
            raise ValidationError("El expediente registrado es de solo lectura. Las correcciones requieren un flujo autorizado.")


class Estudiante(ExpedienteValidado):
    class Sexo(models.TextChoices):
        HOMBRE = "HOMBRE", "Hombre"
        MUJER = "MUJER", "Mujer"

    numero_expediente = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nombres = models.CharField(max_length=120)
    apellidos = models.CharField(max_length=120)
    primer_apellido = models.CharField(max_length=120, blank=True)
    segundo_apellido = models.CharField(max_length=120, blank=True)
    apellidos_pendientes_revision = models.BooleanField(default=True, editable=False)
    fecha_nacimiento = models.DateField()
    sexo = models.CharField(max_length=6, choices=Sexo.choices)
    codigo_personal = models.CharField("código personal", max_length=64, unique=True, null=True, blank=True)
    cui = models.CharField("CUI del estudiante", max_length=13, unique=True, null=True, blank=True, validators=[cui_guatemala])
    fotografia = models.ImageField(
        "fotografía", upload_to=ruta_fotografia, storage=FotografiasPrivadasStorage(),
        validators=[validar_fotografia], blank=True,
    )
    telefono_propio = models.CharField("teléfono propio", max_length=8, blank=True, validators=[telefono_guatemala])
    posee_telefono_propio = models.BooleanField("posee teléfono propio", default=False)
    direccion = models.TextField("dirección de residencia", max_length=500)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "estudiante"
        verbose_name_plural = "estudiantes"
        ordering = ["apellidos", "nombres", "pk"]
        indexes = [models.Index(fields=["apellidos", "nombres"], name="est_nombre_busqueda_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(sexo__in=["HOMBRE", "MUJER"]), name="est_sexo_valido"),
            models.CheckConstraint(
                condition=Q(posee_telefono_propio=True) & ~Q(telefono_propio="")
                | Q(posee_telefono_propio=False, telefono_propio=""),
                name="est_telefono_coherente",
            ),
        ]

    def clean(self):
        super().clean()
        self._validar_datos_corregibles()
        self.proteger_datos((
            "numero_expediente", "nombres", "apellidos", "primer_apellido", "segundo_apellido",
            "apellidos_pendientes_revision", "fecha_nacimiento", "sexo",
            "codigo_personal", "cui", "fotografia", "telefono_propio", "posee_telefono_propio", "direccion",
        ))

    def _validar_datos_corregibles(self):
        """Validación privada para el servicio auditado; no permite guardar cambios."""
        self.nombres, self.apellidos = normalizar_nombre(self.nombres), normalizar_nombre(self.apellidos)
        self.primer_apellido = normalizar_nombre(self.primer_apellido)
        self.segundo_apellido = normalizar_nombre(self.segundo_apellido)
        if self.primer_apellido and not self.apellidos_pendientes_revision:
            esperado = normalizar_nombre(f"{self.primer_apellido} {self.segundo_apellido}")
            if self.apellidos != esperado:
                raise ValidationError({"apellidos": "Los apellidos no coinciden con sus campos estructurados."})
        self.codigo_personal = (self.codigo_personal or "").strip().upper() or None
        self.cui = (self.cui or "").strip() or None
        self.telefono_propio = (self.telefono_propio or "").strip()
        errores = {}
        if not self.nombres:
            errores["nombres"] = "Introduce los nombres del estudiante."
        if not self.apellidos:
            errores["apellidos"] = "Introduce los apellidos del estudiante."
        if isinstance(self.fecha_nacimiento, date) and self.fecha_nacimiento > timezone.localdate():
            errores["fecha_nacimiento"] = "La fecha de nacimiento no puede ser futura."
        if self.posee_telefono_propio and not self.telefono_propio:
            errores["telefono_propio"] = "Introduce el teléfono propio o desmarca la casilla."
        if not self.posee_telefono_propio and self.telefono_propio:
            errores["telefono_propio"] = "Marca que posee teléfono propio para registrar este número."
        if not (self.direccion or "").strip():
            errores["direccion"] = "Introduce la dirección de residencia."
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        if self.fotografia and not self.fotografia._committed:
            self.fotografia = preparar_fotografia(self.fotografia.file)
        return models.Model.save(self, *args, **kwargs)

    @property
    def fotografia_disponible(self):
        if not self.fotografia:
            return False
        try:
            return self.fotografia.storage.exists(self.fotografia.name)
        except OSError:
            return False

    @property
    def edad(self):
        return calcular_edad(self.fecha_nacimiento)

    @property
    def nombre_completo(self):
        return f"{self.nombres} {self.apellidos}"

    @property
    def codigo_expediente(self):
        return f"CSA-{self.numero_expediente.hex.upper()}"

    @property
    def encargado_principal(self):
        return self.encargados.select_related("encargado").filter(principal=True).first()

    def __str__(self):
        return f"{self.codigo_expediente} · {self.nombre_completo}"


class Encargado(ExpedienteValidado):
    nombre_completo = models.CharField(max_length=241, blank=True, default="")
    nombres = models.CharField(max_length=120, blank=True)
    apellidos = models.CharField(max_length=120, blank=True)
    primer_apellido = models.CharField(max_length=120, blank=True)
    segundo_apellido = models.CharField(max_length=120, blank=True)
    cui = models.CharField("CUI", max_length=13, null=True, blank=True, unique=True, validators=[cui_guatemala])
    telefono = models.CharField("teléfono", max_length=8, validators=[telefono_guatemala])
    telefono_alternativo = models.CharField("teléfono alternativo", max_length=8, blank=True, validators=[telefono_guatemala])
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["apellidos", "nombres", "pk"]

    def clean(self):
        super().clean()
        self._validar_datos_corregibles()
        self.proteger_datos(("nombre_completo", "nombres", "apellidos", "primer_apellido", "segundo_apellido", "cui", "telefono", "telefono_alternativo"))

    def _validar_datos_corregibles(self):
        self.nombres, self.apellidos = normalizar_nombre(self.nombres), normalizar_nombre(self.apellidos)
        self.cui = (self.cui or "").strip() or None
        if not self.nombre_completo:
            if not self.nombres or not self.apellidos:
                raise ValidationError("Introduce el nombre completo del encargado.")
            self.nombre_completo = f"{self.nombres} {self.apellidos}"
        if not self.nombre_completo.strip():
            raise ValidationError("Introduce el nombre completo del encargado.")

    def __str__(self):
        return self.nombre_completo


class EstudianteEncargado(ExpedienteValidado):
    class Parentesco(models.TextChoices):
        PADRE = "PADRE", "Padre"
        MADRE = "MADRE", "Madre"
        ABUELO = "ABUELO", "Abuelo(a)"
        TIO = "TIO", "Tío(a)"
        HERMANO = "HERMANO", "Hermano(a)"
        PRIMO = "PRIMO", "Primo(a)"
        OTRO = "OTRO", "Otro encargado"

    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="encargados")
    encargado = models.ForeignKey(Encargado, on_delete=models.PROTECT, related_name="estudiantes")
    parentesco = models.CharField(max_length=7, choices=Parentesco.choices)
    especificacion_parentesco = models.CharField("especificación de parentesco", max_length=100, blank=True)
    principal = models.BooleanField(default=False)

    class Meta:
        verbose_name = "relación estudiante–encargado"
        verbose_name_plural = "relaciones estudiante–encargado"
        constraints = [
            models.UniqueConstraint(fields=["estudiante", "encargado"], name="est_encargado_vinculo_unico"),
            models.UniqueConstraint(fields=["estudiante"], condition=Q(principal=True), name="est_encargado_principal_unico"),
            models.CheckConstraint(condition=Q(parentesco__in=["PADRE", "MADRE", "ABUELO", "TIO", "HERMANO", "PRIMO", "OTRO"]), name="est_parentesco_valido"),
            models.CheckConstraint(condition=~Q(parentesco="OTRO") | ~Q(especificacion_parentesco=""), name="est_parentesco_otro_detalle"),
        ]

    def clean(self):
        super().clean()
        self._validar_datos_corregibles()
        self.proteger_datos(("estudiante_id", "encargado_id", "parentesco", "especificacion_parentesco", "principal"))

    def _validar_datos_corregibles(self):
        self.especificacion_parentesco = normalizar_nombre(self.especificacion_parentesco)
        if self.parentesco == self.Parentesco.OTRO and not self.especificacion_parentesco:
            raise ValidationError({"especificacion_parentesco": "Especifica el parentesco del otro encargado."})
        if self.parentesco != self.Parentesco.OTRO and self.especificacion_parentesco:
            raise ValidationError({"especificacion_parentesco": "La especificación solo corresponde a Otro encargado."})

    @property
    def descripcion_parentesco(self):
        return self.especificacion_parentesco if self.parentesco == self.Parentesco.OTRO else self.get_parentesco_display()

    def __str__(self):
        return f"{self.estudiante.codigo_expediente} · {self.encargado.nombre_completo}"


class Familia(models.Model):
    """Agrupación explícita; compartir encargado, apellido o domicilio no la crea."""

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    creada_por = models.ForeignKey("usuarios.Usuario", on_delete=models.PROTECT)
    creada_en = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Familia {self.identificador.hex[:8].upper()}"


class FamiliaEncargado(models.Model):
    familia = models.ForeignKey(Familia, on_delete=models.PROTECT, related_name="encargados")
    encargado = models.ForeignKey(Encargado, on_delete=models.PROTECT, related_name="familias")
    vinculada_por = models.ForeignKey("usuarios.Usuario", on_delete=models.PROTECT)
    vinculada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("familia", "encargado"), name="familia_encargado_unico")]


class FamiliaEstudiante(models.Model):
    familia = models.ForeignKey(Familia, on_delete=models.PROTECT, related_name="estudiantes")
    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, related_name="familias")
    ciclo = models.ForeignKey("academico.CicloEscolar", on_delete=models.PROTECT)
    vinculada_por = models.ForeignKey("usuarios.Usuario", on_delete=models.PROTECT)
    vinculada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("estudiante", "ciclo"), name="familia_estudiante_ciclo_unico")]


class ImportacionSIRE(models.Model):
    """Archivo recibido en privado; solo persisten sus filas de precarga, no el XLSX."""

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nombre_archivo = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64, unique=True)
    encabezados = models.JSONField(default=list)
    filas = models.JSONField(default=list)
    correspondencia = models.JSONField(default=dict)
    estado = models.CharField(max_length=10, choices=(("BORRADOR", "Borrador"), ("CONFIRMADA", "Confirmada")), default="BORRADOR")
    creada_por = models.ForeignKey("usuarios.Usuario", on_delete=models.PROTECT)
    creada_en = models.DateTimeField(auto_now_add=True)
    confirmada_en = models.DateTimeField(null=True, blank=True)
    importados = models.PositiveIntegerField(default=0)
    omitidos = models.PositiveIntegerField(default=0)
    errores = models.PositiveIntegerField(default=0)


class RegistroSIRE(models.Model):
    importacion = models.ForeignKey(ImportacionSIRE, on_delete=models.PROTECT, related_name="registros")
    fila = models.PositiveIntegerField()
    datos = models.JSONField(default=dict)
    incidencias = models.JSONField(default=list)
    codigo_personal = models.CharField(max_length=64, blank=True, db_index=True)
    estudiante = models.ForeignKey(Estudiante, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("importacion", "fila"), name="sire_fila_unica")]
