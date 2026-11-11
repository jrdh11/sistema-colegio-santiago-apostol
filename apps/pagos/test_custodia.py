"""Ocho escenarios de control y custodia; solo datos ficticios aislados."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal

from .caja_models import ArqueoCaja, JornadaCaja, MovimientoCaja
from .caja_services import abrir_caja, cerrar_caja, registrar_arqueo, resumen_jornada
from .custodia_models import (
    DetalleDenominacionConteo, EventoCustodiaCaja, HistorialOperacionCaja,
    OperacionConteoCaja,
)
from .custodia_services import (
    cancelar_entrega, confirmar_control, confirmar_recepcion,
    confirmar_salida_entrega, custodia_actual, inicializar_custodia,
    iniciar_control, iniciar_entrega,
)
from .denominaciones import DENOMINACIONES, DENOMINACIONES_HISTORICAS
from .models import PagoInscripcion
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import cantidades_para_arqueo_pruebas


class ControlCustodiaTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (
            ("direccion", DIRECTION), ("caja", SECRETARIAT),
            ("receptor", SECRETARIAT), ("tercero", SECRETARIAT),
            ("sin_habilitacion", SECRETARIAT), ("coordinacion", ACADEMIC_COORDINATION),
        ):
            cuenta = get_user_model().objects.create_user(username=f"custodia_ficticia_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        for cuenta in (cls.caja, cls.receptor, cls.tercero):
            habilitar_caja_personal(
                actor=cls.direccion, objetivo_pk=cuenta.pk,
                habilitada=True, tipo_cobro="INSCRIPCION",
            )

    def setUp(self):
        super().setUp()
        self.instante = timezone.make_aware(datetime.combine(timezone.localdate(), time(10)))
        reloj = patch("django.utils.timezone.now", return_value=self.instante)
        reloj.start()
        self.addCleanup(reloj.stop)
        self.emisor_http, self.receptor_http, self.tercero_http = Client(), Client(), Client()
        for cliente, actor in (
            (self.emisor_http, self.caja), (self.receptor_http, self.receptor),
            (self.tercero_http, self.tercero),
        ):
            cliente.force_login(actor)

    def abrir(self, fondo="386.75"):
        return abrir_caja(
            actor=self.caja, fondo_inicial=fondo,
            token_operacion=uuid.uuid4(), confirmado=True,
        )[0]

    def control(self, jornada, actor=None):
        return iniciar_control(actor=actor or self.caja, jornada=jornada, token_operacion=uuid.uuid4())[0]

    def contar_control(self, operacion, monto="386.75", **cambios):
        datos = {
            "actor": self.caja, "operacion": operacion,
            "desglose": cantidades_para_arqueo_pruebas(monto),
            "token_operacion": uuid.uuid4(), "confirmado": True,
        }
        datos.update(cambios)
        return confirmar_control(**datos)

    def inicializar(self, jornada, **cambios):
        datos = {
            "actor": self.direccion, "jornada": jornada, "responsable": self.caja,
            "motivo": "Asignación inicial ficticia, sin reconstruir hechos anteriores.",
            "token_operacion": uuid.uuid4(), "confirmado": True,
        }
        datos.update(cambios)
        return inicializar_custodia(**datos)

    def entrega(self, jornada, **cambios):
        datos = {
            "actor": self.caja, "jornada": jornada, "receptor": self.receptor,
            "token_operacion": uuid.uuid4(), "confirmado": True,
            "sesion_clave": self.emisor_http.session.session_key,
        }
        datos.update(cambios)
        return iniciar_entrega(**datos)

    def salida(self, operacion, monto="386.75", **cambios):
        datos = {
            "actor": self.caja, "operacion": operacion,
            "desglose": cantidades_para_arqueo_pruebas(monto),
            "token_operacion": uuid.uuid4(), "confirmado": True,
            "sesion_clave": self.emisor_http.session.session_key,
        }
        datos.update(cambios)
        return confirmar_salida_entrega(**datos)

    def recibir(self, operacion, **cambios):
        datos = {
            "actor": self.receptor, "operacion": operacion,
            "token_operacion": uuid.uuid4(), "confirmado": True,
            "sesion_clave": self.receptor_http.session.session_key,
        }
        datos.update(cambios)
        return confirmar_recepcion(**datos)

    def preinscribir(self):
        self.client.force_login(self.registrador)
        return self.registrar(nombres="Estudiante ficticio de control de custodia")

    def cobrar(self, inscripcion, monto="100.00"):
        return confirmar_pago(
            actor=self.caja, inscripcion=inscripcion, monto=monto,
            token_operacion=uuid.uuid4(), confirmado=True,
        )

    def test_control_nueve_denominaciones_sin_cierre_ni_movimientos(self):
        jornada = self.abrir()
        original = (jornada.fecha_apertura, jornada.fondo_inicial, jornada.abierta_por_id)
        operacion = self.control(jornada)
        cantidades = {denominacion.campo: 1 for denominacion in DENOMINACIONES}
        confirmado, creado = self.contar_control(operacion, desglose=cantidades)
        self.assertTrue(creado)
        self.assertEqual(confirmado.estado, "CONFIRMADA")
        self.assertEqual(confirmado.tipo, "CONTROL")
        self.assertEqual(confirmado.total_contado, Decimal("386.75"))
        self.assertEqual(confirmado.efectivo_esperado, Decimal("386.75"))
        self.assertEqual(confirmado.diferencia, Decimal("0.00"))
        self.assertEqual(confirmado.denominaciones.count(), 9)
        self.assertEqual(set(confirmado.denominaciones.filter(denominacion=1).values_list("tipo", flat=True)), {"MONEDA"})
        self.assertTrue(confirmado.corte_huella)
        self.assertTrue(confirmado.corte)
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "ABIERTA")
        self.assertEqual((jornada.fecha_apertura, jornada.fondo_inicial, jornada.abierta_por_id), original)
        self.assertEqual(ArqueoCaja.objects.count(), 0)
        self.assertEqual(MovimientoCaja.objects.count(), 0)
        registro = self.preinscribir()
        self.cobrar(registro)
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        self.assertEqual(confirmado.efectivo_esperado, Decimal("386.75"))

    def test_control_historico_trece_denominaciones_sigue_legible(self):
        jornada = self.abrir()
        operacion = self.control(jornada)
        token = uuid.uuid4()
        self.contar_control(operacion, token_operacion=token)
        # Fila sintética del esquema anterior; no existe ruta operativa para editar evidencia.
        models.QuerySet(model=DetalleDenominacionConteo).filter(operacion=operacion).delete()
        models.QuerySet(model=OperacionConteoCaja).filter(pk=operacion.pk).update(
            total_contado=Decimal("387.91"), diferencia=Decimal("1.16"),
            observaciones="Sobrante histórico ficticio de Q1.16.",
        )
        for denominacion in DENOMINACIONES_HISTORICAS:
            models.Model.save(DetalleDenominacionConteo(
                operacion=operacion, tipo=denominacion.tipo,
                denominacion=denominacion.valor, cantidad=1,
            ), force_insert=True)
        operacion.refresh_from_db()
        self.assertEqual(operacion.validar_desglose(exigir=True)["moneda_001"], 1)
        self.assertEqual(operacion.totales_denominaciones["total"], Decimal("387.91"))
        self.assertEqual(sum(len(grupo["filas"]) for grupo in operacion.grupos_denominaciones), 13)
        repetido, creado = self.contar_control(
            operacion, desglose={d.campo: 1 for d in DENOMINACIONES_HISTORICAS},
            token_operacion=token, observaciones=operacion.observaciones,
        )
        self.assertFalse(creado)
        self.assertEqual(repetido.pk, operacion.pk)

    def test_control_validacion_diferencias_atomicidad_y_evidencia_inmutable(self):
        jornada = self.abrir()
        operacion = self.control(jornada)
        for desglose in ({"moneda_001": -1}, {"billete_1": "1.0"}, {"billete_500": 1}):
            with self.subTest(desglose=desglose), self.assertRaises(ValidationError):
                self.contar_control(operacion, desglose=desglose)
        with self.assertRaises(ValidationError):
            self.contar_control(operacion, monto="386.50")
        self.assertFalse(operacion.denominaciones.exists())
        guardar = DetalleDenominacionConteo.save
        vistos = []

        def fallo(detalle, *args, **kwargs):
            resultado = guardar(detalle, *args, **kwargs)
            vistos.append(detalle.pk)
            if len(vistos) == 3:
                raise RuntimeError("Fallo transaccional ficticio")
            return resultado

        with patch.object(DetalleDenominacionConteo, "save", new=fallo), self.assertRaises(RuntimeError):
            self.contar_control(operacion)
        operacion.refresh_from_db()
        self.assertEqual(operacion.estado, "BORRADOR")
        self.assertFalse(operacion.denominaciones.exists())
        confirmado, _ = self.contar_control(operacion, monto="386.50", observaciones="Faltante ficticio de Q0.25.")
        self.assertEqual(confirmado.diferencia, Decimal("-0.25"))
        otro = self.control(jornada)
        sobrante, _ = self.contar_control(otro, monto="387.00", observaciones="Sobrante ficticio de Q0.25.")
        self.assertEqual(sobrante.diferencia, Decimal("0.25"))
        for evidencia, campo, valor in (
            (confirmado, "observaciones", "Edición ordinaria no autorizada"),
            (confirmado.denominaciones.first(), "cantidad", 100),
            (confirmado.historial.first(), "motivo", "Edición ordinaria no autorizada"),
        ):
            setattr(evidencia, campo, valor)
            with self.subTest(modelo=type(evidencia).__name__), self.assertRaises(ValidationError):
                evidencia.save()
            with self.assertRaises(ValidationError):
                evidencia.delete()
        self.assertEqual(confirmado.denominaciones.count(), 9)
        self.assertFalse(ArqueoCaja.objects.exists())

    def test_cobro_entre_corte_y_conteo_invalida_control_y_exige_nuevo_corte(self):
        jornada = self.abrir()
        registro = self.preinscribir()
        anterior = self.control(jornada)
        self.cobrar(registro)
        with self.assertRaises(ValidationError):
            self.contar_control(anterior)
        anterior.refresh_from_db()
        self.assertEqual(anterior.estado, "INVALIDADA")
        self.assertTrue(anterior.historial.filter(estado_nuevo="INVALIDADA").exists())
        self.assertFalse(anterior.denominaciones.exists())
        vigente = self.control(jornada)
        self.assertNotEqual(vigente.corte_huella, anterior.corte_huella)
        confirmado, _ = self.contar_control(vigente, monto="486.75")
        self.assertEqual(confirmado.efectivo_esperado, Decimal("486.75"))
        self.assertEqual(confirmado.diferencia, Decimal("0.00"))
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "ABIERTA")

    def test_custodia_inicial_explicita_sin_asignar_historia_ni_modificar_jornada(self):
        jornada = self.abrir()
        originales = JornadaCaja.objects.values().get(pk=jornada.pk)
        self.assertIsNone(custodia_actual(jornada))
        self.assertFalse(EventoCustodiaCaja.objects.exists())
        with self.assertRaises(PermissionDenied):
            self.inicializar(jornada, actor=self.caja)
        with self.assertRaises((PermissionDenied, ValidationError)):
            self.inicializar(jornada, responsable=self.direccion)
        token = uuid.uuid4()
        evento, creado = self.inicializar(jornada, token_operacion=token)
        repetido, otro = self.inicializar(jornada, token_operacion=token)
        self.assertTrue(creado)
        self.assertFalse(otro)
        self.assertEqual(evento.pk, repetido.pk)
        self.assertEqual(evento.tipo, "INICIALIZACION")
        self.assertEqual(evento.responsable_id, self.caja.pk)
        self.assertEqual(evento.registrado_por_id, self.direccion.pk)
        self.assertIsNone(evento.operacion_id)
        self.assertIsNone(evento.anterior_id)
        self.assertEqual(custodia_actual(jornada).pk, evento.pk)
        self.assertEqual(JornadaCaja.objects.values().get(pk=jornada.pk), originales)
        self.assertFalse(OperacionConteoCaja.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_entrega_total_confirmada_por_dos_usuarios_y_sesiones_independientes(self):
        jornada = self.abrir()
        inicial, _ = self.inicializar(jornada)
        with self.assertRaises((PermissionDenied, ValidationError)):
            self.entrega(jornada, receptor=self.caja)
        operacion, _ = self.entrega(jornada)
        with self.assertRaises((PermissionDenied, ValidationError)):
            self.recibir(operacion)
        pendiente, _ = self.salida(operacion)
        self.assertEqual(pendiente.estado, "PENDIENTE")
        self.assertEqual(custodia_actual(jornada).pk, inicial.pk)
        for cambios in (
            {"actor": self.caja, "sesion_clave": self.emisor_http.session.session_key},
            {"actor": self.tercero, "sesion_clave": self.tercero_http.session.session_key},
            {"sesion_clave": self.emisor_http.session.session_key},
        ):
            with self.subTest(cambios=list(cambios)), self.assertRaises((PermissionDenied, ValidationError)):
                self.recibir(pendiente, **cambios)
        token = uuid.uuid4()
        final, creado = self.recibir(pendiente, token_operacion=token)
        repetida, otro = self.recibir(pendiente, token_operacion=token)
        self.assertTrue(creado)
        self.assertFalse(otro)
        self.assertEqual(final.pk, repetida.pk)
        self.assertEqual(final.estado, "CONFIRMADA")
        self.assertEqual(final.total_contado, Decimal("386.75"))
        self.assertEqual(final.diferencia, Decimal("0.00"))
        self.assertTrue(final.fecha_salida)
        self.assertTrue(final.fecha_recepcion)
        self.assertNotEqual(final.huella_sesion_salida, final.huella_sesion_recepcion)
        self.assertEqual(final.denominaciones.count(), 9)
        actual = custodia_actual(jornada)
        self.assertEqual(actual.responsable_id, self.receptor.pk)
        self.assertEqual(actual.anterior_id, inicial.pk)
        self.assertEqual(actual.operacion_id, final.pk)
        self.assertEqual(EventoCustodiaCaja.objects.count(), 2)
        self.assertFalse(MovimientoCaja.objects.exists())
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "ABIERTA")

    @override_settings(CSA_CAJA_ENTREGA_MINUTOS=1)
    def test_entrega_pendiente_reserva_cancelacion_y_caducidad_reanudan_cobros(self):
        jornada = self.abrir()
        registro = self.preinscribir()
        self.inicializar(jornada)
        operacion, _ = self.entrega(jornada)
        self.cobrar(registro, "50.00")
        self.assertTrue(PagoInscripcion.objects.exists())
        self.assertTrue(MovimientoCaja.objects.exists())
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        with self.assertRaises(ValidationError):
            registrar_arqueo(actor=self.caja, jornada=jornada, desglose=cantidades_para_arqueo_pruebas("386.75"), token_operacion=uuid.uuid4(), confirmado=True)
        with self.assertRaises(ValidationError):
            cancelar_entrega(actor=self.direccion, operacion=operacion, motivo="", token_operacion=uuid.uuid4(), confirmado=True)
        cancelada, _ = cancelar_entrega(
            actor=self.direccion, operacion=operacion, motivo="Transferencia ficticia suspendida.",
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        self.assertEqual(cancelada.estado, "CANCELADA")
        self.assertTrue(cancelada.historial.filter(estado_nuevo="CANCELADA").exists())
        self.cobrar(registro, "50.00")
        caduca, _ = self.entrega(jornada)
        self.salida(caduca, monto="486.75")
        with patch("django.utils.timezone.now", return_value=self.instante + timedelta(minutes=2)):
            self.cobrar(registro, "50.00")
            with self.assertRaises(ValidationError):
                self.recibir(caduca)
        caduca.refresh_from_db()
        self.assertEqual(caduca.estado, "CADUCADA")
        self.assertTrue(caduca.historial.filter(estado_nuevo="CADUCADA").exists())
        self.assertEqual(custodia_actual(jornada).responsable_id, self.caja.pk)
        self.assertEqual(MovimientoCaja.objects.count(), 3)
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"], Decimal("536.75"))

    def test_permisos_csrf_sesiones_vigentes_e_idempotencia_de_control(self):
        jornada = self.abrir()
        for actor in (self.sin_habilitacion, self.coordinacion, self.tecnico):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                self.control(jornada, actor=actor)
        control_direccion = self.control(jornada, actor=self.direccion)
        self.assertEqual(control_direccion.iniciado_por_id, self.direccion.pk)
        self.inicializar(jornada)
        with self.assertRaises(PermissionDenied):
            self.entrega(jornada, actor=self.direccion)
        with self.assertRaises((PermissionDenied, ValidationError)):
            self.entrega(jornada, sesion_clave="sesion-inexistente-ficticia")
        seguro = Client(enforce_csrf_checks=True)
        seguro.force_login(self.caja)
        self.assertEqual(seguro.post(reverse("pagos:caja_control_iniciar", args=[jornada.pk]), {"confirmado": "on", "token_operacion": uuid.uuid4()}).status_code, 403)
        operacion = self.control(jornada)
        token = uuid.uuid4()
        datos = {"token_operacion": token}
        registrado, creado = self.contar_control(operacion, **datos)
        repetido, otro = self.contar_control(operacion, **datos)
        self.assertTrue(creado)
        self.assertFalse(otro)
        self.assertEqual(registrado.pk, repetido.pk)
        with self.assertRaises(ValidationError):
            self.contar_control(operacion, desglose={"billete_200": 1, "moneda_001": 18791}, token_operacion=token)
        self.assertEqual(registrado.denominaciones.count(), 9)
        self.caja.is_active = False
        self.caja.save(update_fields=("is_active",))
        with self.assertRaises(PermissionDenied):
            self.control(jornada)
        self.assertEqual(self.direccion.user_permissions.count(), 0)

    def test_historial_reporte_y_arqueo_final_conservan_su_procedimiento(self):
        jornada = self.abrir()
        inicial, _ = self.inicializar(jornada)
        control = self.control(jornada)
        self.contar_control(control)
        entrega, _ = self.entrega(jornada)
        evidencias = (OperacionConteoCaja.objects.count(), HistorialOperacionCaja.objects.count())
        estado_tercero = self.tercero_http.get(reverse("pagos:caja_estado"))
        self.assertEqual(estado_tercero.status_code, 200)
        self.assertContains(estado_tercero, "Entrega de custodia pendiente. Los cobros continúan habilitados")
        self.assertContains(estado_tercero, "caducar a las " + timezone.localtime(entrega.vence_en).strftime("%H:%M"))
        self.assertNotContains(estado_tercero, str(entrega.identificador))
        self.assertNotContains(estado_tercero, str(control.identificador))
        self.assertNotContains(estado_tercero, self.receptor.username)
        self.assertNotContains(estado_tercero, "Revisar entrega")
        self.assertNotContains(estado_tercero, "Controles intermedios y entregas de custodia")
        for ruta in ("pagos:caja_control_iniciar", "pagos:caja_entrega_iniciar", "pagos:caja_arqueo"):
            self.assertNotContains(estado_tercero, 'href="' + reverse(ruta, args=[jornada.pk]) + '"')
        self.assertEqual(self.tercero_http.get(reverse("pagos:caja_operacion", args=[entrega.identificador])).status_code, 404)
        self.client.force_login(self.direccion)
        estado_direccion = self.client.get(reverse("pagos:caja_estado"))
        self.assertEqual(estado_direccion.status_code, 200)
        self.assertContains(estado_direccion, "Inicialización autorizada de custodia")
        self.assertContains(estado_direccion, "Autoridad que registró")
        self.assertContains(estado_direccion, self.direccion.username)
        self.assertContains(estado_direccion, inicial.motivo)
        self.assertContains(estado_direccion, reverse("pagos:caja_operacion", args=[entrega.identificador]))
        self.assertEqual((OperacionConteoCaja.objects.count(), HistorialOperacionCaja.objects.count()), evidencias)
        self.salida(entrega)
        self.recibir(entrega)
        self.client.force_login(self.direccion)
        reporte = self.client.get(reverse("pagos:caja_operacion_reporte", args=[entrega.identificador]))
        self.assertEqual(reporte.status_code, 200)
        self.assertContains(reporte, "Colegio Santiago Apóstol")
        self.assertContains(reporte, "Entrega de custodia")
        self.assertContains(reporte, "Billetes")
        self.assertContains(reporte, "Monedas")
        self.assertIn("no-store", reporte.headers.get("Cache-Control", ""))
        self.tercero_http.force_login(self.tercero)
        self.assertIn(self.tercero_http.get(reverse("pagos:caja_operacion_reporte", args=[entrega.identificador])).status_code, (403, 404))
        final, _ = registrar_arqueo(
            actor=self.receptor, jornada=jornada, desglose=cantidades_para_arqueo_pruebas("386.75"),
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        with self.assertRaises(ValidationError):
            self.control(jornada)
        from .caja_services import solicitar_cierre_caja
        solicitud, _ = solicitar_cierre_caja(actor=self.receptor, jornada=jornada, confirmado=True,
            arqueo_revisado=final.identificador, token_operacion=uuid.uuid4())
        cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            arqueo_revisado=final.identificador, solicitud=solicitud.identificador)
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "CERRADA")
        self.assertEqual(ArqueoCaja.objects.count(), 1)
        self.assertEqual(final.denominaciones.count(), 9)
        self.assertEqual(OperacionConteoCaja.objects.filter(estado="CONFIRMADA").count(), 2)
        self.assertFalse(MovimientoCaja.objects.exists())
        request = RequestFactory().get("/admin/")
        request.user = self.tecnico
        for modelo in (OperacionConteoCaja, DetalleDenominacionConteo, HistorialOperacionCaja, EventoCustodiaCaja):
            administrador = admin.site._registry[modelo]
            self.assertFalse(administrador.has_add_permission(request))
            self.assertFalse(administrador.has_change_permission(request))
            self.assertFalse(administrador.has_delete_permission(request))
