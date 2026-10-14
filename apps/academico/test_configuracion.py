"""Carga repetible de datos oficiales; ningún ensayo utiliza la SQLite real."""

from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from .models import (
    Carrera,
    CicloEscolar,
    Grado,
    Jornada,
    NivelEducativo,
    OfertaAcademica,
    TarifaAcademica,
)


ACADEMIC_MODELS = (
    CicloEscolar, Jornada, NivelEducativo, Carrera, Grado,
    OfertaAcademica, TarifaAcademica, NivelEducativo.jornadas_permitidas.through,
)


def configure(**options):
    output = StringIO()
    call_command("configurar_oferta_2027", stdout=output, **options)
    return output.getvalue()


def snapshot(models):
    return {
        model._meta.label: list(model.objects.order_by("pk").values_list())
        for model in models
    }


def academic_snapshot():
    return snapshot(ACADEMIC_MODELS)


def authorization_snapshot():
    user = get_user_model()
    return snapshot((
        user, Group, Permission, ContentType, Group.permissions.through,
        user.groups.through, user.user_permissions.through,
    ))


class ConfigurarOferta2027Tests(TestCase):
    def assert_no_write_statements(self, queries):
        writes = []
        for query in queries:
            sql = query["sql"].strip().upper()
            if sql.startswith(("INSERT ", "UPDATE ", "DELETE ", "REPLACE ", "CREATE ", "ALTER ", "DROP ")):
                writes.append(sql)
        self.assertEqual(writes, [], "--dry-run debe efectuar únicamente consultas de lectura.")

    def test_dry_run_sobre_catalogo_vacio_no_escribe_registros_ni_ejecuta_sql_de_escritura(self):
        # Las migraciones no deben insertar automáticamente el catálogo oficial.
        self.assertTrue(all(model.objects.count() == 0 for model in ACADEMIC_MODELS))
        before_catalog = academic_snapshot()
        before_auth = authorization_snapshot()
        with CaptureQueriesContext(connection) as queries:
            output = configure(dry_run=True)
        self.assert_no_write_statements(queries.captured_queries)
        self.assertEqual(academic_snapshot(), before_catalog)
        self.assertEqual(authorization_snapshot(), before_auth)
        self.assertIn("23", output)

    def test_carga_es_idempotente_sin_recrear_o_actualizar_filas(self):
        configure()
        before = academic_snapshot()
        with CaptureQueriesContext(connection) as queries:
            configure()
        self.assertEqual(academic_snapshot(), before)
        self.assert_no_write_statements(queries.captured_queries)

    def test_dry_run_sobre_catalogo_completo_tampoco_escribe(self):
        configure()
        before = academic_snapshot()
        with CaptureQueriesContext(connection) as queries:
            configure(dry_run=True)
        self.assert_no_write_statements(queries.captured_queries)
        self.assertEqual(academic_snapshot(), before)

    def test_carga_conserva_usuarios_grupos_privilegios_y_hashes(self):
        # Estos actores ficticios existen únicamente en la base de pruebas.
        call_command("configurar_roles", stdout=StringIO())
        technical = get_user_model().objects.create_user(
            username="tecnico_catalogo_ficticio", is_staff=True, is_superuser=True,
        )
        ordinary = get_user_model().objects.create_user(username="docente_catalogo_ficticio")
        ordinary.groups.add(Group.objects.get(name="Docente"))
        technical.groups.add(Group.objects.get(name="Dirección"))
        before = authorization_snapshot()
        configure(dry_run=True)
        configure()
        configure()
        self.assertEqual(authorization_snapshot(), before)

    def test_conflicto_tarifario_se_rechaza_sin_sobrescribir_ningun_registro(self):
        configure()
        tariff = TarifaAcademica.objects.first()
        # Bypass deliberado de clean para simular una modificación externa previa.
        # QuerySet.update solo afecta la base temporal de esta prueba.
        TarifaAcademica.objects.filter(pk=tariff.pk).update(mensualidad=Decimal("999.00"))
        before = academic_snapshot()
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                with CaptureQueriesContext(connection) as queries:
                    with self.assertRaises(CommandError):
                        configure(dry_run=dry_run)
                self.assert_no_write_statements(queries.captured_queries)
                self.assertEqual(academic_snapshot(), before)

    def test_conflicto_en_catalogo_se_detecta_antes_de_crear_filas_faltantes(self):
        Jornada.objects.create(codigo="matutina", nombre="Nombre distinto ficticio", activo=True)
        before = academic_snapshot()
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                with self.assertRaises(CommandError):
                    configure(dry_run=dry_run)
                self.assertEqual(academic_snapshot(), before)

    def test_oferta_desactivada_no_se_reactiva_automaticamente(self):
        configure()
        offer = OfertaAcademica.objects.first()
        offer.disponible = False
        offer.save(update_fields=["disponible"])
        before = academic_snapshot()
        with self.assertRaises(CommandError):
            configure()
        self.assertEqual(academic_snapshot(), before)
        offer.refresh_from_db()
        self.assertFalse(offer.disponible)

    def test_ciclo_inactivo_no_se_reactiva_automaticamente(self):
        configure()
        cycle = CicloEscolar.objects.get(anio=2027)
        cycle.activo = False
        cycle.save(update_fields=["activo"])
        before = academic_snapshot()
        with self.assertRaises(CommandError):
            configure()
        self.assertEqual(academic_snapshot(), before)

    def test_revision_tarifaria_autorizada_no_se_sustituye_por_tarifa_original(self):
        configure()
        tariff = TarifaAcademica.objects.first()
        tariff.activo = False
        tariff.save(update_fields=["activo"])
        TarifaAcademica.objects.create(
            oferta=tariff.oferta, revision=2, activo=True,
            inscripcion=Decimal("999.00"), mensualidad=Decimal("888.00"),
        )
        before = academic_snapshot()
        with self.assertRaises(CommandError):
            configure()
        self.assertEqual(academic_snapshot(), before)

    def test_fallo_durante_la_carga_revierte_toda_la_transaccion(self):
        before_catalog = academic_snapshot()
        before_auth = authorization_snapshot()
        original_save = TarifaAcademica.save
        calls = 0

        def fail_on_second_tariff(instance, *args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("Fallo controlado de carga académica")
            return original_save(instance, *args, **kwargs)

        with patch.object(TarifaAcademica, "save", new=fail_on_second_tariff):
            with self.assertRaisesRegex((CommandError, RuntimeError), "Fallo controlado"):
                configure()
        self.assertEqual(calls, 2)
        self.assertEqual(academic_snapshot(), before_catalog)
        self.assertEqual(authorization_snapshot(), before_auth)

    def test_catalogos_de_otros_ciclos_se_conservan(self):
        other = CicloEscolar.objects.create(anio=2026, activo=False)
        before = list(CicloEscolar.objects.filter(pk=other.pk).values_list())
        configure()
        self.assertEqual(list(CicloEscolar.objects.filter(pk=other.pk).values_list()), before)
        self.assertEqual(CicloEscolar.objects.count(), 2)

    def test_catalogo_parcial_compatible_se_completa_sin_recrear_registros(self):
        cycle = CicloEscolar.objects.create(anio=2027, activo=True)
        jornada = Jornada.objects.create(codigo="matutina", nombre="Matutina", activo=True)
        existing_ids = (cycle.pk, jornada.pk)
        configure()
        self.assertEqual(
            (CicloEscolar.objects.get(anio=2027).pk, Jornada.objects.get(codigo="matutina").pk),
            existing_ids,
        )
        self.assertEqual(OfertaAcademica.objects.disponibles().count(), 23)
