"""Seguimiento documental físico, independiente de matrícula y finanzas."""

from django.apps import AppConfig


class DocumentacionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.documentacion"
    verbose_name = "Documentación estudiantil"
