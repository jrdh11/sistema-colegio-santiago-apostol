from django.apps import AppConfig


class AcademicoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.academico'
    verbose_name = 'Catálogo académico'

    def ready(self):
        # Registra validaciones de relaciones; no carga datos ni consulta SQLite.
        from . import signals  # noqa: F401
