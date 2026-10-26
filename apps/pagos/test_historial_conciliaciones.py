"""Dos regresiones de lectura e impresión; nunca usan la base institucional."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal
from . import test_custodia as custodia, test_relevo as relevo
from .caja_models import JornadaCaja, MovimientoCaja, ArqueoCaja
from .caja_services import resumen_jornada
from .custodia_models import OperacionConteoCaja, ConciliacionEntregaCaja, EventoCustodiaCaja, HistorialOperacionCaja
from .custodia_services import cancelar_entrega, custodia_actual
from .models import PagoInscripcion


class HistorialConciliacionesTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for nombre, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT), ("receptor", SECRETARIAT), ("tercero", SECRETARIAT)):
            actor = get_user_model().objects.create_user(username="historial_conciliacion_ficticio_" + nombre)
            actor.groups.add(Group.objects.get(name=rol)); setattr(cls, nombre, actor)
        for actor in (cls.caja, cls.receptor, cls.tercero):
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=actor.pk, habilitada=True)

    def setUp(self):
        super().setUp()
        self.emisor_http, self.receptor_http, self.direccion_http = Client(), Client(), Client()
        for cliente, actor in ((self.emisor_http, self.caja), (self.receptor_http, self.receptor), (self.direccion_http, self.direccion)):
            cliente.force_login(actor)

    abrir = custodia.ControlCustodiaTests.abrir
    inicializar = custodia.ControlCustodiaTests.inicializar
    entrega = custodia.ControlCustodiaTests.entrega
    salida = custodia.ControlCustodiaTests.salida
    recibir = custodia.ControlCustodiaTests.recibir
    pago = relevo.RelevoCajaTests.pago
    propuesta = relevo.RelevoCajaTests.propuesta

    def reportes(self, jornada, entrega):
        return [self.direccion_http.get(reverse("pagos:caja_operacion_reporte", args=[entrega.identificador])),
                self.direccion_http.get(reverse("pagos:caja_reporte", args=[jornada.pk]))]

    def evidencia(self):
        modelos = (JornadaCaja, MovimientoCaja, ArqueoCaja, OperacionConteoCaja, ConciliacionEntregaCaja, EventoCustodiaCaja, HistorialOperacionCaja, PagoInscripcion)
        return {m.__name__: list(m.objects.order_by("pk").values()) for m in modelos}

    def test_conciliacion_posterior_visible_en_ambos_reportes_con_aceptacion_real(self):
        jornada = self.abrir("100.00"); self.inicializar(jornada)
        registro = self.registrar(nombres="Alumno ficticio de conciliación visible")
        entrega, _ = self.entrega(jornada); self.salida(entrega, monto="100.00")
        pago, _ = self.pago(registro, "20.00"); propuesta, _ = self.propuesta(entrega)
        for r in self.reportes(jornada, entrega):
            self.assertEqual(r.status_code, 200); self.assertContains(r, "Pendiente — Vigente para revisión")
            self.assertNotContains(r, "— Aceptada"); self.assertContains(r, str(propuesta.identificador))
        self.recibir(entrega, conciliacion=propuesta.identificador, confirmar_separados=True)
        antes = self.evidencia()
        with CaptureQueriesContext(connection) as consultas:
            respuestas = self.reportes(jornada, entrega)
        self.assertFalse(any(q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for q in consultas))
        self.assertEqual(self.evidencia(), antes)
        for r in respuestas:
            self.assertContains(r, "Conciliación de ingresos posteriores — Aceptada")
            self.assertContains(r, "Q100.00"); self.assertContains(r, "Q20.00"); self.assertContains(r, "Q120.00")
            self.assertContains(r, self.caja.username); self.assertContains(r, self.receptor.username)
            self.assertContains(r, propuesta.motivo); self.assertContains(r, "Confirmación de recepción")
            self.assertContains(r, "Fecha de propuesta"); self.assertContains(r, pago.movimiento_caja.referencia)
            self.assertTemplateUsed(r, "pagos/caja/custodia/includes/conciliaciones.html")
            self.assertTemplateUsed(r, "includes/encabezado_institucional.html")
            self.assertIn("no-store", r.headers["Cache-Control"])
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        resumen = resumen_jornada(actor=self.direccion, jornada=jornada)
        self.assertEqual(resumen["ingresos_brutos"], Decimal("20.00")); self.assertEqual(resumen["efectivo_esperado"], Decimal("120.00"))
        otro = Client(); otro.force_login(self.tercero)
        privado = otro.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertEqual(privado.status_code, 200); self.assertNotContains(privado, str(propuesta.identificador))

    def test_historial_sin_conciliacion_estados_reales_y_sin_doble_contabilizacion(self):
        jornada = self.abrir("100.00"); self.inicializar(jornada)
        registro = self.registrar(nombres="Alumno ficticio de evidencia histórica")
        original, _ = self.entrega(jornada); self.salida(original, monto="100.00")
        antes = self.evidencia()
        for r in self.reportes(jornada, original):
            self.assertContains(r, "Q100.00"); self.assertNotContains(r, "Conciliación de ingresos posteriores")
        self.assertEqual(self.evidencia(), antes); self.recibir(original)
        nueva, _ = self.entrega(jornada, actor=self.receptor, receptor=self.caja, sesion_clave=self.receptor_http.session.session_key)
        self.salida(nueva, monto="100.00", actor=self.receptor, sesion_clave=self.receptor_http.session.session_key)
        self.pago(registro, "20.00")
        primera, _ = self.propuesta(nueva, actor=self.receptor, sesion_clave=self.receptor_http.session.session_key)
        self.pago(registro, "5.00")
        for r in self.reportes(jornada, nueva):
            self.assertContains(r, "Invalidada para recepción — corte desactualizado"); self.assertNotContains(r, "— Aceptada")
        ultima, _ = self.propuesta(nueva, monto="25.00", actor=self.receptor, sesion_clave=self.receptor_http.session.session_key)
        cancelar_entrega(actor=self.direccion, operacion=nueva, motivo="Cancelación ficticia auditada", token_operacion=uuid.uuid4(), confirmado=True)
        antes = self.evidencia()
        for r in self.reportes(jornada, nueva):
            self.assertContains(r, "Cancelada — no aceptada", count=2)
            self.assertContains(r, str(primera.identificador)); self.assertContains(r, str(ultima.identificador))
            self.assertNotContains(r, "— Aceptada")
        self.assertEqual(self.evidencia(), antes)
        resumen = resumen_jornada(actor=self.direccion, jornada=jornada)
        self.assertEqual(resumen["ingresos_brutos"], Decimal("25.00")); self.assertEqual(resumen["efectivo_esperado"], Decimal("125.00"))
        self.assertEqual(MovimientoCaja.objects.count(), 2); self.assertEqual(custodia_actual(jornada).responsable_id, self.receptor.pk)
        self.assertEqual(ConciliacionEntregaCaja.objects.count(), 2)
        caducable, _ = self.entrega(jornada, actor=self.receptor, receptor=self.caja, sesion_clave=self.receptor_http.session.session_key)
        self.salida(caducable, monto="125.00", actor=self.receptor, sesion_clave=self.receptor_http.session.session_key)
        self.pago(registro, "1.00")
        self.propuesta(caducable, monto="1.00", actor=self.receptor, sesion_clave=self.receptor_http.session.session_key)
        antes = self.evidencia()
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(minutes=61)):
            for r in self.reportes(jornada, caducable):
                self.assertContains(r, "Caducada — no aceptada"); self.assertNotContains(r, "— Aceptada")
        self.assertEqual(self.evidencia(), antes)
