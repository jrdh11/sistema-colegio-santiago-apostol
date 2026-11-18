"""Límites antes de guardar archivos; conserva los handlers normales de Django."""

import re

from django.core.files.uploadhandler import FileUploadHandler, StopUpload
from django.http import HttpResponseBadRequest
from .fotografias import MAX_FOTO_BYTES


def _es_carga_logotipo(ruta):
    return ruta == "/configuracion-institucional/" or ruta == "/admin/core/configuracioninstitucional/1/change/"


def _es_actualizacion_fotografia(ruta):
    return bool(re.fullmatch(r"/estudiantes/[0-9a-fA-F-]{36}/fotografia/actualizar/", ruta))


class LimiteFotografiaUploadHandler(FileUploadHandler):
    def __init__(self, request=None):
        super().__init__(request)
        self.aplica = bool(request and (
            request.path == "/inscripciones/nueva/" or _es_actualizacion_fotografia(request.path)
        ))
        self.es_logotipo = bool(request and _es_carga_logotipo(request.path))
        self.total = 0
        self.archivos = 0

    def new_file(self, field_name, file_name, *args, **kwargs):
        super().new_file(field_name, file_name, *args, **kwargs)
        if self.aplica or self.es_logotipo:
            self.archivos += 1
            if self.archivos > 1 or field_name != ("logotipo" if self.es_logotipo else "fotografia"):
                self.request.csa_upload_error = "Selecciona únicamente un logotipo." if self.es_logotipo else "Selecciona únicamente una fotografía para este registro."
                raise StopUpload(connection_reset=False)

    def receive_data_chunk(self, raw_data, start):
        if self.aplica or self.es_logotipo:
            self.total += len(raw_data)
            if self.total > (2 * 1024 * 1024 if self.es_logotipo else MAX_FOTO_BYTES):
                self.request.csa_upload_error = "El logotipo no puede superar 2 MiB." if self.es_logotipo else "La fotografía no puede superar 5 MB."
                raise StopUpload(connection_reset=False)
        return raw_data

    def file_complete(self, file_size):
        return None


class LimiteRegistroMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and _es_carga_logotipo(request.path):
            try:
                longitud_logotipo = int(request.META.get("CONTENT_LENGTH", "0") or 0)
            except ValueError:
                longitud_logotipo = 0
            if longitud_logotipo > 3 * 1024 * 1024:
                return HttpResponseBadRequest("La solicitud supera el límite permitido. El logotipo admite hasta 2 MiB.")
        if request.method == "POST" and (
            request.path == "/inscripciones/nueva/" or _es_actualizacion_fotografia(request.path)
        ):
            try:
                longitud = int(request.META.get("CONTENT_LENGTH", "0") or 0)
            except ValueError:
                longitud = 0
            if longitud > 7 * 1024 * 1024:
                return HttpResponseBadRequest("La solicitud supera el límite permitido. La fotografía admite hasta 5 MB.")
        return self.get_response(request)
