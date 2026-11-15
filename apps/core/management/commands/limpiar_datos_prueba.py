"""Inventario y limpieza excepcional de datos ficticios de csa_test."""

import hashlib
import json
import os
import re
import stat
import subprocess
import time
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


GRUPOS_OPERATIVOS = {
    "Estudiantes, encargados y precarga": (
        "estudiantes.Estudiante", "estudiantes.Encargado", "estudiantes.EstudianteEncargado",
        "estudiantes.Familia", "estudiantes.FamiliaEncargado", "estudiantes.FamiliaEstudiante",
        "estudiantes.ImportacionSIRE", "estudiantes.RegistroSIRE",
        "usuarios.CuentaEstudiante", "usuarios.CuentaEncargado",
        "usuarios.ConfirmacionNombreEncargado", "usuarios.ReasignacionCuentaEncargado",
    ),
    "Inscripciones y convenios": (
        "inscripciones.Inscripcion", "inscripciones.VerificacionTraslado",
        "inscripciones.RetiroInscripcion", "inscripciones.ConvenioEscolar",
        "pagos.RecepcionInscripcion",
    ),
    "Documentación y correcciones": (
        "documentacion.ListaDocumental", "documentacion.DocumentoInscripcion",
        "documentacion.HistorialDocumento", "correcciones.SolicitudCorreccion",
        "correcciones.Notificacion",
    ),
    "Cobros, becas y mora": (
        "pagos.PagoInscripcion", "pagos.Mensualidad", "pagos.PagoMensualidad",
        "pagos.SolicitudParcialMensualidad", "pagos.NotificacionMensualidad",
        "pagos.SolicitudAnulacionPago", "pagos.ReversionPago", "pagos.NotificacionAnulacion",
        "pagos.BecaEstudiante", "pagos.HistorialBeca", "pagos.ExcepcionMora", "pagos.CargoMora",
    ),
    "Cuotas extraordinarias": (
        "pagos.Evento", "pagos.SolicitudEvento", "pagos.ParticipanteEvento",
        "pagos.HistorialEvento", "pagos.PagoEvento", "pagos.AnulacionEvento",
        "pagos.ReversionEvento",
    ),
    "Jornadas y custodia de Caja": (
        "pagos.JornadaCaja", "pagos.MovimientoCaja", "pagos.ArqueoCaja",
        "pagos.DetalleDenominacionArqueo", "pagos.CorteCaja", "pagos.EvidenciaDepositoCaja",
        "pagos.SolicitudCierreCaja", "pagos.AutorizacionFondoCaja", "pagos.OperacionConteoCaja",
        "pagos.DetalleDenominacionConteo", "pagos.HistorialOperacionCaja",
        "pagos.EventoCustodiaCaja", "pagos.ConciliacionEntregaCaja",
    ),
    "Sesiones temporales": ("sessions.Session",),
}

MODELOS_CONSERVADOS = frozenset({
    "usuarios.Usuario", "usuarios.HabilitacionCaja", "usuarios.DelegacionCierreCaja",
    "usuarios.DelegacionPermisoEvento", "core.ConfiguracionInstitucional",
    "academico.CicloEscolar", "academico.Jornada", "academico.NivelEducativo",
    "academico.HorarioAcademico", "academico.CambioHorarioAcademico",
    "academico.Carrera", "academico.Grado", "academico.OfertaAcademica",
    "academico.TarifaAcademica", "academico.ActualizacionTarifaria",
    "pagos.CajaInstitucional", "pagos.ConfiguracionMora",
    "documentacion.TipoDocumento", "documentacion.RequisitoDocumental",
})

APPS_INSTITUCIONALES = frozenset({"usuarios", "core", "academico", "estudiantes", "inscripciones", "correcciones", "pagos", "documentacion"})
BASE_EXACTA = "csa_test"


def modelos_operativos():
    etiquetas = [etiqueta for grupo in GRUPOS_OPERATIVOS.values() for etiqueta in grupo]
    if len(etiquetas) != len(set(etiquetas)):
        raise CommandError("El catálogo de limpieza contiene un modelo repetido.")
    conocidos = {modelo._meta.label for modelo in apps.get_models() if modelo._meta.app_label in APPS_INSTITUCIONALES}
    objetivos_institucionales = {etiqueta for etiqueta in etiquetas if etiqueta.split(".", 1)[0] in APPS_INSTITUCIONALES}
    if conocidos != objetivos_institucionales | MODELOS_CONSERVADOS:
        raise CommandError("El catálogo de modelos cambió; revisa la limpieza antes de continuar.")
    return {etiqueta: apps.get_model(etiqueta) for etiqueta in etiquetas}


def verificar_destino():
    """Comprueba la configuración antes de abrir la conexión y el nombre real después."""
    if connection.vendor != "postgresql" or str(connection.settings_dict.get("NAME")) != BASE_EXACTA:
        raise CommandError("La limpieza solo admite PostgreSQL csa_test; se rechazó esta conexión.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        if cursor.fetchone()[0] != BASE_EXACTA:
            raise CommandError("El servidor no está conectado exactamente a csa_test.")


def _serializar(valor):
    if isinstance(valor, (bytes, memoryview)):
        return {"sha256_binario": hashlib.sha256(bytes(valor)).hexdigest()}
    return str(valor)


def _tipos_operativos(modelos):
    pares = {(modelo._meta.app_label, modelo._meta.model_name) for modelo in modelos.values()}
    return [pk for pk, app_label, nombre in ContentType.objects.values_list("pk", "app_label", "model")
            if (app_label, nombre) in pares]


def inventario(modelos):
    """La huella cubre las filas completas, sin imprimir datos personales."""
    huella = hashlib.sha256()
    cantidades = {}
    for etiqueta, modelo in modelos.items():
        huella.update((etiqueta + "\0").encode())
        cantidad = 0
        for fila in modelo._base_manager.order_by("pk").values().iterator(chunk_size=500):
            huella.update(json.dumps(fila, sort_keys=True, ensure_ascii=False, default=_serializar).encode())
            huella.update(b"\n")
            cantidad += 1
        cantidades[etiqueta] = cantidad
    tipos = _tipos_operativos(modelos)
    auditoria = LogEntry.objects.filter(content_type_id__in=tipos).order_by("pk")
    cantidad = 0
    huella.update(b"admin.LogEntry.operativos\0")
    for fila in auditoria.values().iterator(chunk_size=500):
        huella.update(json.dumps(fila, sort_keys=True, ensure_ascii=False, default=_serializar).encode())
        huella.update(b"\n")
        cantidad += 1
    cantidades["admin.LogEntry.operativos"] = cantidad
    return cantidades, huella.hexdigest(), tipos


def cantidades_conservadas():
    resultado = {etiqueta: apps.get_model(etiqueta)._base_manager.count() for etiqueta in sorted(MODELOS_CONSERVADOS)}
    if resultado["pagos.CajaInstitucional"] != 1:
        raise CommandError("Se esperaba exactamente una Caja General institucional; se detuvo la limpieza.")
    return resultado


def comprobar_dependencias(modelos):
    """Rechaza tablas ajenas que dependan de las operativas y ordena FK no diferibles."""
    tablas = {modelo._meta.db_table for modelo in modelos.values()}
    with connection.cursor() as cursor:
        existentes = set(connection.introspection.table_names(cursor))
        if not tablas <= existentes or LogEntry._meta.db_table not in existentes:
            raise CommandError("Faltan tablas operativas; comprueba primero las migraciones de csa_test.")
        cursor.execute("""
            SELECT CASE WHEN nh.nspname = current_schema() THEN hija.relname
                        ELSE nh.nspname || '.' || hija.relname END,
                   padre.relname, fk.condeferrable
              FROM pg_constraint fk
              JOIN pg_class hija ON hija.oid = fk.conrelid
              JOIN pg_class padre ON padre.oid = fk.confrelid
              JOIN pg_namespace nh ON nh.oid = hija.relnamespace
              JOIN pg_namespace np ON np.oid = padre.relnamespace
             WHERE fk.contype = 'f' AND np.nspname = current_schema()
        """)
        relaciones = cursor.fetchall()
    return ordenar_tablas(tablas, relaciones)


def ordenar_tablas(tablas, relaciones):
    for hija, padre, _ in relaciones:
        if padre in tablas and hija not in tablas:
            raise CommandError(f"La tabla conservada {hija} depende de {padre}; revisa el catálogo.")
    pendientes = set(tablas)
    orden = []
    while pendientes:
        posibles = sorted(tabla for tabla in pendientes if not any(
            hija in pendientes and padre == tabla and not diferible
            for hija, padre, diferible in relaciones
        ))
        if not posibles:
            raise CommandError("Hay dependencias no diferibles cíclicas; no se puede limpiar con seguridad.")
        orden.extend(posibles)
        pendientes.difference_update(posibles)
    return orden


def verificar_respaldo(ruta, sha256):
    if not re.fullmatch(r"[0-9a-fA-F]{64}", sha256 or ""):
        raise CommandError("Indica el SHA-256 completo del respaldo PostgreSQL.")
    archivo = Path(ruta).expanduser()
    if not archivo.is_absolute() or archivo.is_symlink() or not archivo.is_file():
        raise CommandError("El respaldo debe ser un archivo regular con ruta absoluta.")
    archivo = archivo.resolve()
    if archivo.is_relative_to(settings.BASE_DIR) or archivo.is_relative_to(settings.STATIC_ROOT) or archivo.is_relative_to(settings.MEDIA_ROOT):
        raise CommandError("El respaldo debe quedar fuera del proyecto, static y media.")
    datos = archivo.stat()
    if datos.st_uid != os.geteuid() or stat.S_IMODE(datos.st_mode) & 0o077 or datos.st_size < 1024:
        raise CommandError("El respaldo debe pertenecer al operador, ser privado (0600) y no estar vacío.")
    if not 0 <= time.time() - datos.st_mtime <= 6 * 3600:
        raise CommandError("El respaldo debe haberse creado en las últimas seis horas.")
    digest = hashlib.sha256()
    with archivo.open("rb") as entrada:
        if entrada.read(5) != b"PGDMP":
            raise CommandError("El respaldo no es un archivo PostgreSQL custom válido.")
        entrada.seek(0)
        for bloque in iter(lambda: entrada.read(1024 * 1024), b""):
            digest.update(bloque)
    if digest.hexdigest() != sha256.lower():
        raise CommandError("El SHA-256 del respaldo no coincide.")
    for argumentos in (["pg_restore", "--list", str(archivo)], ["pg_restore", "--file", os.devnull, str(archivo)]):
        try:
            resultado = subprocess.run(argumentos, capture_output=True, text=True, timeout=300, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CommandError("No se pudo comprobar el archivo con pg_restore.") from exc
        if resultado.returncode:
            raise CommandError("pg_restore no pudo leer íntegramente el respaldo.")
        if "--list" in argumentos and not any(
            linea.lstrip("; ").strip() == f"dbname: {BASE_EXACTA}" for linea in resultado.stdout.splitlines()
        ):
            raise CommandError("El respaldo no identifica a csa_test como base de origen.")


class Command(BaseCommand):
    help = "Inventario y limpieza excepcional de datos operativos ficticios solo en PostgreSQL csa_test."

    def add_arguments(self, parser):
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--dry-run", action="store_true", help="Solo inventario; no elimina nada.")
        modo.add_argument("--execute", action="store_true", help="Elimina tras verificar respaldo, huella y confirmación.")
        parser.add_argument("--confirmar", help="Para ejecutar, escribir literalmente csa_test.")
        parser.add_argument("--inventario-sha256", help="Huella obtenida con --dry-run.")
        parser.add_argument("--backup-file", help="Ruta absoluta del pg_dump custom privado.")
        parser.add_argument("--backup-sha256", help="SHA-256 del archivo de respaldo.")

    def handle(self, *args, **options):
        verificar_destino()
        modelos = modelos_operativos()
        orden = comprobar_dependencias(modelos)
        if options["dry_run"]:
            cantidades, huella, _ = inventario(modelos)
            conservadas = cantidades_conservadas()
            fotografias = apps.get_model("estudiantes.Estudiante")._base_manager.exclude(fotografia="").count()
            for grupo, etiquetas in GRUPOS_OPERATIVOS.items():
                self.stdout.write(f"{grupo}: {sum(cantidades[etiqueta] for etiqueta in etiquetas)}")
                for etiqueta in etiquetas:
                    self.stdout.write(f"  {etiqueta}: {cantidades[etiqueta]}")
            self.stdout.write(f"Auditoría administrativa de modelos operativos: {cantidades['admin.LogEntry.operativos']}")
            self.stdout.write(f"Modelos conservados: {sum(conservadas.values())} filas; usuarios: {conservadas['usuarios.Usuario']}; Caja General: 1")
            self.stdout.write(f"Fotografías privadas referenciadas: {fotografias}; su revisión en medios requiere un procedimiento separado.")
            self.stdout.write(f"Inventario SHA-256: {huella}")
            self.stdout.write("Vista previa de solo lectura. Ninguna fila fue eliminada.")
            return
        if options["confirmar"] != BASE_EXACTA or options["inventario_sha256"] is None or not re.fullmatch(r"[0-9a-fA-F]{64}", options["inventario_sha256"]):
            raise CommandError("Para ejecutar, confirma csa_test y proporciona la huella de --dry-run.")
        if not options["backup_file"] or not options["backup_sha256"]:
            raise CommandError("Antes de ejecutar se requiere respaldo PostgreSQL privado y su SHA-256.")
        verificar_respaldo(options["backup_file"], options["backup_sha256"])
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '3s'")
                bloquear = sorted({*orden, LogEntry._meta.db_table})
                cursor.execute("LOCK TABLE " + ", ".join(connection.ops.quote_name(tabla) for tabla in bloquear) + " IN ACCESS EXCLUSIVE MODE NOWAIT")
                cursor.execute("SET CONSTRAINTS ALL DEFERRED")
                cantidades, huella, tipos = inventario(modelos)
                if huella != options["inventario_sha256"].lower():
                    raise CommandError("Los datos cambiaron desde --dry-run; crea un nuevo inventario y respaldo.")
                conservadas = cantidades_conservadas()
                if tipos:
                    cursor.execute("DELETE FROM " + connection.ops.quote_name(LogEntry._meta.db_table) + " WHERE content_type_id = ANY(%s)", [tipos])
                    if cursor.rowcount != cantidades["admin.LogEntry.operativos"]:
                        raise CommandError("Cambió la auditoría operativa; se revirtió toda la transacción.")
                for tabla in orden:
                    etiqueta = next(nombre for nombre, modelo in modelos.items() if modelo._meta.db_table == tabla)
                    cursor.execute("DELETE FROM " + connection.ops.quote_name(tabla))
                    if cursor.rowcount != cantidades[etiqueta]:
                        raise CommandError("Cambió el inventario durante la limpieza; se revirtió toda la transacción.")
                if any(inventario(modelos)[0].values()):
                    raise CommandError("Quedaron filas operativas; se revirtió toda la transacción.")
                if cantidades_conservadas() != conservadas:
                    raise CommandError("Cambió una tabla institucional conservada; se revirtió toda la transacción.")
        self.stdout.write(self.style.SUCCESS("Limpieza confirmada en csa_test. Ejecuta --dry-run otra vez para verificar ceros."))
