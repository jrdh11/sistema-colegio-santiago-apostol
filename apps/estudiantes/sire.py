"""Precarga privada de antecedentes SIRE, sin crear matrículas ni pagos."""

import hashlib
from zipfile import BadZipFile
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.core import signing
from django.db import models, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.permissions import institutional_permission_required
from .models import Estudiante, ImportacionSIRE, RegistroSIRE
from .sire_pdf import CORRESPONDENCIA as CORRESPONDENCIA_PDF, leer_pdf_sire


CAMPOS = ("nombres", "primer_apellido", "segundo_apellido", "apellidos_originales", "fecha_nacimiento", "codigo_personal", "sexo", "nivel_2026", "grado_2026", "carrera_2026", "ciclo_procedencia", "pagina_origen", "numero_origen", "codigo_fuente_pendiente")
MAX_BYTES = 5 * 1024 * 1024
MAX_FILAS = 3000
SELECCION_SALT = "estudiantes.sire.seleccion.v1"


def _texto(celda):
    if celda is None:
        return ""
    if isinstance(celda, (date, datetime)):
        return celda.date().isoformat() if isinstance(celda, datetime) else celda.isoformat()
    return str(celda).strip()[:500]


def leer_xlsx(archivo):
    from openpyxl import load_workbook

    if not archivo.name.lower().endswith(".xlsx") or archivo.size > MAX_BYTES or archivo.size == 0:
        raise ValidationError("Selecciona un XLSX de hasta 5 MiB.")
    try:
        libro = load_workbook(archivo, read_only=True, data_only=True, keep_links=False)
        if len(libro.sheetnames) != 1:
            raise ValidationError("Selecciona un archivo con una sola hoja para revisar sus columnas.")
        hoja = libro.active
        filas = hoja.iter_rows(values_only=True)
        encabezados = [_texto(c) for c in next(filas)]
        if not encabezados or len(encabezados) > 40 or not any(encabezados):
            raise ValidationError("No se pudo identificar una fila de encabezados válida.")
        datos = []
        for numero, fila in enumerate(filas, start=2):
            if numero > MAX_FILAS + 1:
                raise ValidationError("El archivo excede 3000 filas; divídelo antes de cargarlo.")
            valores = [_texto(c) for c in fila[:len(encabezados)]]
            if any(valores):
                datos.append({"fila": numero, "valores": valores})
        if not datos:
            raise ValidationError("El archivo no contiene registros.")
        return encabezados, datos
    except (OSError, ValueError, TypeError, StopIteration, BadZipFile) as error:
        raise ValidationError("No se pudo leer el XLSX de forma fiable.") from error
    finally:
        if "libro" in locals():
            libro.close()


def mapear(fila, correspondencia):
    valores = fila["valores"]
    return {campo: valores[indice] if indice < len(valores) else "" for campo, indice in correspondencia.items()}


def validar_correspondencia(encabezados, propuesta):
    resultado = {}
    for campo in CAMPOS:
        indice = propuesta.get(campo, "")
        if indice == "":
            continue
        try:
            indice = int(indice)
        except (TypeError, ValueError) as error:
            raise ValidationError("La correspondencia de columnas no es válida.") from error
        if indice < 0 or indice >= len(encabezados) or indice in resultado.values():
            raise ValidationError("Cada campo debe corresponder a una columna distinta del archivo.")
        resultado[campo] = indice
    if "nombres" not in resultado or not ({"primer_apellido", "apellidos_originales"} & resultado.keys()):
        raise ValidationError("Selecciona nombres y al menos una columna de apellidos sin dividirlos por espacios.")
    return resultado


def evaluar_filas(lote):
    mapeadas = [(fila["fila"], mapear(fila, lote.correspondencia)) for fila in lote.filas]
    codigos = {datos.get("codigo_personal", "").strip().upper() for _, datos in mapeadas}
    codigos.discard("")
    registrados = set(Estudiante.objects.filter(codigo_personal__in=codigos).values_list("codigo_personal", flat=True))
    registrados.update(RegistroSIRE.objects.filter(codigo_personal__in=codigos).values_list("codigo_personal", flat=True))
    vistos = set()
    evaluados = []
    for numero, datos in mapeadas:
        codigo = datos.get("codigo_personal", "").strip().upper()
        incidencias = []
        omitido = bool(codigo and (codigo in vistos or codigo in registrados))
        if codigo:
            vistos.add(codigo)
        if omitido:
            incidencias.append("Código personal duplicado; se omitirá.")
        if not codigo:
            incidencias.append("Sin código personal verificable; no se vincula automáticamente.")
        if not datos.get("nombres"):
            incidencias.append("Nombres pendientes.")
        if not (datos.get("primer_apellido") or datos.get("apellidos_originales")):
            incidencias.append("Apellidos pendientes.")
        fecha = datos.get("fecha_nacimiento")
        try:
            if fecha:
                date.fromisoformat(fecha)
            else:
                incidencias.append("Fecha de nacimiento pendiente.")
        except ValueError:
            incidencias.append("Fecha de nacimiento sin formato ISO fiable.")
        if not datos.get("primer_apellido") and datos.get("apellidos_originales"):
            incidencias.append("Apellidos originales sin división verificada.")
        evaluados.append({"fila": numero, "datos": datos, "codigo": codigo,
                          "omitido": omitido, "incidencias": incidencias})
    return evaluados


def confirmar_importacion(importacion, actor):
    with transaction.atomic():
        lote = ImportacionSIRE.objects.select_for_update().get(pk=importacion.pk)
        if lote.creada_por_id != actor.pk:
            raise ValidationError("Este archivo pertenece a otra sesión de trabajo.")
        if lote.estado == "CONFIRMADA":
            return lote
        if not lote.correspondencia:
            raise ValidationError("Revisa la correspondencia de columnas antes de confirmar.")
        importados = omitidos = errores = 0
        registros = []
        for fila in evaluar_filas(lote):
            if fila["omitido"]:
                omitidos += 1
                continue
            if fila["incidencias"]:
                errores += 1
            registros.append(RegistroSIRE(importacion=lote, fila=fila["fila"], datos=fila["datos"],
                                        incidencias=fila["incidencias"], codigo_personal=fila["codigo"]))
            importados += 1
        RegistroSIRE.objects.bulk_create(registros, batch_size=200)
        models.QuerySet(model=ImportacionSIRE).filter(pk=lote.pk, estado="BORRADOR").update(
            estado="CONFIRMADA", confirmada_en=timezone.now(), importados=importados,
            omitidos=omitidos, errores=errores, filas=[])
        lote.refresh_from_db()
        return lote


def validar_seleccion(*, actor, seleccion, token, datos):
    try:
        firma = signing.loads(seleccion, salt=SELECCION_SALT, max_age=7200)
        if firma["actor"] != actor.pk or firma["token"] != str(token):
            raise ValueError
        registro = RegistroSIRE.objects.get(pk=firma["registro"], importacion__estado="CONFIRMADA",
                                            estudiante__isnull=True, codigo_personal=firma["codigo"])
        if not registro.codigo_personal:
            raise ValueError
        originales = registro.datos
        for campo in ("nombres", "primer_apellido", "segundo_apellido", "fecha_nacimiento", "codigo_personal", "sexo"):
            esperado = originales.get(campo)
            recibido = datos.get(campo)
            if esperado and str(recibido).strip().casefold() != str(esperado).strip().casefold():
                raise ValueError
        if not originales.get("primer_apellido") and originales.get("apellidos_originales"):
            apellidos_confirmados = " ".join(" ".join(str(datos.get(campo) or "").split())
                                            for campo in ("primer_apellido", "segundo_apellido")).strip()
            apellidos_originales = " ".join(originales["apellidos_originales"].split())
            if apellidos_confirmados.casefold() != apellidos_originales.casefold():
                raise ValueError
        return registro
    except (signing.BadSignature, KeyError, ValueError, TypeError, RegistroSIRE.DoesNotExist) as error:
        raise ValidationError({"sire_seleccion": "Selecciona de nuevo el antecedente SIRE; los datos identificables cambiaron."}) from error


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@require_http_methods(("GET", "POST"))
def importar(request):
    importacion = None
    error = ""
    referencia = request.GET.get("lote") or request.POST.get("lote")
    if referencia:
        importacion = get_object_or_404(ImportacionSIRE, identificador=referencia, creada_por=request.user)
    if request.method == "POST":
        try:
            accion = request.POST.get("accion")
            if accion == "CARGAR" and not importacion:
                archivo = request.FILES.get("archivo")
                if not archivo:
                    raise ValidationError("Selecciona un archivo XLSX o PDF SIRE.")
                contenido = archivo.read(MAX_BYTES + 1)
                if len(contenido) > MAX_BYTES:
                    raise ValidationError("El archivo excede 5 MiB.")
                archivo.seek(0)
                es_pdf = archivo.name.lower().endswith(".pdf")
                encabezados, filas = (leer_pdf_sire(archivo, max_bytes=MAX_BYTES, max_filas=MAX_FILAS)
                                      if es_pdf else leer_xlsx(archivo))
                huella = hashlib.sha256(contenido).hexdigest()
                if ImportacionSIRE.objects.filter(sha256=huella).exists():
                    raise ValidationError("Este archivo ya fue cargado; revisa su lote anterior.")
                importacion = ImportacionSIRE.objects.create(nombre_archivo=archivo.name[:255],
                    sha256=huella, encabezados=encabezados, filas=filas, creada_por=request.user,
                    correspondencia=CORRESPONDENCIA_PDF if es_pdf else {})
            elif accion == "MAPEAR" and importacion and importacion.estado == "BORRADOR" and not importacion.nombre_archivo.lower().endswith(".pdf"):
                propuesta = {campo: request.POST.get(campo, "") for campo in CAMPOS}
                correspondencia = validar_correspondencia(importacion.encabezados, propuesta)
                models.QuerySet(model=ImportacionSIRE).filter(pk=importacion.pk).update(correspondencia=correspondencia)
                importacion.refresh_from_db()
            elif accion == "CONFIRMAR" and importacion:
                if request.POST.get("confirmar") != "on":
                    raise ValidationError("Confirma explícitamente la importación de antecedentes.")
                importacion = confirmar_importacion(importacion, request.user)
            else:
                raise ValidationError("Acción no válida.")
        except ValidationError as exc:
            error = "; ".join(exc.messages)
    evaluados = evaluar_filas(importacion) if importacion and importacion.correspondencia and importacion.estado == "BORRADOR" else []
    muestra = evaluados[:25]
    return render(request, "estudiantes/importar_sire.html", {
        "lote": importacion, "campos": CAMPOS, "muestra": muestra, "error": error,
        "pdf_fijo": bool(importacion and importacion.nombre_archivo.lower().endswith(".pdf")),
        "conteo_omitidos": sum(f["omitido"] for f in evaluados),
        "conteo_incidencias": sum(bool(f["incidencias"]) and not f["omitido"] for f in evaluados),
    })


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_http_methods(("GET",))
def buscar_precarga(request):
    query = request.GET.get("q", "").strip()
    token = request.GET.get("token", "")
    if set(request.GET) - {"q", "token"} or len(query) < 3 or len(query) > 100 or len(token) > 40:
        return JsonResponse({"resultados": []}, status=400)
    filas = RegistroSIRE.objects.filter(importacion__estado="CONFIRMADA", estudiante__isnull=True)
    filas = filas.filter(models.Q(codigo_personal__icontains=query) | models.Q(datos__nombres__icontains=query)
        | models.Q(datos__primer_apellido__icontains=query) | models.Q(datos__apellidos_originales__icontains=query))[:10]
    existentes = Estudiante.objects.filter(models.Q(nombres__icontains=query) | models.Q(apellidos__icontains=query)
        | models.Q(codigo_personal__icontains=query)).order_by("pk")[:10]
    previos = [{"tipo": "EXPEDIENTE", "nombres": e.nombres, "apellidos": e.apellidos,
        "codigo": e.codigo_personal or e.codigo_expediente, "expediente": str(e.numero_expediente),
        "seleccionable": True} for e in existentes]
    precarga = [{"tipo": "SIRE", "id": f.pk, "nombres": f.datos.get("nombres", ""),
        "primer_apellido": f.datos.get("primer_apellido", ""), "segundo_apellido": f.datos.get("segundo_apellido", ""),
        "apellidos": f.datos.get("apellidos_originales") or " ".join((f.datos.get("primer_apellido", ""), f.datos.get("segundo_apellido", ""))).strip(),
        "fecha_nacimiento": f.datos.get("fecha_nacimiento", ""), "sexo": f.datos.get("sexo", ""),
        "nivel_2026": f.datos.get("nivel_2026", ""), "grado_2026": f.datos.get("grado_2026", ""),
        "carrera_2026": f.datos.get("carrera_2026", ""),
        "codigo": f.codigo_personal, "seleccionable": bool(f.codigo_personal and f.datos.get("fecha_nacimiento") and f.datos.get("nombres")),
        "seleccion": signing.dumps({"actor": request.user.pk, "token": token, "registro": f.pk,
            "codigo": f.codigo_personal}, salt=SELECCION_SALT) if f.codigo_personal else ""} for f in filas]
    return JsonResponse({"resultados": (previos + precarga)[:10]})
