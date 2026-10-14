"""Decodificación limitada y reconstrucción de imágenes sin metadatos ni payloads."""

from io import BytesIO
from pathlib import PurePosixPath
import uuid
import warnings

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_FOTO_BYTES = 5 * 1024 * 1024
MAX_FOTO_PIXELES = 16_000_000
MAX_FOTO_DIMENSION = 6000
FORMATOS = {"JPEG": {".jpg", ".jpeg"}, "PNG": {".png"}}


def _decodificar(archivo):
    if getattr(archivo, "size", 0) > MAX_FOTO_BYTES:
        raise ValidationError("La fotografía no puede superar 5 MB.")
    nombre = getattr(archivo, "name", "") or ""
    extension = PurePosixPath(nombre.replace("\\", "/")).suffix.lower()
    try:
        archivo.seek(0)
        contenido = archivo.read(MAX_FOTO_BYTES + 1)
        archivo.seek(0)
    except (OSError, ValueError) as error:
        raise ValidationError("No se pudo leer la fotografía. Selecciona el archivo nuevamente.") from error
    if len(contenido) > MAX_FOTO_BYTES:
        raise ValidationError("La fotografía no puede superar 5 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(contenido)) as imagen:
                formato = imagen.format
                if formato not in FORMATOS or extension not in FORMATOS[formato]:
                    raise ValidationError("Selecciona una fotografía JPEG o PNG con extensión correspondiente.")
                ancho, alto = imagen.size
                if max(ancho, alto) > MAX_FOTO_DIMENSION or ancho * alto > MAX_FOTO_PIXELES:
                    raise ValidationError("La fotografía supera las dimensiones permitidas (6000 px y 16 megapíxeles).")
                imagen.verify()
            with Image.open(BytesIO(contenido)) as imagen:
                imagen.load()
                orientada = ImageOps.exif_transpose(imagen)
                limpia = orientada.convert("RGBA" if formato == "PNG" and "A" in orientada.getbands() else "RGB")
                limpia.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                return limpia, formato
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValidationError("El archivo no es una fotografía JPEG o PNG válida.") from error


def validar_fotografia(valor):
    if not valor or getattr(valor, "_committed", False):
        return
    imagen, _ = _decodificar(valor)
    imagen.close()


def preparar_fotografia(archivo):
    imagen, formato = _decodificar(archivo)
    salida = BytesIO()
    # Crear una imagen nueva impide conservar EXIF, comentarios o datos anexados.
    reconstruida = Image.new(imagen.mode, imagen.size)
    reconstruida.paste(imagen)
    try:
        if formato == "JPEG":
            reconstruida.save(salida, format="JPEG", quality=88, optimize=True)
            extension = ".jpg"
        else:
            reconstruida.save(salida, format="PNG", optimize=True)
            extension = ".png"
    finally:
        imagen.close()
        reconstruida.close()
    return ContentFile(salida.getvalue(), name=f"{uuid.uuid4().hex}{extension}")
