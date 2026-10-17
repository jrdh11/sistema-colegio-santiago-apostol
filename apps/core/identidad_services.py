"""Identidad centralizada, lectura sin escrituras y sustitución validada del logotipo."""

from dataclasses import dataclass
import logging
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, OperationalError, connection, models, transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from .identidad_imagen import preparar_logotipo
from .identidad_policy import puede_configurar_identidad, puede_configurar_identidad_tecnica
from .identidad_storage import IdentidadStorage, RUTA_LOGOTIPO
from .models import ConfiguracionInstitucional, NOMBRE_INSTITUCIONAL


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IdentidadInstitucional:
    nombre: str = NOMBRE_INSTITUCIONAL
    logo_url: str | None = None
    revision: uuid.UUID | None = None
    fecha_actualizacion: object = None


def obtener_identidad():
    """La ausencia de tabla/configuración/imagen no impide login o documentos."""
    try:
        actual = ConfiguracionInstitucional.objects.filter(pk=1).first()
    except DatabaseError:
        return IdentidadInstitucional()
    if actual is None:
        return IdentidadInstitucional()
    disponible = False
    if actual.logotipo and RUTA_LOGOTIPO.fullmatch(actual.logotipo.name):
        try:
            disponible = actual.logotipo.storage.exists(actual.logotipo.name)
        except OSError:
            pass
    return IdentidadInstitucional(
        nombre=actual.nombre or NOMBRE_INSTITUCIONAL,
        logo_url=reverse("core:logotipo_institucional", kwargs={"revision": actual.revision}) if disponible else None,
        revision=actual.revision, fecha_actualizacion=actual.fecha_actualizacion,
    )


def _borrar_archivo(storage, nombre):
    try:
        storage.delete(nombre)
    except Exception:
        logger.warning("No se pudo retirar una versión del logotipo institucional.")


def actualizar_identidad(*, actor, logotipo, revision_revisada, confirmar, via_admin=False):
    if confirmar is not True:
        raise ValidationError("Confirma la modificación del logotipo institucional.")
    try:
        revision = uuid.UUID(str(revision_revisada))
    except (ValueError, TypeError, AttributeError) as error:
        raise ValidationError("Abre nuevamente la configuración institucional.") from error
    contenido, mime = preparar_logotipo(logotipo)
    storage = IdentidadStorage()
    nuevo = None
    # La frontera durable impide que una transacción exterior revierta después
    # de devolver el archivo nuevo; el Admin utiliza esta misma frontera.
    try:
        with transaction.atomic(durable=True):
            if connection.vendor == "sqlite":
                models.QuerySet(model=ConfiguracionInstitucional).filter(pk=1).update(nombre=F("nombre"))
            actual = ConfiguracionInstitucional.objects.select_for_update().filter(pk=1).first()
            actual_actor = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
            autorizado = puede_configurar_identidad_tecnica if via_admin else puede_configurar_identidad
            if not autorizado(actual_actor):
                raise PermissionDenied
            if actual is None or actual.revision != revision:
                raise ValidationError("La identidad cambió. Actualiza la página y revisa el logotipo vigente.")
            anterior = actual.logotipo.name
            nuevo = storage.save(contenido.name, contenido)
            nueva_revision = uuid.uuid4()
            ahora = timezone.now()
            cambios = {
                "logotipo": nuevo, "logotipo_mime": mime, "revision": nueva_revision,
                "fecha_actualizacion": ahora, "actualizado_por_id": actual_actor.pk,
            }
            actualizados = models.QuerySet(model=ConfiguracionInstitucional).filter(pk=1, revision=revision).update(**cambios)
            if actualizados != 1:
                raise ValidationError("La identidad cambió. Actualiza la página antes de guardar.")
            if anterior and RUTA_LOGOTIPO.fullmatch(anterior):
                transaction.on_commit(lambda: _borrar_archivo(storage, anterior))
            for campo, valor in cambios.items():
                setattr(actual, campo, valor)
        return actual
    except (IntegrityError, OperationalError, OSError) as error:
        if nuevo:
            _borrar_archivo(storage, nuevo)
        raise ValidationError("La configuración está ocupada o cambió. Espera y vuelve a revisar la página.") from error
    except BaseException:
        if nuevo:
            _borrar_archivo(storage, nuevo)
        raise
    finally:
        contenido.close()
