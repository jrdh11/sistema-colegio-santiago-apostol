"""Regresión del bloqueo de ofertas con carrera opcional en bases de prueba."""

from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from apps.academico.models import OfertaAcademica
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.correcciones.services import _oferta_y_tarifa
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.models import PagoInscripcion
from apps.pagos.recepcion import revisar_recepcion
from apps.pagos.registration import registrar_inscripcion_con_pago
from apps.pagos.testing import asegurar_caja_general_pruebas, asegurar_jornada_pruebas, verificar_base_aislada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .forms import InscripcionPagoForm
from .test_http import RegistroHTTPBase


class BloqueoOfertaPostgreSQLTests(RegistroHTTPBase):
    def _comprobar_bloqueo_tarifa(self, consultas):
        tarifas = [fila["sql"] for fila in consultas
                   if 'FROM "academico_tarifaacademica"' in fila["sql"]
                   and 'ORDER BY "academico_tarifaacademica"."id" ASC' in fila["sql"]]
        self.assertTrue(tarifas, "No se consultó la tarifa vigente con orden propio.")
        for sql in tarifas:
            self.assertNotIn(" JOIN ", sql)
            if connection.vendor == "postgresql":
                self.assertIn('FOR UPDATE OF "academico_tarifaacademica"', sql)

    @classmethod
    def setUpClass(cls):
        verificar_base_aislada_pruebas()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        asegurar_caja_general_pruebas()
        usuarios = get_user_model()
        cls.direccion = usuarios.objects.create_user(username="bloqueo_pg_direccion_ficticia")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.cajero = usuarios.objects.create_user(username="bloqueo_pg_cajero_ficticio")
        cls.cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.cajero.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION")

    def setUp(self):
        super().setUp()
        self.client.force_login(self.cajero)
        asegurar_jornada_pruebas(actor=self.cajero)

    def test_inscripcion_pagada_bloquea_ofertas_con_y_sin_carrera(self):
        con_carrera = OfertaAcademica.objects.disponibles().filter(carrera__isnull=False).first()
        self.assertIsNotNone(con_carrera)
        for indice, oferta in enumerate((self.oferta, con_carrera), start=1):
            with self.subTest(carrera=bool(oferta.carrera_id)):
                entrada = self.obtener_datos(
                    oferta=oferta, accion_registro="REVISION",
                    nombres=f"Estudiante ficticio {indice}",
                    primer_apellido=f"Apellido ficticio {indice}",
                    fecha_nacimiento="2022-04-10" if oferta.carrera_id is None else "2010-04-10",
                    encargado_nombre_completo=f"Encargada ficticia {indice}",
                )
                formulario = InscripcionPagoForm(entrada, actor=self.cajero)
                self.assertTrue(formulario.is_valid(), formulario.errors)
                datos = formulario.cleaned_data
                _, firma = revisar_recepcion(actor=self.cajero, datos=datos,
                                             token=datos["token_registro"], meses=())
                with CaptureQueriesContext(connection) as consultas_registro:
                    inscripcion, pago, creada = registrar_inscripcion_con_pago(
                        actor=self.cajero, datos=datos, token_registro=datos["token_registro"],
                        confirmado=True, meses=(), revision=firma,
                    )
                self._comprobar_bloqueo_tarifa(consultas_registro)
                self.assertTrue(creada)
                self.assertEqual(inscripcion.oferta_id, oferta.pk)
                self.assertEqual(inscripcion.estado, "INSCRITO")
                self.assertEqual(pago.saldo_restante, 0)
                # La corrección académica consulta la misma relación opcional.
                with CaptureQueriesContext(connection) as consultas_correccion:
                    with transaction.atomic():
                        bloqueada, tarifa = _oferta_y_tarifa(
                            oferta.pk, SimpleNamespace(ciclo_escolar_id=oferta.ciclo_escolar_id),
                        )
                self._comprobar_bloqueo_tarifa(consultas_correccion)
                self.assertEqual(bloqueada.pk, oferta.pk)
                self.assertEqual(tarifa.pk, inscripcion.tarifa_id)
        self.assertEqual(PagoInscripcion.objects.count(), 2)
        self.assertEqual(MovimientoCaja.objects.count(), 2)
