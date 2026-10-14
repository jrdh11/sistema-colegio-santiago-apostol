"""Inicializa solo el catálogo oficial; nunca sustituye tarifas existentes."""

from collections import Counter

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from ...configuracion import MODELOS, aplicar_configuracion, construir_plan, exigir_sin_conflictos


class Command(BaseCommand):
    help = "Configura catálogos y 23 ofertas/tarifas oficiales de 2027 sin sobrescribir datos."
    requires_migrations_checks = True

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Consulta el plan sin efectuar escrituras.")

    def handle(self, *args, **options):
        plan = construir_plan()
        exigir_sin_conflictos(plan)
        cantidades = Counter(grupo for grupo, _ in plan.crear)
        self.stdout.write("Simulación de oferta 2027: sin escrituras." if options["dry_run"] else "Plan de carga oficial 2027:")
        for grupo, modelo in MODELOS.items():
            self.stdout.write(f"{modelo.__name__}: crear {cantidades[grupo]}")
        if options["dry_run"]:
            return
        try:
            aplicado = aplicar_configuracion()
        except (ValidationError, IntegrityError) as error:
            raise CommandError("La carga se revirtió por un conflicto de integridad. Revisa los catálogos.") from error
        if aplicado.crear:
            self.stdout.write(self.style.SUCCESS(f"Configuración completada: {len(aplicado.crear)} registros nuevos."))
        else:
            self.stdout.write(self.style.SUCCESS("Sin cambios pendientes."))
