"""Cuatro escenarios de continuidad; nunca utilizan la SQLite principal."""
from datetime import datetime, time
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal
from . import test_custodia as utilidades
from .caja_models import MovimientoCaja
from .caja_services import registrar_arqueo, resumen_jornada
from .custodia_models import ConciliacionEntregaCaja, EventoCustodiaCaja
from .custodia_services import cancelar_entrega, conciliar_entrega, custodia_actual, situacion_entrega
from .mensual_models import Mensualidad
from .mensual_services import confirmar_pago_mensualidad
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import cantidades_para_arqueo_pruebas


class RelevoCajaTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT), ("receptor", SECRETARIAT), ("tercero", SECRETARIAT)):
            cuenta = get_user_model().objects.create_user(username="relevo_ficticio_" + atributo)
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        for cuenta in (cls.caja, cls.receptor, cls.tercero):
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cuenta.pk, habilitada=True)
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cuenta.pk, habilitada=True, tipo_cobro="MENSUALIDAD")

    def setUp(self):
        super().setUp()
        self.instante = timezone.make_aware(datetime.combine(timezone.localdate(), time(10)))
        reloj = patch("django.utils.timezone.now", return_value=self.instante)
        reloj.start(); self.addCleanup(reloj.stop)
        self.emisor_http, self.receptor_http = Client(), Client()
        self.emisor_http.force_login(self.caja); self.receptor_http.force_login(self.receptor)

    abrir = utilidades.ControlCustodiaTests.abrir
    inicializar = utilidades.ControlCustodiaTests.inicializar
    entrega = utilidades.ControlCustodiaTests.entrega
    salida = utilidades.ControlCustodiaTests.salida
    recibir = utilidades.ControlCustodiaTests.recibir

    def pago(self, registro, monto="20.00", actor=None, token=None):
        return confirmar_pago(actor=actor or self.tercero, inscripcion=registro, monto=monto, token_operacion=token or uuid.uuid4(), confirmado=True)

    def propuesta(self, entrega, monto="20.00", **extra):
        datos = dict(actor=self.caja, operacion=entrega, desglose=cantidades_para_arqueo_pruebas(monto), separados=True,
                     observaciones="Ingresos ficticios conservados separados y recontados.", confirmado=True,
                     token_operacion=uuid.uuid4(), sesion_clave=self.emisor_http.session.session_key)
        datos.update(extra)
        return conciliar_entrega(**datos)

    def test_dos_cajeros_cobran_inscripcion_y_mensualidad_con_entrega_borrador_o_pendiente(self):
        jornada = self.abrir("0.00")
        self.inicializar(jornada)
        a, b = self.registrar(nombres="Relevo ficticio A"), self.registrar(nombres="Relevo ficticio B")
        self.pago(a, "100.00", actor=self.caja); self.pago(b, "100.00")
        entrega, _ = self.entrega(jornada)
        original = entrega.corte
        tokens = [uuid.uuid4(), uuid.uuid4()]
        self.pago(a, "25.00", actor=self.caja, token=tokens[0])
        self.pago(b, "30.00", token=tokens[1])
        self.salida(entrega, monto="200.00", fondos_separados=True)
        mensualidad = Mensualidad.objects.filter(inscripcion=a).first()
        token = uuid.uuid4()
        confirmar_pago_mensualidad(actor=self.tercero, mensualidad=mensualidad, monto=mensualidad.importe_historico, token_operacion=token, confirmado=True)
        confirmar_pago_mensualidad(actor=self.tercero, mensualidad=mensualidad, monto=mensualidad.importe_historico, token_operacion=token, confirmado=True)
        self.pago(a, "25.00", actor=self.caja, token=tokens[0]); self.pago(b, "30.00", token=tokens[1])
        entrega.refresh_from_db()
        self.assertEqual(entrega.estado, "PENDIENTE")
        self.assertEqual(entrega.corte, original)
        self.assertEqual(entrega.total_contado, Decimal("200.00"))
        self.assertTrue(entrega.separados_en_salida)
        self.assertEqual(MovimientoCaja.objects.count(), 5)
        self.assertEqual(set(MovimientoCaja.objects.values_list("recibido_por_id", flat=True)), {self.caja.pk, self.tercero.pk})
        self.assertEqual(custodia_actual(jornada).responsable_id, self.caja.pk)
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"], Decimal("255.00") + mensualidad.importe_historico)
        with self.assertRaises(ValidationError):
            registrar_arqueo(actor=self.caja, jornada=jornada, desglose=cantidades_para_arqueo_pruebas("200.00"), token_operacion=uuid.uuid4(), confirmado=True)

    def test_posteriores_y_conciliacion_bilateral_por_http_inmutables_y_sin_movimientos_nuevos(self):
        jornada = self.abrir(); self.inicializar(jornada)
        registro = self.registrar(nombres="Conciliación ficticia")
        entrega, _ = self.entrega(jornada); self.salida(entrega)
        pago, _ = self.pago(registro)
        datos = situacion_entrega(actor=self.direccion, operacion=entrega)
        self.assertEqual(datos["total"], Decimal("20.00"))
        self.assertEqual(len(datos["movimientos"]), 1)
        referencia_caja = MovimientoCaja.objects.get(pago_inscripcion=pago).referencia
        self.assertEqual(datos["movimientos"][0].referencia, referencia_caja)
        with self.assertRaises(PermissionDenied):
            situacion_entrega(actor=self.tercero, operacion=entrega)
        ruta = reverse("pagos:caja_operacion", args=[entrega.identificador])
        pantalla = self.emisor_http.get(ruta)
        self.assertNotContains(pantalla, referencia_caja)
        self.assertContains(pantalla, "Ingresos posteriores al corte")
        form = pantalla.context["conciliacion_form"]
        post = {**cantidades_para_arqueo_pruebas("20.00"), "token_operacion": form["token_operacion"].value(),
                "separados": "on", "confirmado": "on", "observaciones": "Separación física ficticia comprobada."}
        self.assertEqual(self.emisor_http.post(reverse("pagos:caja_operacion_conciliar", args=[entrega.identificador]), post).status_code, 302)
        propuesta = ConciliacionEntregaCaja.objects.get()
        pantalla = self.receptor_http.get(ruta)
        form = pantalla.context["recepcion_form"]
        post = {"token_operacion": form["token_operacion"].value(), "conciliacion": str(propuesta.identificador), "confirmado": "on"}
        url = reverse("pagos:caja_operacion_recibir", args=[entrega.identificador])
        self.assertEqual(self.receptor_http.post(url, post).status_code, 200)
        self.assertEqual(custodia_actual(jornada).responsable_id, self.caja.pk)
        post["confirmar_separados"] = "on"
        self.assertEqual(self.receptor_http.post(url, post).status_code, 302)
        self.assertEqual(self.receptor_http.post(url, post).status_code, 302)
        evento = custodia_actual(jornada)
        self.assertEqual((evento.responsable_id, evento.conciliacion_id), (self.receptor.pk, propuesta.pk))
        self.assertEqual(propuesta.total_transferencia, Decimal("406.75"))
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        self.assertEqual(EventoCustodiaCaja.objects.count(), 2)
        entrega.refresh_from_db()
        self.assertEqual(entrega.total_contado, Decimal("386.75"))
        with self.assertRaises(ValidationError): propuesta.delete()
        with self.assertRaises(ValidationError): ConciliacionEntregaCaja.objects.filter(pk=propuesta.pk).update(motivo="Otro")
        self.assertFalse(admin.site._registry[ConciliacionEntregaCaja].has_add_permission(type("R", (), {"user": self.tecnico})()))
        reporte = self.receptor_http.get(reverse("pagos:caja_operacion_reporte", args=[entrega.identificador]))
        self.assertContains(reporte, "Aceptada"); self.assertContains(reporte, "406.75")
        self.assertNotContains(reporte, referencia_caja)

    def test_corte_desactualizado_exige_conciliacion_vigente_o_nuevo_corte_y_conserva_versiones(self):
        jornada = self.abrir(); self.inicializar(jornada)
        registro = self.registrar(nombres="Corte ficticio")
        entrega, _ = self.entrega(jornada)
        self.pago(registro)
        with self.assertRaises(ValidationError): self.salida(entrega)
        self.salida(entrega, fondos_separados=True)
        with self.assertRaises(ValidationError): self.recibir(entrega)
        with self.assertRaises(ValidationError): self.propuesta(entrega, separados=False)
        with self.assertRaises(ValidationError): self.propuesta(entrega, monto="1.00")
        p1, _ = self.propuesta(entrega)
        with self.assertRaises(ValidationError): self.salida(entrega, fondos_separados=True, token_operacion=p1.token_operacion)
        with self.assertRaises(PermissionDenied): self.recibir(entrega, actor=self.caja, sesion_clave=self.emisor_http.session.session_key, conciliacion=p1.identificador, confirmar_separados=True)
        self.pago(registro, "10.00")
        with self.assertRaises(ValidationError): self.recibir(entrega, conciliacion=p1.identificador, confirmar_separados=True)
        p2, _ = self.propuesta(entrega, monto="30.00")
        repetida, creada = self.propuesta(entrega, monto="30.00", token_operacion=p2.token_operacion)
        self.assertEqual(repetida.pk, p2.pk); self.assertFalse(creada)
        self.assertEqual(ConciliacionEntregaCaja.objects.count(), 2)
        self.assertNotEqual(p1.corte_huella, p2.corte_huella)
        self.assertEqual(p1.total_posterior, Decimal("20.00"))
        entrega.refresh_from_db()
        self.assertEqual(entrega.estado, "PENDIENTE")
        cancelar_entrega(actor=self.caja, operacion=entrega, motivo="El efectivo ficticio se mezcló; requiere recuento completo.", token_operacion=uuid.uuid4(), confirmado=True)
        nueva, _ = self.entrega(jornada)
        self.assertNotEqual(entrega.identificador, nueva.identificador)
        self.assertEqual(nueva.efectivo_esperado, Decimal("416.75"))
        self.salida(nueva, monto="416.75"); self.recibir(nueva)
        self.assertEqual(custodia_actual(jornada).responsable_id, self.receptor.pk)
        self.assertEqual(entrega.conciliaciones.count(), 2)
        self.assertEqual(MovimientoCaja.objects.count(), 2)

    def test_relevo_temporal_cobra_sin_custodia_ni_transferencia_y_respeta_arqueo_y_permisos(self):
        jornada = self.abrir("0.00")
        registro = self.registrar(nombres="Relevo temporal ficticio")
        self.pago(registro, "10.00", actor=self.caja)
        self.pago(registro, "10.00", actor=self.tercero)
        self.assertIsNone(custodia_actual(jornada))
        self.assertEqual(EventoCustodiaCaja.objects.count(), 0)
        self.assertEqual(MovimientoCaja.objects.count(), 2)
        for actor in (self.direccion, self.tecnico, self.ordinario):
            with self.assertRaises(PermissionDenied): self.pago(registro, actor=actor)
        registrar_arqueo(actor=self.caja, jornada=jornada, desglose=cantidades_para_arqueo_pruebas("20.00"), token_operacion=uuid.uuid4(), confirmado=True)
        with self.assertRaises(ValidationError): self.pago(registro)
        self.assertEqual(MovimientoCaja.objects.count(), 2)
