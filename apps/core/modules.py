"""Catálogo del dashboard; habilitar un módulo requiere ruta y permiso reales."""

from dataclasses import dataclass

from .constants import SCHOOL_YEAR
from .role_catalog import PERMISSIONS


@dataclass(frozen=True)
class Module:
    key: str
    title: str
    description: str
    icon: str
    tone: str
    status: str = "Próximamente"
    enabled: bool = False
    permission: str | None = None
    url_name: str | None = None


DASHBOARD_MODULES = (
    Module(
        key="inscripciones",
        title="Inscripciones",
        description="El inicio de una nueva etapa escolar.",
        icon="enrollment",
        tone="teal",
        status=f"Disponible — Inscripciones {SCHOOL_YEAR}",
        enabled=True,
        url_name="inscripciones:listado",
        permission=PERMISSIONS["consultar_inscripciones"].identifier,
    ),
    Module(
        key="calendario",
        title="Calendario de Actividades",
        description="Fechas y eventos de la comunidad educativa.",
        icon="calendar",
        tone="blue",
    ),
    Module(
        key="horario",
        title="Horarios",
        description="Organización de la jornada escolar.",
        icon="clock",
        tone="violet",
    ),
    Module(
        key="calificaciones",
        title="Registro de Calificaciones",
        description="Evaluaciones y seguimiento académico.",
        icon="book",
        tone="amber",
    ),
    Module(
        key="pagos",
        title="Pagos",
        description="Gestión de los pagos escolares.",
        icon="wallet",
        tone="blue",
        permission=PERMISSIONS["consultar_pagos"].identifier,
    ),
    Module(
        key="estado-cuenta",
        title="Estado de Cuenta",
        description="Consulta de movimientos y saldos.",
        icon="receipt",
        tone="teal",
        permission=PERMISSIONS["consultar_pagos"].identifier,
    ),
    Module(
        key="notas",
        title="Notas",
        description="Comunicaciones y notas institucionales.",
        icon="file",
        tone="rose",
    ),
    Module(
        key="noticias",
        title="Noticias",
        description="Novedades de nuestra comunidad.",
        icon="news",
        tone="violet",
    ),
)
