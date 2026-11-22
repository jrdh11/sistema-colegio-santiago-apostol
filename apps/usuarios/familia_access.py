"""El contexto familiar restringe rutas en servidor; la sesión nunca asigna permisos."""

from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.core.permissions import active_login_required, has_institutional_permission
from apps.core.constants import SCHOOL_YEAR
from apps.core.role_catalog import TEACHER
from apps.estudiantes.models import EstudianteEncargado
from apps.inscripciones.models import Inscripcion
from apps.pagos.models import PagoInscripcion

from .models import CuentaEncargado, CuentaEstudiante


def tipo_contexto(request):
    usuario = request.user
    if not usuario.is_authenticated:
        return None
    if CuentaEstudiante.objects.filter(usuario=usuario).exists():
        return "ESTUDIANTE"
    if CuentaEncargado.objects.filter(usuario=usuario).exists():
        if usuario.groups.filter(name=TEACHER).exists():
            return "FAMILIA" if request.session.get("csa_contexto_acceso") == "FAMILIA" else "DOCENTE"
        return "FAMILIA"
    return None


def estudiantes_autorizados(usuario):
    perfil = CuentaEncargado.objects.filter(usuario=usuario).first()
    if perfil is None:
        return EstudianteEncargado.objects.none()
    return EstudianteEncargado.objects.filter(encargado=perfil.encargado).select_related("estudiante")


def inscripciones_vigentes(estudiantes):
    """Solo matrículas formales con pago vigente del ciclo institucional configurado."""
    ids = [estudiante.pk for estudiante in estudiantes]
    if not ids:
        return {}
    pago_vigente = PagoInscripcion.objects.filter(
        inscripcion_id=OuterRef("pk"), estado="CONFIRMADO", reversion__isnull=True,
    )
    registros = Inscripcion.objects.filter(
        estudiante_id__in=ids, ciclo_escolar__anio=SCHOOL_YEAR, estado=Inscripcion.Estado.INSCRITO,
    ).annotate(_pago_vigente=Exists(pago_vigente)).filter(_pago_vigente=True).select_related(
        "oferta__grado", "oferta__nivel", "oferta__jornada", "oferta__carrera", "ciclo_escolar",
    )
    return {registro.estudiante_id: registro for registro in registros}


@active_login_required
@never_cache
@require_POST
def cambiar_contexto(request):
    if not CuentaEncargado.objects.filter(usuario=request.user).exists() or not request.user.groups.filter(name=TEACHER).exists():
        raise PermissionDenied
    elegido = request.POST.get("contexto")
    if elegido not in {"DOCENTE", "FAMILIA"} or set(request.POST) - {"csrfmiddlewaretoken", "contexto"}:
        raise PermissionDenied
    request.session["csa_contexto_acceso"] = elegido
    return redirect("core:dashboard")


@active_login_required
@never_cache
@require_GET
def detalle_familiar(request, expediente):
    contexto = tipo_contexto(request)
    if contexto == "ESTUDIANTE":
        perfil = CuentaEstudiante.objects.filter(usuario=request.user, estudiante__numero_expediente=expediente).select_related("estudiante").first()
        estudiante = perfil.estudiante if perfil else None
    elif contexto == "FAMILIA":
        vinculo = estudiantes_autorizados(request.user).filter(estudiante__numero_expediente=expediente).first()
        estudiante = vinculo.estudiante if vinculo else None
    else:
        raise PermissionDenied
    if estudiante is None:
        raise PermissionDenied
    return render(request, "usuarios/expediente_familiar.html", {
        "estudiante": estudiante, "contexto": contexto,
        "inscripcion": inscripciones_vigentes([estudiante]).get(estudiante.pk),
        "ciclo_configurado": SCHOOL_YEAR,
    })
