"""Registro y consultas privadas con permisos diferenciados y fichas inmutables."""

import time
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from apps.core.context import dashboard_context
from apps.core.constants import SCHOOL_YEAR
from apps.core.permissions import has_institutional_permission, institutional_permission_required
from apps.estudiantes.models import Estudiante
from apps.documentacion.policy import puede_registrar_documentacion
from apps.correcciones.policy import es_autoridad, puede_solicitar
from apps.pagos.forms import PagoInicialForm
from apps.pagos.context import contexto_operativo_cobros
from apps.pagos.models import PagoInscripcion
from apps.pagos.policy import puede_consultar_pagos, puede_registrar_cobro
from apps.pagos.registration import registrar_inscripcion_con_pago
from apps.pagos.services import resumen_inscripcion
from apps.pagos.mensual_views import contexto_mensualidades
from apps.pagos.beca_views import contexto_becas
from apps.pagos.beca_services import puede_solicitar_beca
from apps.pagos.anulacion_context import preparar_pagos

from .forms import FiltrosInscripcionForm, InscripcionPagoForm, edad_en_fecha, ofertas_disponibles
from apps.academico.calendario import puede_configurar
from apps.academico.models import CicloEscolar
from .models import Inscripcion, requiere_procedencia
from .busqueda import filtrar_estudiantes as _search
from .encargados import puede_reutilizar_encargados


SESSION_TOKENS = "csa_preinscripcion_tokens"
TOKEN_LIFETIME = 2 * 60 * 60


def _context(request, **extra):
    from .traslados import puede_verificar
    from apps.academico.tarifas import autoridad
    from apps.academico.horarios import puede_configurar as puede_configurar_horarios
    return {
        'puede_verificar_traslado':puede_verificar(request.user),
        'puede_importar_sire':has_institutional_permission(request.user, "usuarios.autorizar_correcciones_inscripcion"),
        'puede_configurar_tarifas':autoridad(request.user),
        'puede_configurar_horarios':puede_configurar_horarios(request.user),
        **dashboard_context(request), "modulo_actual": "inscripciones", "school_year": "Según la oferta académica",
        "puede_consultar": has_institutional_permission(request.user, "usuarios.consultar_inscripciones"),
        "puede_registrar": has_institutional_permission(request.user, "usuarios.registrar_preinscripciones"),
        "puede_cobrar": puede_registrar_cobro(request.user),
        **extra,
    }


def _pagination_query(request):
    query = request.GET.copy()
    query.pop("page", None)
    return query.urlencode()


def _principal(estudiante):
    return estudiante.encargados.select_related("encargado").filter(principal=True).first() if estudiante else None


def _emitir_token(request):
    ahora = time.time()
    tokens = {key: value for key, value in request.session.get(SESSION_TOKENS, {}).items() if value.get("actor") == request.user.pk and ahora - value.get("emitido", 0) <= TOKEN_LIFETIME}
    # Limita el crecimiento de la sesión manteniendo reenvíos recientes idempotentes.
    tokens = dict(sorted(tokens.items(), key=lambda item: item[1]["emitido"])[-15:])
    token = str(uuid.uuid4())
    tokens[token] = {"actor": request.user.pk, "emitido": ahora}
    request.session[SESSION_TOKENS] = tokens
    return token


def _token_valido(request, token):
    try:
        token = str(uuid.UUID(str(token)))
    except (ValueError, AttributeError, TypeError):
        return False
    registro = request.session.get(SESSION_TOKENS, {}).get(token, {})
    return bool(registro.get("actor") == request.user.pk and 0 <= time.time() - registro.get("emitido", 0) <= TOKEN_LIFETIME)


def _ofertas_json():
    if ofertas_disponibles().values("ciclo_escolar_id").distinct().count() > 1:
        return []
    # Obtiene las 23 ofertas desde SQL, sin nombres académicos ni tarifas en JS.
    ofertas = list(ofertas_disponibles().prefetch_related("tarifas"))
    resultado = []
    for oferta in ofertas:
        tarifa = next((item for item in oferta.tarifas.all() if item.activo), None)
        if tarifa is None:
            continue
        resultado.append({
            "id": oferta.pk, "ciclo": {"id": oferta.ciclo_escolar_id, "anio": oferta.ciclo_escolar.anio},
            "jornada": {"id": oferta.jornada_id, "nombre": oferta.jornada.nombre},
            "nivel": {"id": oferta.nivel_id, "nombre": oferta.nivel.nombre, "codigo": oferta.nivel.codigo, "requiere_carrera": oferta.nivel.requiere_carrera},
            "carrera": {"id": oferta.carrera_id, "nombre": oferta.carrera.nombre} if oferta.carrera_id else None,
            "grado": {"id": oferta.grado_id, "nombre": oferta.grado.nombre, "codigo": oferta.grado.codigo},
            "tarifa": {"inscripcion": format(tarifa.inscripcion, ".2f"), "mensualidad": format(tarifa.mensualidad, ".2f"), "moneda": tarifa.moneda},
            "requiere_procedencia": requiere_procedencia(oferta),
        })
    return resultado


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_http_methods(("GET",))
def listado(request):
    parametros = request.GET.copy()
    if "ciclo_escolar" not in parametros:
        ciclo = ofertas_disponibles().values_list("ciclo_escolar_id", flat=True).first()
        if ciclo:
            parametros["ciclo_escolar"] = str(ciclo)
    filtros = FiltrosInscripcionForm(parametros)
    registros = Inscripcion.objects.select_related("estudiante", "ciclo_escolar", "oferta__jornada", "oferta__nivel", "oferta__carrera", "oferta__grado")
    if filtros.is_valid():
        datos = filtros.cleaned_data
        registros = _search(registros, datos.get("q", ""), "estudiante__")
        for campo in ("ciclo_escolar", "jornada", "nivel", "carrera", "grado"):
            if datos.get(campo):
                lookup = campo if campo == "ciclo_escolar" else f"oferta__{campo}"
                registros = registros.filter(**{lookup: datos[campo]})
        if datos.get("estado"):
            registros = registros.filter(estado=datos["estado"])
    else:
        registros = registros.none()
    cuentas = {item["estado"]: item["total"] for item in registros.order_by().values("estado").annotate(total=Count("pk"))}
    page_obj = Paginator(registros, 25).get_page(request.GET.get("page"))
    calendario_ciclo_id = None
    if puede_configurar(request.user):
        calendario_ciclo_id = CicloEscolar.objects.filter(anio=SCHOOL_YEAR).values_list("pk", flat=True).first()
    return render(request, "inscripciones/listado.html", _context(
        request, page_obj=page_obj, filtros=filtros, total_registros=page_obj.paginator.count,
        calendario_ciclo_id=calendario_ciclo_id,
        conteos={"retirados": cuentas.get(Inscripcion.Estado.RETIRADO, 0), "preinscritos": cuentas.get(Inscripcion.Estado.PREINSCRITO, 0), "inscritos": cuentas.get(Inscripcion.Estado.INSCRITO, 0)},
        pagination_query=_pagination_query(request),
    ))


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_http_methods(("GET",))
def buscar_estudiantes(request):
    query = request.GET.get("q", "").strip()[:150]
    estudiantes = _search(Estudiante.objects.order_by("apellidos", "nombres", "pk"), query) if query else Estudiante.objects.none()
    page_obj = Paginator(estudiantes, 25).get_page(request.GET.get("page"))
    return render(request, "inscripciones/buscar_estudiantes.html", _context(request, page_obj=page_obj, q=query, pagination_query=_pagination_query(request)))


def _registro_pago_redirect(request, registro, pago, creada, credenciales=None):
    if creada and credenciales and any(fila and fila.get("clave") for fila in credenciales.values()):
        from apps.pagos.recepcion_models import RecepcionInscripcion
        from apps.pagos.recepcion_presentacion import conceptos_mensuales, direccion_sistema
        from .convenios import puede_consultar_convenio

        # Este POST es la única entrega de los secretos. El comprobante GET y las
        # copias institucionales nunca contienen contraseñas recuperables.
        recibo = RecepcionInscripcion.objects.get(pago_inscripcion=pago)
        response = render(request, "usuarios/entrega_inicial.html", _context(request,
            inscripcion=registro, pago=pago, recibo=recibo,
            conceptos_mensuales=conceptos_mensuales(recibo.detalle), credenciales=credenciales,
            direccion_sistema=direccion_sistema(request),
            puede_imprimir_convenio=registro.ciclo_escolar.anio == 2027 and puede_consultar_convenio(request.user)))
        response["Cache-Control"] = "private, no-store, max-age=0"
        response["Pragma"] = "no-cache"
        return response
    messages.success(request, "Inscripción y pago registrados correctamente." if creada else "Esta operación ya fue registrada; no se creó un duplicado.")
    if puede_consultar_pagos(request.user):
        return redirect("pagos:recepcion_integrada", identificador=pago.identificador)
    if has_institutional_permission(request.user, "usuarios.consultar_inscripciones"):
        return redirect("inscripciones:ficha", pk=registro.pk)
    return redirect("inscripciones:nueva")


@institutional_permission_required("usuarios.registrar_preinscripciones")
@never_cache
@sensitive_post_parameters("encargado_cui", "cui")
@require_http_methods(("GET", "POST"))
def nueva(request):
    estudiante = None
    identificador = request.POST.get("estudiante_existente") if request.method == "POST" else request.GET.get("estudiante")
    if identificador:
        if not has_institutional_permission(request.user, "usuarios.consultar_inscripciones"):
            raise PermissionDenied
        try:
            identificador = uuid.UUID(str(identificador))
        except (ValueError, AttributeError, TypeError):
            return HttpResponse("El número de expediente no es válido.", status=400)
        estudiante = get_object_or_404(Estudiante, numero_expediente=identificador)
    resumen_recepcion = None
    firma_revision = ""
    token = None
    if request.method == "POST":
        token = request.POST.get("token_registro")
        valido = _token_valido(request, token)
        from apps.pagos.recepcion import revisar_recepcion, firmar_tarifas_mostradas
        from apps.pagos.recepcion_models import RecepcionInscripcion
        anterior = RecepcionInscripcion.objects.filter(pago_inscripcion__token_operacion=token,
            pago_inscripcion__recibido_por=request.user).first() if valido else None
        campos_validos = all(k in {*InscripcionPagoForm.base_fields, *PagoInicialForm.base_fields, 'csrfmiddlewaretoken'} for k in request.POST)
        campos_validos = campos_validos and all(k in ('meses_pago', 'documentos_confirmados') or len(request.POST.getlist(k)) == 1 for k in request.POST)
        if anterior and campos_validos and request.POST.get('accion_registro') == 'PAGO' and not request.POST.get('monto_pago') and request.POST.get('modalidad_pago', 'TOTAL') == 'TOTAL':
            try:
                if request.POST.get('confirmar_cobro') != 'on':
                    raise ValidationError('Confirma la recepción del efectivo.')
                registro, pago, creada = registrar_inscripcion_con_pago(actor=request.user, datos={},
                    token_registro=token, confirmado=True, revision=request.POST.get('revision_cobro',''),
                    meses=request.POST.getlist('meses_pago'), observaciones=request.POST.get('observaciones_pago',''),
                    documentos_confirmados=request.POST.getlist('documentos_confirmados'))
                return _registro_pago_redirect(request, registro, pago, creada)
            except ValidationError:
                pass
        form = InscripcionPagoForm(request.POST, request.FILES, actor=request.user, estudiante_existente=estudiante)
        form.is_valid()
        if not valido:
            form.add_error(None, 'La solicitud expiró. Abre un formulario nuevo.')
        if getattr(request, 'csa_upload_error', None):
            form.add_error(None, request.csa_upload_error)
        if form.is_valid() and form.cleaned_data['accion_registro'] != 'DOCUMENTOS':
            try:
                resumen_recepcion, firma_individual = revisar_recepcion(actor=request.user,
                    datos=form.cleaned_data, token=token, meses=form.cleaned_data['meses_pago'])
                if form.cleaned_data['accion_registro'] == 'PAGO':
                    credenciales = {}
                    registro, pago, creada = registrar_inscripcion_con_pago(actor=request.user,
                        datos=form.cleaned_data, token_registro=token, confirmado=form.cleaned_data['confirmar_cobro'],
                        revision=form.cleaned_data['revision_cobro'], meses=form.cleaned_data['meses_pago'],
                        observaciones=form.cleaned_data['observaciones_pago'],
                        documentos_confirmados=form.cleaned_data['documentos_confirmados'],
                        credenciales_salida=credenciales)
                    return _registro_pago_redirect(request, registro, pago, creada, credenciales)
                firma_revision = firma_individual
            except ValidationError as error:
                form.add_error(None, error.messages)
        if valido and not firma_revision and puede_registrar_cobro(request.user):
            firma_revision = firmar_tarifas_mostradas(actor=request.user, token=token)
    else:
        token = _emitir_token(request)
        form = InscripcionPagoForm(actor=request.user, estudiante_existente=estudiante,
            initial={'token_registro': token})
        if puede_registrar_cobro(request.user):
            from apps.pagos.recepcion import firmar_tarifas_mostradas
            firma_revision = firmar_tarifas_mostradas(actor=request.user, token=token)
    if form.is_bound:
        form.marcar_errores()
    nacimiento = form.cleaned_data.get("fecha_nacimiento") if form.is_bound else None
    oferta_seleccionada = form.cleaned_data.get("oferta") if form.is_bound else None
    from .ingreso import es_prekinder, permite_primer_ingreso
    saldo_pago_resultante = None
    documentacion_previa = []
    if oferta_seleccionada:
        from .documentacion_previa import requisitos_previos
        documentacion_previa = requisitos_previos(oferta_seleccionada, {
            **form.cleaned_data, 'traslado': form.cleaned_data.get('es_traslado') or form.cleaned_data.get('verificacion_traslado'),
            'codigo_disponible': bool(estudiante.codigo_personal if estudiante else form.cleaned_data.get('codigo_personal'))})
        costo = oferta_seleccionada.tarifa_vigente.inscripcion
        saldo_pago_resultante = costo - (form.cleaned_data.get("monto_pago") or 0) if form.cleaned_data.get("modalidad_pago") == "PARCIAL" else costo - costo
    return render(request, "inscripciones/nueva.html", _context(
        request, **contexto_operativo_cobros(request.user), **_aviso_caja_registro(request.user),
        resumen_recepcion=resumen_recepcion, firma_revision=firma_revision, puede_cobrar_meses=form.puede_cobrar_meses,
        documentacion_previa=documentacion_previa,
        documentos_seleccionados=form.cleaned_data.get('documentos_confirmados', []) if form.is_bound else [],
        errores_documentos=form.errors.get('documentos_confirmados'),
        puede_confirmar_documentos=puede_registrar_documentacion(request.user),
        puede_configurar_calendario=puede_configurar(request.user),
        puede_solicitar_beca=puede_solicitar_beca(request.user),
        calendarios=CicloEscolar.objects.filter(activo=True),
        form=form, estudiante_existente=estudiante, relacion_principal=_principal(estudiante),
        puede_reutilizar_encargados=not estudiante and puede_reutilizar_encargados(request.user),
        fotografia_recibida=bool(request.FILES),
        posibles_duplicados=form.posibles_duplicados, ofertas_data=_ofertas_json(), local_today=timezone.localdate().isoformat(),
        edad_calculada=estudiante.edad if estudiante else edad_en_fecha(nacimiento),
        oferta_seleccionada=oferta_seleccionada, saldo_pago_resultante=saldo_pago_resultante,
        mostrar_primer_ingreso=permite_primer_ingreso(oferta_seleccionada),
        ocultar_origen=es_prekinder(oferta_seleccionada),
    ))


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_http_methods(("GET",))
def ficha(request, pk):
    registro = get_object_or_404(Inscripcion.objects.select_related("estudiante", "ciclo_escolar", "oferta__jornada", "oferta__nivel", "oferta__carrera", "oferta__grado", "registrado_por", "tarifa"), pk=pk)
    from apps.documentacion.policy import puede_consultar_documentacion
    from apps.documentacion.services import resumen_documentacion
    documentos = resumen_documentacion(actor=request.user, inscripcion=registro) if puede_consultar_documentacion(request.user) else None
    from .retiros import puede_retirar
    from .convenios import puede_consultar_convenio
    from apps.estudiantes.models import FamiliaEstudiante
    from apps.usuarios.models import CuentaEstudiante, CuentaEncargado
    puede_ver_pagos = puede_consultar_pagos(request.user)
    resumen = resumen_inscripcion(registro) if puede_ver_pagos else None
    return render(request, "inscripciones/ficha.html", _context(
        request, **contexto_operativo_cobros(request.user), inscripcion=registro, estudiante=registro.estudiante,
        fotografia_disponible=registro.estudiante.fotografia_disponible,
        puede_actualizar_fotografia=es_autoridad(request.user),
        resumen_documentos=documentos,
        puede_retirar=registro.estado == "INSCRITO" and puede_retirar(request.user),
        puede_consultar_convenio=registro.ciclo_escolar.anio == 2027 and puede_consultar_convenio(request.user),
        relacion_principal=_principal(registro.estudiante),
        cuenta_estudiante=CuentaEstudiante.objects.select_related("usuario").filter(estudiante=registro.estudiante).first(),
        cuenta_encargado=CuentaEncargado.objects.select_related("usuario").filter(encargado=registro.estudiante.encargado_principal.encargado).first() if registro.estudiante.encargado_principal else None,
        familia_ciclo=FamiliaEstudiante.objects.filter(estudiante=registro.estudiante,
            ciclo=registro.ciclo_escolar).select_related("familia").first(),
        puede_vincular_familia=has_institutional_permission(request.user,
            "usuarios.autorizar_correcciones_inscripcion"),
        puede_solicitar_correccion=puede_solicitar(request.user),
        puede_consultar_correcciones=has_institutional_permission(request.user, "usuarios.consultar_inscripciones"),
        puede_consultar_pagos=puede_ver_pagos, resumen_pagos=resumen,
        pagos_recientes=preparar_pagos(request.user, PagoInscripcion.objects.filter(inscripcion=registro).select_related("reversion").order_by("-fecha_confirmacion", "-pk")[:10]) if puede_ver_pagos else (),
        **contexto_mensualidades(request.user, registro),
        **contexto_becas(request.user, registro),
    ))


def _aviso_caja_registro(actor):
    from apps.pagos.caja_models import JornadaCaja
    from apps.pagos.caja_policy import puede_abrir_caja, puede_consultar_caja
    jornada = JornadaCaja.objects.filter(caja_id=1, estado__in=("ABIERTA", "EN_ARQUEO")).select_related("caja").first()
    mensaje = ""
    if jornada and jornada.estado == "EN_ARQUEO":
        mensaje = "Caja General en arqueo. Debe finalizarse esa jornada antes de abrir otra y registrar pagos."
    elif jornada and jornada.fecha_operativa != timezone.localdate():
        mensaje = "Caja General tiene una jornada de fecha anterior. Debe finalizarse y abrir una jornada vigente para registrar pagos."
    elif not jornada or not jornada.caja.activa:
        mensaje = "Caja General cerrada. Para registrar un pago de inscripción, primero debes abrir una jornada de caja."
    return {"aviso_caja_registro": mensaje, "registro_puede_ver_caja": puede_consultar_caja(actor),
            "registro_puede_abrir_caja": not jornada and puede_abrir_caja(actor)}


@institutional_permission_required("usuarios.registrar_preinscripciones")
@never_cache
@require_http_methods(("GET",))
def buscar_encargados(request):
    from .encargados import CAMPOS, autorizar_encargados, encargados_disponibles, seleccion_encargado
    from apps.estudiantes.models import FamiliaEncargado
    autorizar_encargados(request.user)
    if any(k not in {"q", "page", "token_registro"} or len(request.GET.getlist(k)) != 1 for k in request.GET):
        return JsonResponse({"error": "Parámetros no válidos."}, status=400)
    token = request.GET.get("token_registro")
    if not _token_valido(request, token):
        return JsonResponse({"error": "El formulario expiró. Abre un nuevo formulario."}, status=400)
    query = request.GET.get("q", "").strip()
    try:
        page = int(request.GET.get("page", "1"))
        if len(query) < 3 or len(query) > 100 or not 1 <= page <= 100:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Escribe entre 3 y 100 caracteres y una página válida."}, status=400)
    contactos = encargados_disponibles()
    from django.db.models.functions import Lower, Replace
    from django.db.models import F, Value
    import unicodedata
    nombre = F('nombre_completo')
    for caracter, reemplazo in zip('ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNaeiouun'):
        nombre = Replace(nombre, Value(caracter), Value(reemplazo))
    contactos = contactos.alias(nombre_busqueda=Lower(nombre))
    for palabra in query.split():
        normalizada = ''.join(c for c in unicodedata.normalize('NFD', palabra.lower()) if not unicodedata.combining(c))
        contactos = contactos.filter(Q(nombre_busqueda__contains=normalizada) | Q(telefono__icontains=palabra) | Q(telefono_alternativo__icontains=palabra))
    filas = list(contactos.order_by("nombre_completo", "pk")[(page-1)*10:page*10+1])
    familias = FamiliaEncargado.objects.filter(encargado_id__in=[e.pk for e in filas[:10]]).select_related("familia").prefetch_related("familia__estudiantes__estudiante").order_by("familia_id")
    por_encargado = {}
    for vinculo in familias:
        integrantes = [m.estudiante.nombre_completo for m in vinculo.familia.estudiantes.all()][:3]
        nombre = (", ".join(integrantes) + " · " if integrantes else "") + str(vinculo.familia)
        por_encargado.setdefault(vinculo.encargado_id, []).append({"id": vinculo.familia_id, "nombre": nombre})
    return JsonResponse({"resultados": [{**{c: getattr(e, c) for c in CAMPOS}, "referencia": e.pk,
                         "cui_registrado": bool(e.cui),
                         "familias": por_encargado.get(e.pk, []),
                         "seleccion": seleccion_encargado(request.user, e, token)} for e in filas[:10]],
                         "siguiente": len(filas) > 10, "pagina": page})
