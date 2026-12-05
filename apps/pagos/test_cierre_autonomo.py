"""Cinco escenarios de cierre autónomo, exclusivamente en bases aisladas."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import models
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal
from . import test_caja as apoyo
from .caja_models import ArqueoCaja, JornadaCaja, MovimientoCaja
from .caja_policy import puede_abrir_caja, puede_cerrar_caja
from .caja_services import cerrar_caja, iniciar_arqueo_cierre, resumen_jornada, solicitar_cierre_caja
from .custodia_services import iniciar_control, confirmar_control
from .testing import cantidades_para_arqueo_pruebas


class CierreAutonomoTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from apps.core.role_catalog import DIRECTION, SECRETARIAT, ACADEMIC_COORDINATION
        for nombre, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT), ("otra_caja", SECRETARIAT), ("coordinacion", ACADEMIC_COORDINATION)):
            actor = get_user_model().objects.create_user(username="autonomo_ficticio_" + nombre)
            actor.groups.add(Group.objects.get(name=rol)); setattr(cls, nombre, actor)
        for actor in (cls.caja, cls.otra_caja):
            for tipo in ("INSCRIPCION", "MENSUALIDAD"):
                habilitar_caja_personal(actor=cls.direccion, objetivo_pk=actor.pk, habilitada=True, tipo_cobro=tipo)

    abrir = apoyo.CajaCompartidaTests.abrir
    contar = apoyo.CajaCompartidaTests.contar
    cobrar = apoyo.CajaCompartidaTests.cobrar
    preinscribir = apoyo.CajaCompartidaTests.preinscribir

    def test_cajero_abre_inicia_y_cierra_por_post_sin_direccion(self):
        for actor in (self.direccion, self.coordinacion, self.ordinario, self.tecnico):
            self.assertFalse(puede_abrir_caja(actor)); self.assertFalse(puede_cerrar_caja(actor))
        client = Client(enforce_csrf_checks=True); client.force_login(self.caja)
        def post(url, datos):
            return client.post(url, {**datos, "csrfmiddlewaretoken": client.cookies["csrftoken"].value})
        url = reverse("pagos:caja_abrir"); r = client.get(url)
        datos = {"token_operacion": r.context["form"]["token_operacion"].value(), "fondo_inicial": "0.00", "confirmado": "on"}
        self.assertEqual(post(url, datos).status_code, 302); self.assertEqual(post(url, datos).status_code, 302)
        jornada = JornadaCaja.objects.get(); self.assertEqual(jornada.abierta_por_id, self.caja.pk)
        arqueo_url = reverse("pagos:caja_arqueo", args=[jornada.pk]); r = client.get(arqueo_url)
        jornada.refresh_from_db(); self.assertEqual(jornada.estado, "ABIERTA")
        datos = {**cantidades_para_arqueo_pruebas("0.00"),
                 "token_operacion": r.context["form"]["token_operacion"].value()}
        self.assertEqual(post(arqueo_url, datos).status_code, 302)
        jornada.refresh_from_db(); self.assertEqual(jornada.estado, "EN_ARQUEO")
        with self.assertRaises(ValidationError): self.cobrar(self.preinscribir(), "1.00")
        revision = client.get(reverse("pagos:caja_revision", args=[jornada.pk]))
        self.assertContains(revision, "Cierre pendiente de aprobación")
        cierre = reverse("pagos:caja_cerrar", args=[jornada.pk])
        self.assertEqual(client.get(cierre).status_code, 405)
        self.assertEqual(client.post(cierre, {}).status_code, 403)
        jornada.refresh_from_db(); self.assertEqual(jornada.estado, "EN_ARQUEO")
        client.force_login(self.direccion)
        decision_url = reverse("pagos:caja_resolver_cierre", args=[jornada.pk]); decision = client.get(decision_url)
        self.assertEqual(post(decision_url, {"token_operacion": decision.context["form"]["token_operacion"].value(), "decision": "APROBAR", "confirmado": "on"}).status_code, 302)
        jornada.refresh_from_db(); self.assertEqual(jornada.estado, "CERRADA"); self.assertFalse(jornada.cierre_autonomo)
        self.assertEqual(jornada.cerrada_por_id, self.direccion.pk); self.assertEqual(MovimientoCaja.objects.count(), 0)
        client.force_login(self.caja)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False, tipo_cobro="MENSUALIDAD")
        self.assertEqual(client.get(url).status_code, 403)

    def test_mismo_empleado_conserva_auditoria_ultimo_arqueo_e_idempotencia(self):
        jornada = self.abrir(fondo="100.00"); registro = self.preinscribir(); self.cobrar(registro, "50.00")
        primero = self.contar(jornada, "150.00"); anterior = ArqueoCaja.objects.filter(pk=primero.pk).values().get()
        ultimo = self.contar(jornada, "150.00")
        with self.assertRaises(ValidationError): solicitar_cierre_caja(actor=self.caja, jornada=jornada, confirmado=True, arqueo_revisado=primero.identificador, token_operacion=uuid.uuid4())
        with self.assertRaises(PermissionDenied): cerrar_caja(actor=self.caja, jornada=jornada, confirmado=True)
        solicitud, _ = solicitar_cierre_caja(actor=self.caja, jornada=jornada, confirmado=True,
            arqueo_revisado=ultimo.identificador, token_operacion=uuid.uuid4())
        cerrada = cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            arqueo_revisado=ultimo.identificador, solicitud=solicitud.identificador)
        self.assertNotEqual(cerrada.arqueo_cierre.contado_por_id, cerrada.cerrada_por_id)
        evidencia = JornadaCaja.objects.filter(pk=jornada.pk).values().get()
        repetida = cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            arqueo_revisado=ultimo.identificador, solicitud=solicitud.identificador)
        self.assertEqual(repetida.fecha_cierre, cerrada.fecha_cierre)
        self.assertEqual(JornadaCaja.objects.filter(pk=jornada.pk).values().get(), evidencia)
        self.assertEqual(ArqueoCaja.objects.filter(pk=primero.pk).values().get(), anterior)
        self.assertEqual(len(cerrada.resumen_cierre["arqueo"]["denominaciones"]), 9)
        self.assertEqual(cerrada.resumen_cierre["modalidad_cierre"], "SUPERVISADO")
        with self.assertRaises(PermissionDenied): cerrar_caja(actor=self.otra_caja, jornada=jornada, confirmado=True, arqueo_revisado=ultimo.identificador)
        with self.assertRaises(ValidationError): self.abrir(fondo="0.00")
        segunda = self.abrir(fondo="150.00", confirmar_excepcional=True, motivo_excepcional="Nueva jornada ficticia tras cierre supervisado")
        self.assertEqual(segunda.secuencia, 2); self.assertEqual(segunda.fondo_inicial, Decimal("150.00"))

    def test_diferencia_justificada_cierra_y_queda_visible_sin_modificar_saldos(self):
        jornada = self.abrir(fondo="100.00"); registro = self.preinscribir(); pago, _ = self.cobrar(registro, "50.00")
        original = MovimientoCaja.objects.values().get(); arqueo = self.contar(jornada, "140.00", observaciones="Faltante ficticio explicado y registrado")
        with self.assertRaises(PermissionDenied): cerrar_caja(actor=self.caja, jornada=jornada, confirmado=True, arqueo_revisado=arqueo.identificador)
        observaciones = "Confirmo el faltante ficticio para supervisión posterior"
        solicitud, _ = solicitar_cierre_caja(actor=self.caja, jornada=jornada, confirmado=True,
            arqueo_revisado=arqueo.identificador, confirmar_incidencias=True,
            observaciones=observaciones, token_operacion=uuid.uuid4())
        cerrada = cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            arqueo_revisado=arqueo.identificador, solicitud=solicitud.identificador,
            confirmar_incidencias=True, observaciones=observaciones)
        self.assertEqual(cerrada.arqueo_cierre.diferencia, Decimal("-10.00")); self.assertEqual(MovimientoCaja.objects.values().get(), original)
        self.assertEqual(resumen_jornada(actor=self.caja, jornada=cerrada)["efectivo_esperado"], Decimal("150.00"))
        from .services import resumen_inscripcion
        self.assertEqual(resumen_inscripcion(registro)["saldo"], Decimal("200.00"))
        self.client.force_login(self.direccion)
        r = self.client.get(reverse("core:dashboard")); self.assertTrue(r.context["indicadores"]["caja"]["cierre_con_incidencias"])
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, "Aprobado por supervisor"); self.assertContains(reporte, self.direccion.username); self.assertContains(reporte, cerrada.observaciones_cierre)

    def test_direccion_realiza_sorpresivo_sin_cobrar_y_revalida_el_corte(self):
        jornada = self.abrir(fondo="100.00"); registro = self.preinscribir()
        control, _ = iniciar_control(actor=self.direccion, jornada=jornada, token_operacion=uuid.uuid4())
        self.assertTrue(control.control_sorpresivo); self.cobrar(registro, "20.00", actor=self.otra_caja)
        with self.assertRaises(ValidationError): confirmar_control(actor=self.direccion, operacion=control, desglose=cantidades_para_arqueo_pruebas("100.00"), confirmado=True, token_operacion=uuid.uuid4())
        control.refresh_from_db(); self.assertEqual(control.estado, "INVALIDADA")
        nuevo, _ = iniciar_control(actor=self.direccion, jornada=jornada, token_operacion=uuid.uuid4())
        confirmar_control(actor=self.direccion, operacion=nuevo, desglose=cantidades_para_arqueo_pruebas("119.00"), observaciones="Diferencia ficticia para investigación posterior", confirmado=True, token_operacion=uuid.uuid4())
        jornada.refresh_from_db(); self.assertEqual(jornada.estado, "ABIERTA"); self.assertEqual(MovimientoCaja.objects.count(), 1)
        self.client.force_login(self.direccion)
        reporte = self.client.get(reverse("pagos:caja_operacion_reporte", args=[nuevo.identificador]))
        self.assertContains(reporte, "Arqueo sorpresivo"); self.assertTemplateUsed(reporte, "includes/encabezado_institucional.html")
        with self.assertRaises(PermissionDenied): iniciar_arqueo_cierre(actor=self.direccion, jornada=jornada, confirmado=True)
        with self.assertRaises(PermissionDenied): self.cobrar(registro, "1.00", actor=self.direccion)
        self.cobrar(registro, "1.00", actor=self.otra_caja)
        self.assertEqual(MovimientoCaja.objects.count(), 2)

    def test_jornada_antigua_y_cierre_aprobado_conservan_historia(self):
        antes = timezone.now() - timedelta(days=3)
        with patch("django.utils.timezone.now", return_value=antes):
            historica = self.abrir(fondo="100.00")
            arqueo = self.contar(historica, "100.00")
        # Fila de un cierre de la política anterior, sin atribuir una nueva aprobación.
        from .caja_services import MONTOS_RESUMEN
        snapshot = {campo: "100.00" if campo in ("fondo_inicial", "efectivo_esperado") else "0.00" for campo in MONTOS_RESUMEN}
        snapshot["version"] = 1
        models.QuerySet(model=JornadaCaja).filter(pk=historica.pk).update(estado="CERRADA", cerrada_por=self.direccion, fecha_cierre=antes, arqueo_cierre=arqueo, resumen_cierre=snapshot)
        fila_cerrada = JornadaCaja.objects.filter(pk=historica.pk).values().get()
        with patch("django.utils.timezone.now", return_value=antes + timedelta(days=1)):
            antigua = self.abrir(fondo="100.00")
            original = ArqueoCaja(jornada=antigua, version=1, token_operacion=uuid.uuid4(), contado_por=self.direccion, total_contado=Decimal("100.00"), fondo_inicial=Decimal("100.00"), ingresos_brutos=0, importe_reversiones=0, neto_academico=0, por_conciliar=0, efectivo_esperado=Decimal("100.00"), diferencia=0)
            models.Model.save(original, force_insert=True)
            models.QuerySet(model=JornadaCaja).filter(pk=antigua.pk).update(estado="EN_ARQUEO")
        anterior = ArqueoCaja.objects.filter(pk=original.pk).values().get()
        self.client.force_login(self.caja)
        url = reverse("pagos:caja_revision", args=[antigua.pk]); respuesta = self.client.get(url)
        self.assertContains(respuesta, "Arqueo registrado sin solicitud")
        self.client.force_login(self.direccion)
        reporte_historico = self.client.get(reverse("pagos:caja_reporte", args=[antigua.pk]))
        self.assertContains(reporte_historico, self.direccion.username)
        self.assertContains(reporte_historico, "sin desglose")
        self.client.force_login(self.caja)
        form = self.client.get(url).context["form"]
        datos = {"token_operacion": form["token_operacion"].value(), "arqueo_revisado": form["arqueo_revisado"].value(), "confirmado": "on"}
        cierre_url = reverse("pagos:caja_cerrar", args=[antigua.pk])
        self.assertEqual(self.client.post(cierre_url, datos).status_code, 200)
        datos["motivo_fuera_fecha"] = "Resolución ficticia de jornada anterior tras verificar efectivo y movimientos"
        ahora = timezone.now(); self.assertEqual(self.client.post(cierre_url, datos).status_code, 302)
        antigua.refresh_from_db(); self.assertEqual(antigua.estado, "EN_ARQUEO")
        solicitud = antigua.solicitudes_cierre.get(estado="PENDIENTE")
        with self.assertRaises(PermissionDenied):
            cerrar_caja(actor=self.direccion, jornada=antigua, confirmado=True,
                arqueo_revisado=original.identificador, solicitud=solicitud.identificador,
                motivo_fuera_fecha=datos["motivo_fuera_fecha"])
        self.coordinacion.user_permissions.add(Permission.objects.get(codename="aprobar_cierre_caja"))
        with self.assertRaises(ValidationError):
            cerrar_caja(actor=self.coordinacion, jornada=antigua, confirmado=True,
                arqueo_revisado=original.identificador, solicitud=solicitud.identificador,
                motivo_fuera_fecha=datos["motivo_fuera_fecha"])
        motivo_aprobacion = "Coordinación verificó la jornada anterior antes de aprobarla"
        cerrar_caja(actor=self.coordinacion, jornada=antigua, confirmado=True,
            arqueo_revisado=original.identificador, solicitud=solicitud.identificador,
            motivo_fuera_fecha=datos["motivo_fuera_fecha"],
            motivo_aprobacion_fuera_fecha=motivo_aprobacion)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.motivo_fuera_fecha, datos["motivo_fuera_fecha"])
        self.assertEqual(solicitud.motivo_decision, motivo_aprobacion)
        antigua.refresh_from_db(); self.assertFalse(antigua.cierre_autonomo)
        self.assertEqual(antigua.motivo_fuera_fecha, datos["motivo_fuera_fecha"])
        self.assertGreaterEqual(antigua.fecha_cierre, ahora); self.assertEqual(antigua.arqueo_cierre.contado_por_id, self.direccion.pk)
        self.assertEqual(antigua.cerrada_por_id, self.coordinacion.pk); self.assertEqual(ArqueoCaja.objects.filter(pk=original.pk).values().get(), anterior)
        self.assertEqual(JornadaCaja.objects.filter(pk=historica.pk).values().get(), fila_cerrada)
        # El encabezado histórico conserva el significado de la aprobación anterior.
        self.client.force_login(self.direccion)
        self.assertContains(self.client.get(reverse("pagos:caja_reporte", args=[historica.pk])), "Aprobado por Dirección (histórico)")
