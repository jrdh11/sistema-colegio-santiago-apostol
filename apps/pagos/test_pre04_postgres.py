"""Concurrencia real de retiros PRE-04, exclusivamente en PostgreSQL de pruebas."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import close_old_connections, connection, connections, models
from django.test import TransactionTestCase

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.usuarios.personal_services import habilitar_caja_personal

from .caja_control_services import registrar_retiro
from .caja_models import CajaInstitucional, MovimientoCaja
from .caja_services import abrir_caja, resumen_jornada
from .testing import asegurar_caja_general_pruebas, verificar_base_aislada_pruebas


class RetirosPostgreSQLTests(TransactionTestCase):
    serialized_rollback = True

    @classmethod
    def setUpClass(cls):
        verificar_base_aislada_pruebas()
        super().setUpClass()

    def setUp(self):
        call_command("configurar_roles", stdout=StringIO())
        asegurar_caja_general_pruebas()
        self.assertEqual(CajaInstitucional.objects.count(), 1)
        usuarios = get_user_model()
        self.direccion = usuarios.objects.create_user(username="pre04_pg_direccion_ficticia")
        self.direccion.groups.add(Group.objects.get(name=DIRECTION))
        self.cajero = usuarios.objects.create_user(username="pre04_pg_cajero_ficticio")
        self.cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.cajero.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION")

    def test_preparacion_recupera_caja_ausente_en_base_aislada(self):
        with patch.dict(connection.settings_dict, {"NAME": "file:mode=memory.sqlite3"}):
            with self.assertRaises(RuntimeError):
                asegurar_caja_general_pruebas()
        models.QuerySet(model=CajaInstitucional).filter(pk=1).delete()
        self.assertFalse(CajaInstitucional.objects.exists())
        caja = asegurar_caja_general_pruebas()
        self.assertEqual(caja.pk, 1)
        self.assertEqual(CajaInstitucional.objects.count(), 1)
        self.assertTrue(caja.activa)

    def test_retiros_concurrentes_preservan_fondo_minimo(self):
        if connection.vendor != "postgresql":
            self.skipTest("Concurrencia PostgreSQL pendiente; SQLite conserva sus propias pruebas.")
        jornada, creada = abrir_caja(actor=self.cajero, fondo_inicial="2500.00",
            token_operacion=uuid.uuid4(), confirmado=True)
        self.assertTrue(creada)
        barrera = Barrier(3)
        cajero_id, jornada_id = self.cajero.pk, jornada.pk

        def retirar(token):
            close_old_connections()
            conexion = connections["default"]
            try:
                actor = get_user_model().objects.get(pk=cajero_id)
                with conexion.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    proceso = cursor.fetchone()[0]
                self.assertFalse(conexion.in_atomic_block)
                barrera.wait(timeout=30)
                try:
                    movimiento, creado = registrar_retiro(
                        actor=actor, jornada=jornada_id, tipo="DEPOSITO", monto="1500.00",
                        destinatario="Banco ficticio", referencia="PRE04-PG", motivo="Ensayo concurrente",
                        token_operacion=token, confirmado=True,
                    )
                    return proceso, "registrado", movimiento.pk if creado else None
                except ValidationError as error:
                    self.assertIn("deben permanecer Q500.00", " ".join(error.messages))
                    return proceso, "rechazado", None
            finally:
                conexion.close()

        with ThreadPoolExecutor(max_workers=2) as ejecutor:
            primero = ejecutor.submit(retirar, uuid.uuid4())
            segundo = ejecutor.submit(retirar, uuid.uuid4())
            barrera.wait(timeout=30)
            resultados = [primero.result(timeout=60), segundo.result(timeout=60)]

        self.assertNotEqual(resultados[0][0], resultados[1][0])
        self.assertEqual(sorted(fila[1] for fila in resultados), ["rechazado", "registrado"])
        self.assertEqual(MovimientoCaja.objects.filter(jornada=jornada, tipo_retiro="DEPOSITO").count(), 1)
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"], Decimal("1000.00"))
