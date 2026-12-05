"""Ocho escenarios de caja compartida con datos exclusivamente de pruebas."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase, imagen_ficticia
from apps.usuarios.personal_services import habilitar_caja_personal

from .anulacion_services import aprobar_anulacion, crear_solicitud_anulacion, ejecutar_anulacion
from .caja_models import ArqueoCaja, CajaInstitucional, JornadaCaja, MovimientoCaja
from .caja_services import abrir_caja, cerrar_caja, registrar_arqueo, resumen_jornada, solicitar_cierre_caja
from .caja_control_models import SolicitudCierreCaja
from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import confirmar_pago_mensualidad
from .testing_historico import solicitud_historica, aprobacion_historica, abono_historico
from .models import PagoInscripcion
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import cantidades_para_arqueo_pruebas


class CajaCompartidaTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION), ("caja", SECRETARIAT), ("otra_caja", SECRETARIAT)):
            cuenta = get_user_model().objects.create_user(username=f"caja_ficticia_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        for cuenta in (cls.caja, cls.otra_caja):
            for tipo in ("INSCRIPCION", "MENSUALIDAD"):
                habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cuenta.pk, habilitada=True, tipo_cobro=tipo, permitir_anulaciones=True)

    def abrir(self, actor=None, fondo="50.00", token=None, **extra):
        return abrir_caja(actor=actor or self.caja, fondo_inicial=Decimal(fondo), token_operacion=token or uuid.uuid4(), confirmado=True, **extra)[0]

    def preinscribir(self):
        self.client.force_login(self.registrador)
        return self.registrar(nombres=f"Estudiante Caja ficticio {Inscripcion.objects.count() + 1}")

    def cobrar(self, inscripcion, monto="250.00", actor=None, token=None):
        return confirmar_pago(actor=actor or self.caja, inscripcion=inscripcion, monto=monto, token_operacion=token or uuid.uuid4(), confirmado=True)

    def contar(self, jornada, monto, actor=None, observaciones=""):
        return registrar_arqueo(actor=actor or self.caja, jornada=jornada, desglose=cantidades_para_arqueo_pruebas(monto), token_operacion=uuid.uuid4(), confirmado=True, observaciones=observaciones)[0]

    def cerrar(self, jornada, *, motivo_aprobacion_fuera_fecha="", **extra):
        extra.setdefault("arqueo_revisado", ArqueoCaja.objects.filter(jornada=jornada).order_by("-version").values_list("identificador", flat=True).first())
        if JornadaCaja.objects.get(pk=jornada.pk).estado == "CERRADA":
            solicitud = SolicitudCierreCaja.objects.get(jornada=jornada, estado="APROBADA")
            return cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
                               solicitud=solicitud.identificador, motivo_aprobacion_fuera_fecha=motivo_aprobacion_fuera_fecha, **extra)
        solicitud, _ = solicitar_cierre_caja(actor=self.caja, jornada=jornada,
            confirmado=True, token_operacion=uuid.uuid4(), **extra)
        return cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
                           solicitud=solicitud.identificador, motivo_aprobacion_fuera_fecha=motivo_aprobacion_fuera_fecha, **extra)


    def test_aprobacion_diferida_csa_prod34(self):
        jornada = self.abrir()
        arqueo = self.contar(jornada, "50")
        solicitud, _ = solicitar_cierre_caja(
            actor=self.caja, jornada=jornada,
            confirmado=True, token_operacion=uuid.uuid4(),
            arqueo_revisado=arqueo.identificador,
        )

        fecha_original = solicitud.fecha_solicitud
        motivo_original = solicitud.motivo_fuera_fecha
        movimientos = MovimientoCaja.objects.count()

        self.client.force_login(self.direccion)
        ruta = reverse("pagos:caja_resolver_cierre", args=[jornada.pk])
        motivo = "Supervisor disponible al dia siguiente."

        with patch("django.utils.timezone.now",
                   return_value=timezone.now() + timedelta(days=1)):

            tablero = self.client.get(reverse("pagos:caja_estado"))
            self.assertContains(tablero, 'name="motivo_aprobacion_fuera_fecha"')

            respuesta = self.client.post(ruta, {
                "token_operacion": tablero.context["token_supervision"],
                "decision": "APROBAR",
            })
            self.assertEqual(respuesta.status_code, 200)

            solicitud.refresh_from_db()
            self.assertEqual(solicitud.estado, "PENDIENTE")

            revision = self.client.get(ruta)
            self.assertContains(revision, 'name="motivo_aprobacion_fuera_fecha"')

            respuesta = self.client.post(ruta, {
                "token_operacion": revision.context["form"]["token_operacion"].value(),
                "decision": "APROBAR",
                "motivo_aprobacion_fuera_fecha": motivo,
            })
            self.assertEqual(respuesta.status_code, 302)

        solicitud.refresh_from_db()
        jornada.refresh_from_db()

        self.assertEqual(solicitud.estado, "APROBADA")
        self.assertEqual(jornada.estado, "CERRADA")
        self.assertEqual(solicitud.fecha_solicitud, fecha_original)
        self.assertEqual(solicitud.motivo_fuera_fecha, motivo_original)
        self.assertEqual(solicitud.motivo_decision, motivo)
        self.assertEqual(solicitud.decidido_por_id, self.direccion.pk)
        self.assertEqual(jornada.arqueo_cierre_id, arqueo.pk)
        self.assertEqual(MovimientoCaja.objects.count(), movimientos)

    def anular(self, pago):
        solicitud, _ = crear_solicitud_anulacion(actor=self.caja, pago=pago, motivo="Registro ficticio por error", token_operacion=uuid.uuid4())
        aprobar_anulacion(actor=self.direccion, solicitud=solicitud, observaciones="Error verificado")
        return ejecutar_anulacion(actor=self.caja, solicitud=solicitud, token_operacion=uuid.uuid4(), confirmado=True)[0]

    def test_caja_unica_apertura_compartida_y_autorizaciones(self):
        self.assertEqual(CajaInstitucional.objects.count(), 1)
        for actor in (self.ordinario, self.coordinacion, self.tecnico, self.direccion):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                self.abrir(actor=actor)
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("INSERT INTO pagos_cajainstitucional (id,nombre,moneda,activa) VALUES (2,%s,'GTQ',1)", ["Otra caja no permitida"])
        jornada = self.abrir(actor=self.caja)
        self.assertEqual(jornada.fecha_operativa, timezone.localdate())
        self.assertEqual(jornada.abierta_por_id, self.caja.pk)
        self.assertEqual(jornada.fondo_inicial, Decimal("50.00"))
        with self.assertRaises(ValidationError):
            self.abrir(actor=self.otra_caja)
        self.assertEqual(JornadaCaja.objects.count(), 1)
        self.assertEqual(self.direccion.user_permissions.count(), 0)
        self.assertEqual(len(self.direccion.get_group_permissions()), 17)

    def test_cobros_de_dos_cajeros_y_parcialidades_generan_entradas_exactas(self):
        jornada = self.abrir()
        registro = self.preinscribir()
        self.cobrar(registro, "100")
        self.cobrar(registro, "150", actor=self.otra_caja)
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=1)
        parcial, _ = solicitud_historica(actor=self.caja, mensualidad=cuenta, monto="50", motivo="Parcial ficticio", token_operacion=uuid.uuid4())
        aprobacion_historica(actor=self.direccion, solicitud=parcial, vigente_hasta=timezone.now() + timedelta(hours=1))
        abono_historico(actor=self.caja, mensualidad=cuenta, monto="50", token_operacion=uuid.uuid4(), confirmado=True, autorizacion=parcial)
        confirmar_pago_mensualidad(actor=self.otra_caja, mensualidad=cuenta, monto="90", token_operacion=uuid.uuid4(), confirmado=True)
        self.assertEqual(MovimientoCaja.objects.count(), 4)
        self.assertEqual(set(MovimientoCaja.objects.values_list("jornada_id", flat=True)), {jornada.pk})
        self.assertEqual(set(MovimientoCaja.objects.values_list("recibido_por_id", flat=True)), {self.caja.pk, self.otra_caja.pk})
        resumen = resumen_jornada(actor=self.direccion, jornada=jornada)
        self.assertEqual(resumen["ingresos_inscripcion"], Decimal("250.00"))
        self.assertEqual(resumen["ingresos_mensualidad"], Decimal("140.00"))
        self.assertEqual(resumen["efectivo_esperado"], Decimal("440.00"))
        self.assertEqual(resumen["neto_academico"], Decimal("390.00"))
        self.assertEqual(
            {fila["user_id"]: fila["cantidad"] for fila in resumen["desglose_cajeros"]},
            {self.caja.pk: 2, self.otra_caja.pk: 2},
        )
        self.assertEqual(resumen["ultima_operacion"], MovimientoCaja.objects.latest("fecha").fecha)

    def test_sin_jornada_preinscripcion_disponible_y_registro_con_pago_revierte_todo(self):
        previo = self.preinscribir()
        with self.assertRaises(ValidationError):
            self.cobrar(previo)
        previo.refresh_from_db()
        self.assertEqual(previo.estado, "PREINSCRITO")
        self.client.force_login(self.caja)
        datos = self.obtener_datos(nombres="Registro compuesto fallido ficticio", accion_registro="PAGO", modalidad_pago="TOTAL", confirmar_cobro="on", fotografia=imagen_ficticia())
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 1)
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())
        self.assertEqual(self.archivos_media(), [])

    def test_idempotencia_reversion_atomica_y_bloqueo_al_cambiar_fecha(self):
        token_apertura = uuid.uuid4()
        jornada = self.abrir(token=token_apertura)
        self.assertEqual(self.abrir(token=token_apertura).pk, jornada.pk)
        registro = self.preinscribir()
        token = uuid.uuid4()
        pago, _ = self.cobrar(registro, token=token)
        self.assertFalse(self.cobrar(registro, token=token)[1])
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        pendiente = self.preinscribir()
        with patch("apps.pagos.caja_services.registrar_movimiento_cobro", side_effect=ValidationError("Fallo ficticio de entrada")):
            with self.assertRaises(ValidationError):
                self.cobrar(pendiente)
        pendiente.refresh_from_db()
        self.assertEqual(pendiente.estado, "PREINSCRITO")
        self.assertEqual(PagoInscripcion.objects.count(), 1)
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(days=1)):
            with self.assertRaises(ValidationError):
                self.cobrar(pendiente)
            with self.assertRaises(ValidationError):
                self.abrir()
            self.contar(jornada, "300")
            with self.assertRaises(ValidationError):
                self.cerrar(jornada)
            cerrada = self.cerrar(jornada, motivo_fuera_fecha="Resolución institucional de jornada anterior", motivo_aprobacion_fuera_fecha="Aprobacion diferida de prueba")
            self.assertGreater(timezone.localtime(cerrada.fecha_cierre).date(), jornada.fecha_operativa)
            self.assertEqual(self.abrir(fondo="300").fecha_operativa, timezone.localdate())
        pago.refresh_from_db()
        self.assertEqual(pago.movimiento_caja.jornada_id, jornada.pk)

    def test_arqueos_con_diferencias_versionados_y_bloqueo_de_cobros(self):
        jornada = self.abrir()
        self.cobrar(self.preinscribir())
        for cantidad in ("-1", "299"):
            with self.subTest(cantidad=cantidad), self.assertRaises(ValidationError):
                self.contar(jornada, cantidad)
        faltante = self.contar(jornada, "299", observaciones="Faltante ficticio documentado")
        self.assertEqual(faltante.diferencia, Decimal("-1.00"))
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "EN_ARQUEO")
        with self.assertRaises(ValidationError):
            self.cobrar(self.preinscribir())
        sobrante = self.contar(jornada, "301", observaciones="Segundo conteo con sobrante")
        cuadrado = self.contar(jornada, "300")
        faltante.refresh_from_db()
        self.assertEqual(faltante.diferencia, Decimal("-1.00"))
        self.assertEqual(sobrante.diferencia, Decimal("1.00"))
        self.assertEqual(cuadrado.version, 3)
        self.assertEqual(ArqueoCaja.objects.count(), 3)
        self.assertEqual(MovimientoCaja.objects.count(), 1)

    def test_cierre_exclusivo_sin_autoaprobacion_y_segunda_apertura_excepcional(self):
        jornada = self.abrir()
        self.cobrar(self.preinscribir())
        with self.assertRaises(ValidationError):
            self.cerrar(jornada)
        with self.assertRaises(PermissionDenied):
            self.contar(jornada, "300", actor=self.direccion)
        self.contar(jornada, "300", actor=self.caja)
        revisado = self.contar(jornada, "299", observaciones="Faltante reconocido en prueba")
        self.contar(jornada, "299", observaciones="Nuevo conteo conservado como evidencia")
        with self.assertRaises(ValidationError):
            self.cerrar(
                jornada, arqueo_revisado=revisado.identificador,
                confirmar_incidencias=True, observaciones="Revisión de una versión anterior",
            )
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "EN_ARQUEO")
        for actor in (self.coordinacion, self.tecnico, self.caja):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                cerrar_caja(actor=actor, jornada=jornada, confirmado=True)
        with self.assertRaises(ValidationError):
            cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True)
        with self.assertRaises(ValidationError):
            self.cerrar(jornada)
        cerrada = self.cerrar(jornada, confirmar_incidencias=True, observaciones="Diferencia revisada por el cajero habilitado")
        self.assertEqual(cerrada.estado, "CERRADA")
        repetida = self.cerrar(cerrada)
        self.assertEqual(repetida.fecha_cierre, cerrada.fecha_cierre)
        self.assertEqual(repetida.arqueo_cierre_id, cerrada.arqueo_cierre_id)
        with self.assertRaises(ValidationError):
            self.abrir(fondo="0")
        with self.assertRaises(ValidationError):
            self.abrir(actor=self.caja, fondo="0")
        segunda = self.abrir(actor=self.caja, fondo="299", confirmar_excepcional=True, motivo_excepcional="Segunda apertura institucional autorizada")
        self.assertEqual(segunda.secuencia, 2)
        self.assertEqual(segunda.fondo_inicial, Decimal("299.00"))
        self.assertEqual(segunda.autorizado_por_id, self.caja.pk)
        with self.assertRaises(ValidationError):
            cerrada.fondo_inicial = Decimal("0.00")
            cerrada.save()
        seguro = Client(enforce_csrf_checks=True)
        seguro.force_login(self.direccion)
        self.assertEqual(seguro.post(reverse("pagos:caja_cerrar", args=[cerrada.pk]), {}).status_code, 403)

    def test_reportes_por_cajero_privacidad_y_anulacion_posterior_no_reescribe_cierre(self):
        jornada = self.abrir()
        registro = self.preinscribir()
        primero, _ = self.cobrar(registro, "100")
        segundo, _ = self.cobrar(registro, "150", actor=self.otra_caja)
        self.client.force_login(self.caja)
        propios = self.client.get(reverse("pagos:caja_movimientos"))
        self.assertContains(propios, primero.referencia)
        self.assertNotContains(propios, segundo.referencia)
        self.client.force_login(self.direccion)
        todos = self.client.get(reverse("pagos:caja_movimientos"))
        self.assertContains(todos, segundo.referencia)
        self.contar(jornada, "300")
        cerrada = self.cerrar(jornada)
        snapshot = cerrada.resumen_cierre
        self.anular(primero)
        cerrada.refresh_from_db()
        self.assertEqual(cerrada.resumen_cierre, snapshot)
        actual = resumen_jornada(actor=self.direccion, jornada=cerrada)
        self.assertEqual(actual["efectivo_esperado"], Decimal("300.00"))
        self.assertEqual(actual["neto_academico"], Decimal("150.00"))
        self.assertEqual(actual["por_conciliar"], Decimal("100.00"))
        self.assertEqual(actual["total_reversiones_posteriores"], Decimal("100.00"))
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, self.otra_caja.username)
        self.assertIn("no-store", reporte.headers["Cache-Control"])

    def test_anulaciones_no_restan_efectivo_y_cierre_exige_incidencia_explicita(self):
        jornada = self.abrir()
        registro = self.preinscribir()
        pago, _ = self.cobrar(registro)
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=1)
        mensual, _ = confirmar_pago_mensualidad(actor=self.caja, mensualidad=cuenta, monto="140", token_operacion=uuid.uuid4(), confirmado=True)
        self.anular(mensual)
        self.anular(pago)
        resumen = resumen_jornada(actor=self.direccion, jornada=jornada)
        self.assertEqual(resumen["ingresos_brutos"], Decimal("390.00"))
        self.assertEqual(resumen["efectivo_esperado"], Decimal("440.00"))
        self.assertEqual(resumen["neto_academico"], Decimal("0.00"))
        self.assertEqual(resumen["por_conciliar"], Decimal("390.00"))
        self.assertEqual(MovimientoCaja.objects.count(), 2)
        self.assertEqual(PagoMensualidad.objects.count(), 1)
        self.contar(jornada, "440")
        with self.assertRaises(ValidationError):
            self.cerrar(jornada)
        cerrada = self.cerrar(jornada, confirmar_incidencias=True, observaciones="Efectivo físico cuadrado; anulaciones pendientes de conciliación institucional")
        self.assertTrue(cerrada.confirmar_incidencias)
        self.assertEqual(MovimientoCaja.objects.count(), 2)
