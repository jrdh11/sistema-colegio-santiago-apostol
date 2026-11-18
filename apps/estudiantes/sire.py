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
from .sire_grados import clave, dividir_apellidos, nombre_presentacion, procedencia_y_sugerencia


CAMPOS = ("nombres", "primer_apellido", "segundo_apellido", "apellidos_originales", "fecha_nacimiento", "codigo_personal", "sexo", "nivel_2026", "grado_2026", "carrera_2026", "ciclo_procedencia", "pagina_origen", "numero_origen", "codigo_fuente_pendiente", "cui_estudiante", "establecimiento_2026", "incidencia_lectura")
MAX_BYTES = 5 * 1024 * 1024
MAX_FILAS = 3000
SELECCION_SALT = "estudiantes.sire.seleccion.v1"


def _cui_valido(valor):
    return bool(valor and len(valor) == 13 and valor.isascii() and valor.isdigit())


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
    cuis = {datos.get("cui_estudiante", "").strip() for _, datos in mapeadas
            if _cui_valido(datos.get("cui_estudiante", "").strip())}
    cuis.discard("")
    cuis_registrados = set(Estudiante.objects.filter(cui__in=cuis).values_list("cui", flat=True))
    cuis_registrados.update(RegistroSIRE.objects.filter(datos__cui_estudiante__in=cuis).values_list("datos__cui_estudiante", flat=True))
    vistos = set()
    cuis_vistos = set()
    evaluados = []
    for numero, datos in mapeadas:
        codigo = datos.get("codigo_personal", "").strip().upper()
        cui = datos.get("cui_estudiante", "").strip()
        incidencias = []
        codigo_duplicado = bool(codigo and (codigo in vistos or codigo in registrados))
        cui_duplicado = bool(_cui_valido(cui) and (cui in cuis_vistos or cui in cuis_registrados))
        omitido = codigo_duplicado or cui_duplicado
        if cui_duplicado:
            incidencias.append("CUI del estudiante duplicado; se omitirá.")
        if cui and not _cui_valido(cui):
            incidencias.append("CUI del estudiante sin trece dígitos; requiere revisión.")
        if codigo:
            vistos.add(codigo)
        if _cui_valido(cui):
            cuis_vistos.add(cui)
        if codigo_duplicado:
            incidencias.append("Código personal duplicado; se omitirá.")
        if not codigo:
            incidencias.append("Sin código personal verificable; no se vincula automáticamente.")
        if not datos.get("nombres"):
            incidencias.append("Nombres pendientes.")
        if datos.get("incidencia_lectura"):
            incidencias.append(datos["incidencia_lectura"])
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
        if (not datos.get("primer_apellido") and datos.get("apellidos_originales")
                and dividir_apellidos(datos["apellidos_originales"])[2]):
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
        if registro.datos.get("incidencia_lectura"):
            raise ValueError
        originales = registro.datos
        for campo in ("nombres", "primer_apellido", "segundo_apellido", "fecha_nacimiento", "codigo_personal", "sexo"):
            esperado = originales.get(campo)
            recibido = datos.get(campo)
            if esperado and " ".join(str(recibido or "").split()).casefold() != " ".join(str(esperado).split()).casefold():
                raise ValueError
        if not originales.get("primer_apellido") and originales.get("apellidos_originales"):
            apellidos_confirmados = " ".join(" ".join(str(datos.get(campo) or "").split())
                                            for campo in ("primer_apellido", "segundo_apellido")).strip()
            apellidos_originales = " ".join(originales["apellidos_originales"].split())
            if apellidos_confirmados.casefold() != apellidos_originales.casefold():
                raise ValueError
        if _cui_valido(originales.get("cui_estudiante", "")) and datos.get("cui") != originales["cui_estudiante"]:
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
        | models.Q(datos__primer_apellido__icontains=query) | models.Q(datos__segundo_apellido__icontains=query)
        | models.Q(datos__apellidos_originales__icontains=query)).order_by("pk")[:10]
    existentes = Estudiante.objects.filter(models.Q(nombres__icontains=query) | models.Q(apellidos__icontains=query)
        | models.Q(codigo_personal__icontains=query)).order_by("pk")[:10]
    previos = [{"tipo": "EXPEDIENTE", "nombres": e.nombres, "apellidos": e.apellidos,
        "codigo": e.codigo_personal or e.codigo_expediente, "expediente": str(e.numero_expediente),
        "seleccionable": True} for e in existentes]
    from apps.academico.models import OfertaAcademica
    ofertas = list(OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027, tarifas__activo=True).distinct())
    precarga = []
    for f in filas:
        datos = f.datos
        apellidos = datos.get("apellidos_originales") or " ".join((datos.get("primer_apellido", ""), datos.get("segundo_apellido", ""))).strip()
        primero, segundo, revisar = (dividir_apellidos(apellidos) if not datos.get("primer_apellido") else
            (nombre_presentacion(datos.get("primer_apellido")), nombre_presentacion(datos.get("segundo_apellido")), False))
        interpretacion = procedencia_y_sugerencia(datos)
        compatibles = [oferta for oferta in ofertas if interpretacion and interpretacion["nivel"]
            and oferta.nivel.codigo == interpretacion["nivel"] and oferta.grado.codigo == interpretacion["grado"]
            and (oferta.carrera.codigo if oferta.carrera_id else None) == interpretacion["carrera"]]
        precarga.append({"tipo": "SIRE", "id": f.pk, "nombres": nombre_presentacion(datos.get("nombres")),
            "primer_apellido": primero, "segundo_apellido": segundo, "apellidos": nombre_presentacion(apellidos),
            "revisar_apellidos": revisar, "fecha_nacimiento": datos.get("fecha_nacimiento", ""),
            "sexo": datos.get("sexo", ""), "cui": datos.get("cui_estudiante", "") if _cui_valido(datos.get("cui_estudiante", "")) else "",
            "nivel_2026": datos.get("nivel_2026", ""), "grado_2026": datos.get("grado_2026", ""),
            "grado_csa_2026": ({"prekinder": "Prekínder", "kinder": "Kinder", "preparatoria": "Preparatoria"}.get(interpretacion["grado_anterior"])
                if interpretacion and interpretacion["nivel_anterior"] == "preprimaria" else ""),
            "carrera_2026": datos.get("carrera_2026", ""), "oferta_sugerida": compatibles[0].pk if len(compatibles) == 1 else None,
            "estudia_en_colegio": bool(datos.get("ciclo_procedencia") == "2026" and
                clave(datos.get("establecimiento_2026")) in ("COLEGIO SANTIAGO APOSTOL", "COLEGIO PRIVADO MIXTO SANTIAGO APOSTOL")),
            "codigo": f.codigo_personal, "seleccionable": bool(f.codigo_personal and datos.get("fecha_nacimiento") and datos.get("nombres") and not datos.get("incidencia_lectura")),
            "seleccion": signing.dumps({"actor": request.user.pk, "token": token, "registro": f.pk,
                "codigo": f.codigo_personal}, salt=SELECCION_SALT) if f.codigo_personal else ""})
    return JsonResponse({"resultados": (previos + precarga)[:10]})
