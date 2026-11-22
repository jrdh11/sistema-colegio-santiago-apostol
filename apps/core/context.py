"""Navegación compartida; la visibilidad refleja comprobaciones del servidor."""

from dataclasses import asdict

from django.urls import reverse

from .constants import SCHOOL_YEAR
from .modules import DASHBOARD_MODULES
from .permissions import can_access_module, has_institutional_permission, is_active_authenticated
from apps.usuarios.personal_policy import autoridad_personal, puede_administrar_personal
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION
from apps.correcciones.models import Notificacion
from apps.correcciones.policy import es_autoridad, puede_solicitar
from apps.pagos.mensual_models import NotificacionMensualidad
from apps.pagos.anulacion_models import NotificacionAnulacion
from apps.pagos.anulacion_policy import puede_autorizar_anulacion, puede_solicitar_anulacion
from apps.pagos.caja_policy import puede_consultar_caja
from apps.pagos.caja_notifications import solicitudes_cierre_notificables
from apps.documentacion.policy import puede_configurar_requisitos, puede_consultar_documentacion


def dashboard_context(request):
    from apps.inscripciones.reportes import puede_consultar_reportes
    from apps.pagos.reportes_financieros import tipos_autorizados
    from apps.pagos.evento_policy import consultar as consultar_eventos
    eventos = consultar_eventos(request.user)
    tipos_financieros = tipos_autorizados(request.user)
    finanzas = bool(tipos_financieros)
    cuenta = bool({"INSCRIPCION", "MENSUALIDAD"}.intersection(tipos_financieros)) and has_institutional_permission(request.user, "usuarios.consultar_inscripciones")
    modules = []
    for module in DASHBOARD_MODULES:
        accessible = (cuenta or eventos) if module.key == "estado-cuenta" else can_access_module(request.user, module)
        modules.append({
            **asdict(module), "accessible": accessible,
            "url": (reverse("pagos:estado_cuenta_inicio") if cuenta else reverse("pagos:eventos"))
            if module.key == "estado-cuenta" and accessible else reverse(module.url_name) if accessible else None,
        })
    inscripciones = puede_consultar_reportes(request.user)
    encargados = bool(inscripciones and request.user.groups.filter(name__in=(DIRECTION, ACADEMIC_COORDINATION)).exists())
    correcciones = bool(
        has_institutional_permission(request.user, "usuarios.consultar_inscripciones")
        and (puede_solicitar(request.user) or es_autoridad(request.user))
    )
    anulaciones = bool(
        puede_autorizar_anulacion(request.user) or puede_solicitar_anulacion(request.user)
    )
    filtros_compartidos = request.GET.__class__(mutable=True)
    for nombre in ("ciclo_escolar", "jornada", "nivel", "carrera", "grado"):
        if len(request.GET.getlist(nombre)) == 1:
            filtros_compartidos[nombre] = request.GET[nombre]
    return {
        "puede_ver_eventos": eventos, "modules": modules, "school_year": SCHOOL_YEAR,
        "puede_ver_reportes_inscripciones": inscripciones,
        "puede_ver_reportes_encargados": encargados,
        "puede_ver_reportes_financieros": finanzas,
        "puede_ver_estado_cuenta": cuenta,
        "puede_administrar_usuarios": puede_administrar_personal(request.user, "consultar"),
        "puede_ver_bandeja_correcciones": correcciones,
        "puede_ver_anulaciones": anulaciones,
        "reportes_tabs_query": filtros_compartidos.urlencode(),
        "puede_ver_caja": puede_consultar_caja(request.user),
        "puede_consultar_documentacion": puede_consultar_documentacion(request.user),
        "puede_configurar_documentacion": puede_configurar_requisitos(request.user),
        "es_direccion_institucional": autoridad_personal(request.user) == DIRECTION,
        "notificaciones_no_leidas": Notificacion.objects.filter(
            destinatario=request.user, leida=False,
        ).count() + NotificacionMensualidad.objects.filter(
            destinatario=request.user, leida=False,
        ).count() + NotificacionAnulacion.objects.filter(
            destinatario=request.user, leida=False,
        ).count() + solicitudes_cierre_notificables(request.user).count()
        if is_active_authenticated(request.user) else 0,
    }
