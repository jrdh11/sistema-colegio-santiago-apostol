"""Inicializa permisos y grupos sin crear cuentas ni asignar usuarios."""

from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, connections, transaction

from apps.core.role_catalog import validate_catalog
from apps.core.role_setup import apply_role_plan, build_role_plan


class Command(BaseCommand):
    help = "Configura los cuatro roles institucionales; --dry-run muestra los cambios sin escribir."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Consulta el plan sin modificar la base.")
        parser.add_argument("--database", default=DEFAULT_DB_ALIAS, help="Alias de base de datos, por defecto default.")

    def handle(self, *args, **options):
        database = options["database"]
        if database not in connections:
            raise CommandError("El alias de base de datos indicado no existe.")
        try:
            validate_catalog()
        except ValueError as error:
            raise CommandError(str(error)) from error
        if options["dry_run"]:
            plan = build_role_plan(database)
        else:
            with transaction.atomic(using=database):
                plan = build_role_plan(database)
                apply_role_plan(plan, database)
        if options["verbosity"] == 0:
            return
        self.stdout.write("Simulación (--dry-run):" if options["dry_run"] else "Configuración aplicada:")
        for change in plan["permissions"]:
            action = "Crear" if change["create"] else "Actualizar nombre de"
            self.stdout.write(f"  {action} permiso usuarios.{change['codename']}")
        changed = bool(plan["permissions"])
        for change in plan["groups"]:
            changed |= bool(change["create"] or change["add"] or change["remove"])
            action = "Crear" if change["create"] else "Revisar"
            self.stdout.write(f"  {action} grupo {change['role']}")
            for code in change["add"]:
                self.stdout.write(f"    Añadir: usuarios.{code}")
            for code in change["remove"]:
                self.stdout.write(f"    Retirar de este grupo: usuarios.{code}")
            if change["preserved"]:
                self.stdout.write(f"    Permisos ajenos al catálogo conservados: {change['preserved']}")
        if not changed:
            self.stdout.write("Sin cambios pendientes.")
        if options["dry_run"]:
            self.stdout.write("No se ha escrito en la base de datos.")
        self.stdout.write("No se asignan usuarios ni se cambian is_staff, is_superuser o contraseñas.")
