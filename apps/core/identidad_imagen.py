"""Decodificación limitada y reconstrucción del logotipo sin metadatos."""

from io import BytesIO
from pathlib import PurePosixPath
import uuid
import warnings

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_LOGOTIPO_BYTES = 2 * 1024 * 1024
MAX_LOGOTIPO_DIMENSION = 4096
MAX_LOGOTIPO_PIXELES = 8_000_000
FORMATOS = {"PNG": ({".png"}, "image/png", "png"), "JPEG": ({".jpg", ".jpeg"}, "image/jpeg", "jpg")}


def preparar_logotipo(archivo):
    if getattr(archivo, "size", 0) > MAX_LOGOTIPO_BYTES:
        raise ValidationError("El logotipo no puede superar 2 MiB.")
    try:
        archivo.seek(0)
        contenido = archivo.read(MAX_LOGOTIPO_BYTES + 1)
        archivo.seek(0)
    except (AttributeError, OSError, ValueError) as error:
        raise ValidationError("Selecciona nuevamente el logotipo.") from error
    if len(contenido) > MAX_LOGOTIPO_BYTES:
        raise ValidationError("El logotipo no puede superar 2 MiB.")
    extension = PurePosixPath((getattr(archivo, "name", "") or "").replace("\\", "/")).suffix.lower()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(contenido)) as imagen:
                formato = imagen.format
                if formato not in FORMATOS or extension not in FORMATOS[formato][0]:
                    raise ValidationError("Selecciona un logotipo PNG o JPEG con su extensión correspondiente.")
                ancho, alto = imagen.size
                if min(ancho, alto) < 1 or max(ancho, alto) > MAX_LOGOTIPO_DIMENSION or ancho * alto > MAX_LOGOTIPO_PIXELES:
                    raise ValidationError("El logotipo admite hasta 4096 px por lado y 8 megapíxeles.")
                if getattr(imagen, "is_animated", False):
                    raise ValidationError("Selecciona una imagen estática PNG o JPEG.")
                imagen.verify()
            with Image.open(BytesIO(contenido)) as imagen:
                imagen.load()
                orientada = ImageOps.exif_transpose(imagen)
                modo = "RGBA" if formato == "PNG" else "RGB"
                convertida = orientada.convert(modo)
                limpia = Image.new(modo, convertida.size)
                limpia.paste(convertida)
                salida = BytesIO()
                try:
                    opciones = {"quality": 90} if formato == "JPEG" else {}
                    limpia.save(salida, format=formato, optimize=True, **opciones)
                finally:
                    convertida.close()
                    limpia.close()
                    if orientada is not imagen:
                        orientada.close()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombWarning, Image.DecompressionBombError) as error:
        raise ValidationError("El archivo no es un logotipo PNG o JPEG válido.") from error
    resultado = salida.getvalue()
    if len(resultado) > MAX_LOGOTIPO_BYTES:
        raise ValidationError("El logotipo normalizado supera 2 MiB. Selecciona una imagen más pequeña.")
    _, mime, sufijo = FORMATOS[formato]
    return ContentFile(resultado, name=f"identidad/{uuid.uuid4().hex}.{sufijo}"), mime
