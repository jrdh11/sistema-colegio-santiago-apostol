"""Almacén aislado: únicamente la vista del logotipo publica su imagen actual."""

import re

from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


RUTA_LOGOTIPO = re.compile(r"identidad/[0-9a-f]{32}\.(?:png|jpg)\Z")


@deconstructible
class IdentidadStorage(FileSystemStorage):
    def url(self, name):
        raise ValueError("El logotipo se entrega por su ruta institucional dedicada.")

    def get_available_name(self, name, max_length=None):
        if not RUTA_LOGOTIPO.fullmatch(name) or self.exists(name):
            raise ValueError("El identificador del logotipo no está disponible.")
        return name
