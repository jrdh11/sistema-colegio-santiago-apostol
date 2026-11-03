"""Navegación compartida; la visibilidad refleja comprobaciones del servidor."""

from dataclasses import asdict

from django.urls import reverse

from .constants import SCHOOL_YEAR
from .modules import DASHBOARD_MODULES
from .permissions import can_access_module, has_institutional_permission, is_active_authenticated
from apps.usuarios.personal_policy import puede_administrar_personal
from apps.correcciones.models import Notificacion
from apps.correcciones.policy import es_autoridad, puede_solicitar
from apps.pagos.mensual_models import NotificacionMensualidad
from apps.pagos.mensual_policy import puede_autorizar_parcialidad
from apps.pagos.policy import puede_solicitar_parcialidad
from apps.pagos.anulacion_models import NotificacionAnulacion
from apps.pagos.anulacion_policy import puede_autorizar_anulacion, puede_solicitar_anulacion
from apps.pagos.caja_policy import puede_consultar_caja
from apps.documentacion.policy import puede_configurar_requisitos, puede_consultar_documentacion


def dashboard_context(request):
    from apps.inscripciones.reportes import puede_consultar_reportes
    from apps.pagos.reportes_financieros import puede_ver_reportes_financieros
    from apps.pagos.evento_policy import consultar as consultar_eventos
    modules = []
    for module in DASHBOARD_MODULES:
        accessible = can_access_module(request.user, module)
        modules.append({
            **asdict(module), "accessible": accessible,
            "url": reverse(module.url_name) if accessible else None,
        })
    return {
        "puede_ver_eventos": consultar_eventos(request.user), "modules": modules, "school_year": SCHOOL_YEAR,
        "puede_ver_reportes_inscripciones": puede_consultar_reportes(request.user),
        "puede_ver_reportes_financieros": puede_ver_reportes_financieros(request.user),
        "puede_administrar_usuarios": puede_administrar_personal(request.user, "consultar"),
        "puede_ver_bandeja_correcciones": bool(
            has_institutional_permission(request.user, "usuarios.consultar_inscripciones")
            and (puede_solicitar(request.user) or es_autoridad(request.user))
        ),
        "puede_ver_parcialidades": bool(
            puede_autorizar_parcialidad(request.user) or puede_solicitar_parcialidad(request.user)
        ),
        "puede_ver_anulaciones": bool(
            puede_autorizar_anulacion(request.user) or puede_solicitar_anulacion(request.user)
        ),
        "puede_ver_caja": puede_consultar_caja(request.user),
        "puede_consultar_documentacion": puede_consultar_documentacion(request.user),
        "puede_configurar_documentacion": puede_configurar_requisitos(request.user),
        "notificaciones_no_leidas": Notificacion.objects.filter(
            destinatario=request.user, leida=False,
        ).count() + NotificacionMensualidad.objects.filter(
            destinatario=request.user, leida=False,
        ).count() + NotificacionAnulacion.objects.filter(
            destinatario=request.user, leida=False,
        ).count() if is_active_authenticated(request.user) else 0,
    }
