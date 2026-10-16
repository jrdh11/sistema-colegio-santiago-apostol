"""Carga explícita, conservadora e idempotente del catálogo documental 2027."""

import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, OperationalError, connection, models, transaction
from django.db.models import F

from apps.documentacion.catalogo_2027 import DOCUMENTOS_2027
from apps.documentacion.inicial_2027 import construir_plan, seleccionar_autoridad
from apps.documentacion.models import TipoDocumento
from apps.documentacion.services import crear_tipo_documento, configurar_requisito


NAMESPACE = uuid.UUID("f2120c22-c036-45c0-92e8-5ec2e975a270")
NAMESPACE_DIPLOMA = uuid.UUID("548b5a52-8f95-41c8-9d29-a53b488476b8")


class Command(BaseCommand):
    help = "Configura seis documentos y diez reglas para completar posteriormente el expediente 2027, sin alterar listas históricas."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Consulta el plan exclusivamente con lecturas.")
        parser.add_argument("--actor-id", type=int, help="Dirección responsable; se selecciona automáticamente solo si hay una cuenta elegible.")
        parser.add_argument("--actualizar-diploma", action="store_true", help="Sustituye exclusivamente las tres reglas iniciales del diploma mediante nuevas versiones auditadas.")

    def handle(self, *args, **options):
        plan = construir_plan(actualizar_diploma=options["actualizar_diploma"])
        cambios = plan["crear_tipos"] + plan["crear_reglas"] + len(plan["versionar"])
        if cambios or options["actor_id"] is not None:
            seleccionar_autoridad(options["actor_id"])
        if not options["dry_run"] and cambios:
            try:
                with transaction.atomic():
                    if connection.vendor == "sqlite":
                        # Bloquea al escritor antes de repetir la comparación.
                        models.QuerySet(model=TipoDocumento).filter(pk__isnull=True).update(activo=F("activo"))
                    actor = seleccionar_autoridad(options["actor_id"], bloquear=True)
                    list(TipoDocumento.objects.select_for_update().filter(
                        codigo__in=[item["codigo"] for item in DOCUMENTOS_2027],
                    ).order_by("pk"))
                    plan = construir_plan(actualizar_diploma=options["actualizar_diploma"])
                    tipos = {}
                    for fila in plan["tipos"]:
                        codigo = fila["datos"]["codigo"]
                        tipo = fila["existente"]
                        if tipo is None:
                            tipo, _ = crear_tipo_documento(
                                actor=actor, datos=fila["datos"],
                                token_operacion=uuid.uuid5(NAMESPACE, f"tipo:{codigo}"),
                            )
                        tipos[codigo] = tipo
                    for numero, fila in enumerate(plan["reglas"], start=1):
                        if fila["existente"] is None and not fila.get("versionar"):
                            configurar_requisito(
                                actor=actor, datos={**fila["datos"], "tipo_documento": tipos[fila["codigo_tipo"]]},
                                token_operacion=uuid.uuid5(
                                    NAMESPACE_DIPLOMA if fila["codigo_tipo"] == "diploma-nivel-anterior" else NAMESPACE,
                                    f"regla:2027:{numero}:{fila['codigo_tipo']}",
                                ),
                                motivo="Configuración declarativa documental 2027 conforme a CSA-06.1.2, autorizada y sujeta a revisión institucional.",
                            )
                    for fila in plan["versionar"]:
                        anterior = fila["anterior"]
                        configurar_requisito(
                            actor=actor, requisito=anterior,
                            datos={**fila["datos"], "tipo_documento": tipos["diploma-nivel-anterior"]},
                            token_operacion=uuid.uuid5(NAMESPACE_DIPLOMA, f"sustituir:{anterior.identificador}"),
                            motivo="CSA-06.1.2: diploma según procedencia del año anterior; entrega documental posterior sin bloquear inscripción ni pagos.",
                        )
                    final = construir_plan()
                    if final["crear_tipos"] or final["crear_reglas"]:
                        raise CommandError("La configuración no pudo verificarse por completo. Se revirtió la carga.")
            except (ValidationError, PermissionDenied, IntegrityError, OperationalError) as error:
                raise CommandError("No se pudo confirmar la configuración documental. No se conservaron cambios parciales; revisa permisos, conflictos o una operación concurrente.") from error
        if options["verbosity"] == 0:
            return
        self.stdout.write("Simulación (--dry-run):" if options["dry_run"] else "Configuración documental 2027 verificada:")
        self.stdout.write("  Ciclo 2027 y 23 ofertas disponibles comprobados.")
        if options["dry_run"]:
            self.stdout.write(f"  Tipos por crear: {plan['crear_tipos']}; reglas por crear: {plan['crear_reglas']}.")
        else:
            self.stdout.write(f"  Tipos creados: {plan['crear_tipos']}; reglas creadas: {plan['crear_reglas']}.")
        self.stdout.write(f"  Versiones del diploma {'por crear' if options['dry_run'] else 'creadas'}: {len(plan['versionar'])}.")
        self.stdout.write("  Catálogo gestionado: seis documentos, diez reglas vigentes; diploma solo si no estudió aquí el año anterior.")
        self.stdout.write("  La entrega documental puede ser posterior; los pendientes no bloquean inscripción ni pagos.")
        if not cambios:
            self.stdout.write("Sin cambios pendientes.")
        if options["dry_run"]:
            self.stdout.write("No se ha escrito en la base de datos.")
        else:
            self.stdout.write("No se modificaron cuentas, permisos, listas históricas, inscripciones, pagos ni caja.")
