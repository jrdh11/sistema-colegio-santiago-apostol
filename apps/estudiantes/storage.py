"""Almacenamiento privado: las fotografías se consultan mediante vistas protegidas."""

from pathlib import PurePosixPath
import uuid

from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class FotografiasPrivadasStorage(FileSystemStorage):
    def url(self, name):
        raise ValueError("La fotografía requiere la ruta de consulta autenticada.")


def ruta_fotografia(instance, filename):
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in {".jpg", ".png"}:
        extension = ".jpg"
    return f"estudiantes/{instance.numero_expediente.hex}/{uuid.uuid4().hex}{extension}"
