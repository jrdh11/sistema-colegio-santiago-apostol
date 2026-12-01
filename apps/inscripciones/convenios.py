"""Emisión y consulta privada del convenio firmado por datos de matrícula."""

import hashlib
import json
import re

from django import forms
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from apps.academico.horarios import horario_vigente
from apps.academico.models import CicloEscolar
from apps.core.permissions import has_institutional_permission, institutional_permission_required
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.estudiantes.models import Encargado
from apps.estudiantes.nomenclatura import nombre_documento_estudiante
from apps.pagos.models import PagoInscripcion
from .convenios_documento import convertir_pdf, preparar_docx, validar_importes_modelo
from .models import ConvenioEscolar, Inscripcion


def puede_consultar_convenio(actor):
    return bool(has_institutional_permission(actor, "usuarios.consultar_inscripciones")
                and actor.groups.filter(name__in=(DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT)).exists())


class CUIForm(forms.Form):
    cui = forms.RegexField(r"[0-9]{13}\Z", label="CUI verificado del encargado",
                           error_messages={"invalid": "Introduce los trece dígitos del CUI."},
                           widget=forms.TextInput(attrs={"inputmode": "numeric", "maxlength": 13}))


def registrar_cui_existente(*, actor, encargado_id, cui):
    if not re.fullmatch(r"[0-9]{13}", cui or ""):
        raise ValidationError("Introduce un CUI verificado de trece dígitos.")
    try:
        with transaction.atomic():
            usuario = get_user_model().objects.get(pk=actor.pk)
            if not has_institutional_permission(usuario, "usuarios.autorizar_correcciones_inscripcion"):
                raise PermissionDenied
            encargado = Encargado.objects.select_for_update().get(pk=encargado_id)
            if encargado.cui:
                if encargado.cui != cui:
                    raise ValidationError("El encargado ya tiene un CUI; cualquier corrección requiere el procedimiento institucional.")
                return encargado
            if Encargado.objects.filter(cui=cui).exclude(pk=encargado.pk).exists():
                raise ValidationError("El CUI ya pertenece a otra identidad; revisa la vinculación antes de continuar.")
            if Encargado.objects.filter(pk=encargado.pk, cui__isnull=True).update(cui=cui) != 1:
                raise ValidationError("El encargado cambió; vuelve a consultar su ficha.")
            LogEntry.objects.create(user=usuario, content_type=ContentType.objects.get_for_model(Encargado),
                object_id=str(encargado.pk), object_repr=encargado.nombre_completo[:200], action_flag=CHANGE,
                change_message=json.dumps({"operacion": "cui_encargado_confirmado", "dato": "CUI registrado sin publicar su valor"}))
            encargado.cui = cui
            return encargado
    except IntegrityError as error:
        raise ValidationError("El CUI ya pertenece a otra identidad; revisa la vinculación.") from error


@institutional_permission_required("usuarios.autorizar_correcciones_inscripcion")
@never_cache
@sensitive_post_parameters("cui")
@require_http_methods(("GET", "POST"))
def completar_cui(request, pk):
    inscripcion = get_object_or_404(Inscripcion.objects.select_related("estudiante"), pk=pk)
    relacion = inscripcion.estudiante.encargados.select_related("encargado").filter(principal=True).first()
    if not relacion:
        raise Http404("La matrícula no tiene encargado principal verificado.")
    if relacion.encargado.cui:
        return redirect("inscripciones:convenio", pk=pk)
    form = CUIForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            registrar_cui_existente(actor=request.user, encargado_id=relacion.encargado_id,
                                   cui=form.cleaned_data["cui"])
        except ValidationError as error:
            form.add_error("cui", error)
        else:
            return redirect("inscripciones:convenio", pk=pk)
    return render(request, "inscripciones/convenio_cui.html", {"inscripcion": inscripcion,
        "encargado": relacion.encargado, "form": form})


def _datos(inscripcion):
    if inscripcion.ciclo_escolar.anio != 2027 or inscripcion.estado != Inscripcion.Estado.INSCRITO:
        raise ValidationError("Solo una matrícula inscrita de 2027 puede generar un convenio nuevo.")
    if not PagoInscripcion.objects.filter(inscripcion=inscripcion, saldo_restante=0,
                                          reversion__isnull=True).exists():
        raise ValidationError("La matrícula no tiene un pago completo vigente.")
    relacion = inscripcion.estudiante.encargados.select_related("encargado").filter(principal=True).first()
    if not relacion or not relacion.encargado.cui:
        raise ValidationError("Confirma primero el CUI del encargado principal.")
    nivel = inscripcion.oferta.nivel
    entrada, salida = horario_vigente(inscripcion.ciclo_escolar, nivel)
    grado = inscripcion.oferta.grado.nombre
    if inscripcion.oferta.carrera_id:
        enlace = " de la carrera " if nivel.codigo == "diversificado" else " de "
        grado += f"{enlace}{inscripcion.oferta.carrera.nombre}"
    return {"encargado_id": relacion.encargado_id, "encargado_nombre": relacion.encargado.nombre_completo,
            "encargado_cui": relacion.encargado.cui, "estudiante_nombre": inscripcion.estudiante.nombre_completo,
            "grado_carrera": grado, "nivel_codigo": nivel.codigo,
            "entrada": entrada, "salida": salida, "fecha_convenio": timezone.localdate()}


def emitir_convenio(*, actor, inscripcion_id):
    usuario = get_user_model().objects.get(pk=actor.pk)
    if not puede_consultar_convenio(usuario):
        raise PermissionDenied
    anterior = ConvenioEscolar.objects.filter(inscripcion_id=inscripcion_id).first()
    if anterior:
        return anterior
    inscripcion = Inscripcion.objects.select_related("estudiante", "ciclo_escolar", "oferta__nivel",
        "oferta__grado", "oferta__carrera").get(pk=inscripcion_id)
    datos = _datos(inscripcion)
    docx, plantilla_sha = preparar_docx(nivel_codigo=datos["nivel_codigo"],
        fecha=datos["fecha_convenio"], encargado=datos["encargado_nombre"], cui=datos["encargado_cui"],
        estudiante=datos["estudiante_nombre"], grado=datos["grado_carrera"],
        horario=(datos["entrada"], datos["salida"]))
    validar_importes_modelo(docx, inscripcion=inscripcion.costo_inscripcion,
                             mensualidad=inscripcion.costo_mensualidad)
    pdf = convertir_pdf(docx)
    with transaction.atomic():
        if connection.vendor == "sqlite":
            CicloEscolar.objects.filter(pk=inscripcion.ciclo_escolar_id).update(activo=F("activo"))
        actual = Inscripcion.objects.select_for_update(of=("self",)).select_related("estudiante", "ciclo_escolar",
            "oferta__nivel", "oferta__grado", "oferta__carrera").get(pk=inscripcion_id)
        existente = ConvenioEscolar.objects.filter(inscripcion=actual).first()
        if existente:
            return existente
        Encargado.objects.select_for_update().get(pk=datos["encargado_id"])
        if _datos(actual) != datos:
            raise ValidationError("Los datos del convenio cambiaron durante la generación; vuelve a intentarlo.")
        return ConvenioEscolar.objects.create(inscripcion=actual, encargado_id=datos["encargado_id"],
            encargado_nombre=datos["encargado_nombre"], encargado_cui=datos["encargado_cui"],
            estudiante_nombre=datos["estudiante_nombre"], grado_carrera=datos["grado_carrera"],
            nivel_codigo=datos["nivel_codigo"], entrada=datos["entrada"], salida=datos["salida"],
            fecha_convenio=datos["fecha_convenio"], plantilla_sha256=plantilla_sha,
            pdf_sha256=hashlib.sha256(pdf).hexdigest(), pdf=pdf, emitido_por=usuario)


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_http_methods(("GET", "POST"))
def convenio(request, pk):
    if not puede_consultar_convenio(request.user):
        raise PermissionDenied
    inscripcion = get_object_or_404(Inscripcion.objects.select_related("estudiante", "ciclo_escolar",
        "oferta__nivel", "oferta__grado", "oferta__carrera"), pk=pk)
    emitido = ConvenioEscolar.objects.filter(inscripcion=inscripcion).first()
    error = ""
    if request.method == "POST":
        try:
            emitido = emitir_convenio(actor=request.user, inscripcion_id=pk)
        except ValidationError as exc:
            error = "; ".join(exc.messages)
        else:
            return redirect("inscripciones:convenio_pdf", identificador=emitido.identificador)
    elif not emitido:
        try:
            _datos(inscripcion)
        except ValidationError as exc:
            error = "; ".join(exc.messages)
    relacion = inscripcion.estudiante.encargados.select_related("encargado").filter(principal=True).first()
    try:
        nombre_archivo = nombre_documento_estudiante(inscripcion)
        aviso_nombre_archivo = ""
    except ValidationError as exc:
        nombre_archivo = ""
        aviso_nombre_archivo = "; ".join(exc.messages)
    return render(request, "inscripciones/convenio.html", {"inscripcion": inscripcion,
        "emitido": emitido, "error": error, "encargado": relacion.encargado if relacion else None,
        "nombre_archivo": nombre_archivo, "aviso_nombre_archivo": aviso_nombre_archivo,
        "puede_completar_cui": has_institutional_permission(request.user, "usuarios.autorizar_correcciones_inscripcion")})


@institutional_permission_required("usuarios.consultar_inscripciones")
@never_cache
@require_http_methods(("GET",))
def convenio_pdf(request, identificador):
    if not puede_consultar_convenio(request.user):
        raise PermissionDenied
    documento = get_object_or_404(ConvenioEscolar.objects.select_related(
        "inscripcion__estudiante", "inscripcion__oferta__nivel", "inscripcion__oferta__grado",
        "inscripcion__oferta__carrera"), identificador=identificador)
    try:
        nombre_archivo = nombre_documento_estudiante(documento.inscripcion)
    except ValidationError:
        # El PDF histórico sigue accesible aunque falten campos para renombrarlo.
        nombre_archivo = f"CSA-convenio-{documento.identificador}"
    respuesta = HttpResponse(bytes(documento.pdf), content_type="application/pdf")
    respuesta["Content-Disposition"] = f'inline; filename="{nombre_archivo}.pdf"'
    respuesta["Cache-Control"] = "private, no-store, max-age=0"
    respuesta["X-Content-Type-Options"] = "nosniff"
    return respuesta
