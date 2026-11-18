"""Sustitución auditada de fotografías privadas, sin alterar el expediente."""

import json

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.correcciones.policy import es_autoridad

from .fotografias import preparar_fotografia
from .models import Estudiante
from .storage import ruta_fotografia


def actualizar_fotografia(*, actor, estudiante_id, archivo):
    """Guarda la nueva foto y su auditoría; conserva siempre la versión anterior."""
    usuario = get_user_model().objects.get(pk=actor.pk)
    if not es_autoridad(usuario):
        raise PermissionDenied
    limpia = preparar_fotografia(archivo)
    almacenamiento = Estudiante._meta.get_field("fotografia").storage
    nueva_ruta = None
    try:
        with transaction.atomic():
            estudiante = Estudiante.objects.select_for_update().get(pk=estudiante_id)
            ruta_anterior = estudiante.fotografia.name or ""
            nueva_ruta = almacenamiento.save(ruta_fotografia(estudiante, limpia.name), limpia)
            if Estudiante.objects.filter(pk=estudiante.pk).update(
                fotografia=nueva_ruta, actualizado_en=timezone.now(),
            ) != 1:
                raise ValidationError("El expediente cambió. Vuelve a consultar la ficha.")
            LogEntry.objects.create(
                user=usuario,
                content_type=ContentType.objects.get_for_model(Estudiante),
                object_id=str(estudiante.pk),
                object_repr=estudiante.nombre_completo[:200],
                action_flag=CHANGE,
                change_message=json.dumps({
                    "operacion": "fotografia_estudiante_actualizada",
                    "fotografia_anterior": ruta_anterior,
                    "fotografia_nueva": nueva_ruta,
                }),
            )
            estudiante.fotografia.name = nueva_ruta
            return estudiante
    except Exception:
        if nueva_ruta:
            almacenamiento.delete(nueva_ruta)
        raise
