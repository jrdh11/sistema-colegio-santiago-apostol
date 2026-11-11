"""Tres regresiones operativas; usuarios y efectivo solo en la base aislada."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.caja import HabilitacionCaja, tiene_habilitacion_caja
from apps.usuarios.personal_services import habilitar_caja_personal

from . import test_custodia as utilidades
from .caja_models import MovimientoCaja
from .caja_services import resumen_jornada
from .custodia_models import EventoCustodiaCaja
from .custodia_policy import puede_operar_custodia
from .custodia_services import _minutos_reserva, cancelar_entrega, custodia_actual, iniciar_control
from .models import PagoInscripcion
from .policy import puede_registrar_cobro, puede_registrar_mensualidad
from .testing_historico import pago_inscripcion_historico as confirmar_pago


class OperacionCajerosTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT), ("receptor", SECRETARIAT), ("tercero", SECRETARIAT)):
            cuenta = get_user_model().objects.create_user(username="operacion_ficticia_" + atributo)
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        for cuenta in (cls.caja, cls.receptor, cls.tercero):
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cuenta.pk, habilitada=True)

    def setUp(self):
        super().setUp()
        self.instante = timezone.make_aware(datetime.combine(timezone.localdate(), time(10)))
        reloj = patch("django.utils.timezone.now", return_value=self.instante)
        reloj.start()
        self.addCleanup(reloj.stop)
        self.emisor_http, self.receptor_http, self.tercero_http = Client(), Client(), Client()
        for cliente, actor in ((self.emisor_http, self.caja), (self.receptor_http, self.receptor), (self.tercero_http, self.tercero)):
            cliente.force_login(actor)

    # Reutiliza solo preparaciones; no hereda los ocho métodos de pruebas anteriores.
    abrir = utilidades.ControlCustodiaTests.abrir
    inicializar = utilidades.ControlCustodiaTests.inicializar
    entrega = utilidades.ControlCustodiaTests.entrega
    salida = utilidades.ControlCustodiaTests.salida
    recibir = utilidades.ControlCustodiaTests.recibir

    def test_reserva_cinco_minutos_configuracion_explicita_y_caducidad_sin_entrega(self):
        with override_settings():
            if hasattr(settings, "CSA_CAJA_ENTREGA_MINUTOS"):
                del settings.CSA_CAJA_ENTREGA_MINUTOS
            self.assertEqual(_minutos_reserva(), 5)
            for minutos in (1, 12, 60):
                with override_settings(CSA_CAJA_ENTREGA_MINUTOS=minutos):
                    self.assertEqual(_minutos_reserva(), minutos)
            for invalido in (0, 61, True, "5", Decimal("5")):
                with override_settings(CSA_CAJA_ENTREGA_MINUTOS=invalido), self.assertRaises(ValidationError):
                    _minutos_reserva()
            jornada = self.abrir()
            inicial, _ = self.inicializar(jornada)
            with override_settings(CSA_CAJA_ENTREGA_MINUTOS=15):
                anterior, _ = self.entrega(jornada)
            anterior.refresh_from_db()
            self.assertEqual(anterior.vence_en, self.instante + timedelta(minutes=15))
            cancelar_entrega(actor=self.direccion, operacion=anterior, motivo="Recuento ficticio cancelado.", token_operacion=uuid.uuid4(), confirmado=True)
            entrega, _ = self.entrega(jornada)
            self.assertEqual(entrega.vence_en, self.instante + timedelta(minutes=5))
            self.client.force_login(self.direccion)
            respuesta = self.client.get(reverse("pagos:caja_estado"))
            self.assertContains(respuesta, "caducar a las 10:05")
            with patch("django.utils.timezone.now", return_value=self.instante + timedelta(minutes=5) - timedelta(microseconds=1)), self.assertRaises(ValidationError):
                iniciar_control(actor=self.caja, jornada=jornada, token_operacion=uuid.uuid4())
            with patch("django.utils.timezone.now", return_value=self.instante + timedelta(minutes=5)):
                iniciar_control(actor=self.caja, jornada=jornada, token_operacion=uuid.uuid4())
                with self.assertRaises(ValidationError):
                    self.recibir(entrega)
            entrega.refresh_from_db()
            self.assertEqual(entrega.estado, "CADUCADA")
            self.assertEqual(entrega.historial.filter(estado_nuevo="CADUCADA").count(), 1)
            self.assertEqual(custodia_actual(jornada).pk, inicial.pk)
            self.assertEqual(EventoCustodiaCaja.objects.count(), 1)
            self.assertFalse(MovimientoCaja.objects.exists())
            self.assertFalse(PagoInscripcion.objects.exists())
            self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"], Decimal("386.75"))
            jornada.refresh_from_db()
            self.assertEqual(jornada.estado, "ABIERTA")

    def test_direccion_crea_secretaria_sin_caja_y_habilita_o_retira_cada_tipo_por_post(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.post(reverse("personal:crear"), {
            "first_name": "Secretaría ficticia", "last_name": "Operativa",
            "username": "alta_operacion_ficticia", "email": "", "rol": SECRETARIAT, "is_active": "on",
        })
        self.assertEqual(respuesta.status_code, 200)
        cuenta = respuesta.context["cuenta"]
        self.assertTrue(cuenta.debe_cambiar_password)
        self.assertEqual(cuenta.user_permissions.count(), 0)
        self.assertFalse(puede_operar_custodia(cuenta))
        detalle = self.client.get(reverse("personal:detalle", args=[cuenta.pk]))
        self.assertContains(detalle, "Puede cobrar inscripciones")
        self.assertContains(detalle, "Puede cobrar mensualidades")
        self.assertFalse(detalle.context["caja_habilitada"])
        self.assertFalse(detalle.context["caja_mensualidad_habilitada"])
        cuenta.debe_cambiar_password = False  # Finalización de credencial solo en fixture.
        cuenta.save(update_fields=["debe_cambiar_password"])
        for ruta, habilitar, esperado in (
            ("caja", True, (True, False)), ("caja_mensualidad", True, (True, True)),
            ("caja", True, (True, True)), ("caja", False, (False, True)),
            ("caja", True, (True, True)), ("caja_mensualidad", False, (True, False)),
            ("caja", False, (False, False)),
        ):
            with self.subTest(ruta=ruta, habilitar=habilitar):
                respuesta = self.client.post(reverse("personal:" + ruta, args=[cuenta.pk]), {
                    "habilitada": "true" if habilitar else "false", "confirmacion": "on",
                    "accion": "GUARDAR" if habilitar else "REVOCAR", "actualizar_anulaciones": "on",
                })
                self.assertEqual(respuesta.status_code, 302)
                actual = get_user_model().objects.get(pk=cuenta.pk)
                self.assertEqual((tiene_habilitacion_caja(actual), tiene_habilitacion_caja(actual, "MENSUALIDAD")), esperado)
                self.assertEqual((puede_registrar_cobro(actual), puede_registrar_mensualidad(actual)), esperado)
                self.assertFalse(actual.is_staff or actual.is_superuser)
                self.assertFalse(actual.has_perm("usuarios.autorizar_anulacion_pago"))
                self.assertFalse(actual.has_perm("usuarios.aprobar_mensualidad_parcial"))
                if any(esperado):
                    self.assertTrue(actual.has_perm("usuarios.consultar_pagos"))
        self.assertEqual(HabilitacionCaja.objects.filter(usuario=cuenta).count(), 6)
        self.assertEqual(actual.user_permissions.count(), 0)
        self.assertEqual(list(actual.groups.values_list("name", flat=True)), [SECRETARIAT])
        self.assertEqual(self.direccion.user_permissions.count(), 0)
        self.assertFalse(puede_operar_custodia(self.direccion))

    def test_retirar_habilitacion_bloquea_operaciones_nuevas_y_respeta_sesiones_y_caja_compartida(self):
        jornada = self.abrir()
        self.inicializar(jornada)
        registro = self.registrar(nombres="Alumno exclusivamente ficticio operativo")
        entrega, _ = self.entrega(jornada)
        self.salida(entrega)
        self.receptor.has_perm("usuarios.registrar_cobro_inscripcion")
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.receptor.pk, habilitada=False)
        with self.assertRaises(PermissionDenied):
            self.recibir(entrega)
        self.assertEqual(custodia_actual(jornada).responsable_id, self.caja.pk)
        confirmar_pago(actor=self.tercero, inscripcion=registro, monto="20.00", token_operacion=uuid.uuid4(), confirmado=True)
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        cancelar_entrega(actor=self.direccion, operacion=entrega, motivo="Receptor ficticio ya no habilitado.", token_operacion=uuid.uuid4(), confirmado=True)
        self.caja.has_perm("usuarios.registrar_cobro_inscripcion")
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False)
        for actor in (self.caja, self.receptor, self.direccion, self.tecnico):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                confirmar_pago(actor=actor, inscripcion=registro, monto="20.00", token_operacion=uuid.uuid4(), confirmado=True)
        with self.assertRaises(PermissionDenied):
            self.entrega(jornada, receptor=self.tercero)
        confirmar_pago(actor=self.tercero, inscripcion=registro, monto="20.00", token_operacion=uuid.uuid4(), confirmado=True)
        self.assertEqual(MovimientoCaja.objects.count(), 2)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=True, tipo_cobro="MENSUALIDAD")
        entrega, _ = self.entrega(jornada, receptor=self.tercero)
        self.salida(entrega, monto="426.75")
        for cambios in (
            {"actor": self.caja, "sesion_clave": self.emisor_http.session.session_key},
            {"actor": self.tercero, "sesion_clave": self.emisor_http.session.session_key},
        ):
            with self.assertRaises(PermissionDenied):
                self.recibir(entrega, **cambios)
        final, _ = self.recibir(entrega, actor=self.tercero, sesion_clave=self.tercero_http.session.session_key)
        self.assertEqual(final.estado, "CONFIRMADA")
        self.assertEqual(custodia_actual(jornada).responsable_id, self.tercero.pk)
        self.assertEqual(MovimientoCaja.objects.count(), 2)
        self.assertEqual(PagoInscripcion.objects.count(), 2)
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"], Decimal("426.75"))
