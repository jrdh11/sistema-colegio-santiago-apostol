"""Ocho escenarios mensuales; datos y archivos exclusivos de la base de pruebas."""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.academico.models import TarifaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.correcciones.services import aprobar_solicitud, crear_solicitud
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.caja import tiene_habilitacion_caja
from apps.usuarios.personal_policy import puede_administrar_personal
from apps.usuarios.personal_services import habilitar_caja_personal

from .mensual_models import Mensualidad, NotificacionMensualidad, PagoMensualidad, SolicitudParcialMensualidad
from .mensual_notifications import crear_notificaciones_solicitud
from .mensual_services import (
    aprobar_parcialidad, confirmar_pago_mensualidad, generar_mensualidades,
    rechazar_parcialidad, resumen_mensualidad, resumenes_inscripcion, solicitar_parcialidad,
)
from .models import PagoInscripcion
from .policy import puede_registrar_cobro, puede_registrar_mensualidad
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import asegurar_jornada_pruebas, cerrar_jornada_vacia_pruebas
from .testing_historico import solicitud_historica, aprobacion_historica, abono_historico


class MensualidadesTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION), ("caja", SECRETARIAT)):
            cuenta = get_user_model().objects.create_user(username=f"mensual_ficticio_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.caja.pk, habilitada=True)
        habilitar_caja_personal(
            actor=cls.direccion, objetivo_pk=cls.caja.pk, habilitada=True, tipo_cobro="MENSUALIDAD",
        )

    def setUp(self):
        super().setUp()
        self.jornada_pruebas = asegurar_jornada_pruebas(actor=self.direccion)

    def formalizar(self):
        registro = self.registrar()
        confirmar_pago(actor=self.caja, inscripcion=registro, monto="1.00", token_operacion=uuid.uuid4(), confirmado=True)
        registro.refresh_from_db()
        return registro

    def solicitar(self, cuenta, monto="50.00", **extra):
        return solicitud_historica(
            actor=self.caja, mensualidad=cuenta, monto=monto,
            motivo="Justificación ficticia de parcialidad", token_operacion=extra.pop("token", uuid.uuid4()), **extra,
        )[0]

    def aprobar(self, solicitud):
        return aprobacion_historica(
            actor=self.direccion, solicitud=solicitud, vigente_hasta=timezone.now() + timedelta(hours=2),
        )

    def cobrar(self, cuenta, monto, **extra):
        return confirmar_pago_mensualidad(
            actor=self.caja, mensualidad=cuenta, monto=monto, confirmado=True,
            token_operacion=extra.pop("token", uuid.uuid4()), **extra,
        )

    def test_obligaciones_solo_tras_formalizar_atomicas_e_ingreso_tardio_sin_vencimientos(self):
        registro = self.registrar()
        self.assertEqual(len(resumenes_inscripcion(registro)), 10)
        self.assertFalse(Mensualidad.objects.exists())
        with self.assertRaises(ValidationError):
            generar_mensualidades(actor=self.caja, inscripcion=registro)
        with patch("apps.pagos.mensual_services._generar_mensualidades_confirmadas", side_effect=ValidationError("Fallo ficticio")):
            with self.assertRaises(ValidationError):
                confirmar_pago(actor=self.caja, inscripcion=registro, monto="1", confirmado=True, token_operacion=uuid.uuid4())
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "PREINSCRITO")
        self.assertFalse(PagoInscripcion.objects.exists())
        fecha_ingreso = timezone.make_aware(datetime(2027, 6, 15, 12), timezone.get_current_timezone())
        cerrar_jornada_vacia_pruebas(
            jornada=self.jornada_pruebas, contador=self.caja, autoridad=self.direccion,
        )
        with patch("django.utils.timezone.now", return_value=fecha_ingreso):
            self.jornada_pruebas = asegurar_jornada_pruebas(actor=self.direccion)
            confirmar_pago(actor=self.caja, inscripcion=registro, monto="1", confirmado=True, token_operacion=uuid.uuid4())
        cuentas = generar_mensualidades(actor=self.direccion, inscripcion=registro)
        self.assertEqual([cuenta.mes for cuenta in cuentas], list(range(1, 11)))
        self.assertEqual([cuenta.mes for cuenta in cuentas if cuenta.habilitada], list(range(6, 11)))
        self.assertEqual(Mensualidad.objects.count(), 10)
        self.assertTrue(all(cuenta.fecha_vencimiento is None for cuenta in cuentas))
        self.assertTrue(all(fila["estado_financiero"] == "PROGRAMADA" for fila in resumenes_inscripcion(registro)))
        with patch("django.utils.timezone.now", return_value=fecha_ingreso), self.assertRaises(ValidationError):
            self.cobrar(cuentas[0], "140.00")

    def test_tarifa_historica_pago_completo_anticipado_y_comprobante_privado(self):
        registro = self.formalizar()
        tarifa = registro.tarifa
        tarifa.activo = False
        tarifa.save(update_fields=("activo",))
        TarifaAcademica.objects.create(
            oferta=registro.oferta, revision=2, inscripcion=Decimal("999.00"), mensualidad=Decimal("999.00"),
        )
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=10)
        self.assertEqual(cuenta.importe_historico, Decimal("140.00"))
        self.client.force_login(self.caja)
        url = reverse("pagos:mensualidad_pagar", args=[cuenta.pk])
        token = self.client.get(url).context["form"]["token_operacion"].value()
        datos = {"token_operacion": token, "confirmar_cobro": "on"}
        self.assertEqual(self.client.post(url, {**datos, "monto": "1"}).status_code, 200)
        self.assertFalse(PagoMensualidad.objects.exists())
        primera = self.client.post(url, datos)
        self.assertEqual(primera.status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        pago = PagoMensualidad.objects.get()
        self.assertEqual(pago.monto, Decimal("140.00"))
        self.assertEqual(pago.tarifa_id, tarifa.pk)
        self.assertEqual(resumen_mensualidad(cuenta)["estado_financiero"], "PAGADA")
        recibo = self.client.get(primera.url)
        self.assertContains(recibo, pago.referencia)
        self.assertContains(recibo, "Octubre")
        self.assertContains(recibo, "factura fiscal")
        self.assertIn("no-store", recibo.headers["Cache-Control"])
        self.assertEqual(PagoMensualidad.objects.count(), 1)
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(primera.url).status_code, 403)

    def test_solicitud_sin_dinero_idempotente_y_notificaciones_privadas(self):
        cuenta = Mensualidad.objects.get(inscripcion=self.formalizar(), mes=1)
        token = uuid.uuid4()
        with self.assertRaises(ValidationError):
            solicitar_parcialidad(actor=self.caja,mensualidad=cuenta,monto="50",motivo="Intento",token_operacion=token)
        solicitud = self.solicitar(cuenta, token=token)
        self.assertFalse(PagoMensualidad.objects.exists())
        self.assertEqual(solicitud.estado, "PENDIENTE")
        self.assertEqual(SolicitudParcialMensualidad.objects.get(pk=solicitud.pk).estado, "PENDIENTE")
        crear_notificaciones_solicitud(solicitud)
        aviso = NotificacionMensualidad.objects.get()
        self.assertEqual(aviso.destinatario_id, self.direccion.pk)
        self.assertNotIn(cuenta.inscripcion.estudiante.nombres, aviso.mensaje)
        self.client.force_login(self.caja)
        self.assertEqual(self.client.post(reverse("pagos:mensualidad_notificacion_leer", args=[aviso.pk])).status_code, 404)
        self.client.force_login(self.direccion)
        respuesta = self.client.get(reverse("correcciones:notificaciones"))
        self.assertContains(respuesta, aviso.mensaje)
        self.assertContains(respuesta, reverse("pagos:mensualidad_historial", args=[cuenta.pk]))
        self.assertEqual(self.client.post(reverse("pagos:mensualidad_notificacion_leer", args=[aviso.pk])).status_code, 302)
        aviso.refresh_from_db()
        self.assertTrue(aviso.leida)

    def test_autoridad_real_sin_autoaprobacion_y_resolucion_post_csrf(self):
        cuenta = Mensualidad.objects.get(inscripcion=self.formalizar(), mes=2)
        solicitud = self.solicitar(cuenta)
        for actor in (self.caja, self.coordinacion, self.tecnico, self.ordinario):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                aprobar_parcialidad(actor=actor, solicitud=solicitud, vigente_hasta=timezone.now() + timedelta(hours=1))
        self.caja.groups.add(Group.objects.get(name=DIRECTION))
        with self.assertRaises(ValidationError):
            aprobar_parcialidad(actor=self.caja, solicitud=solicitud, vigente_hasta=timezone.now() + timedelta(hours=1))
        self.caja.groups.remove(Group.objects.get(name=DIRECTION))
        url = f"/pagos/parcialidades/{solicitud.identificador}/aprobar/"
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(url).status_code, 404)
        seguro = Client(enforce_csrf_checks=True)
        seguro.force_login(self.direccion)
        self.assertEqual(seguro.post(url, {}).status_code, 404)
        vigente = timezone.localtime(timezone.now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(url, {"vigente_hasta": vigente}).status_code, 404)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "PENDIENTE")
        self.assertFalse(PagoMensualidad.objects.exists())
        with self.assertRaises(ValidationError):
            aprobar_parcialidad(actor=self.direccion,solicitud=solicitud,vigente_hasta=timezone.now()+timedelta(hours=1))
        with self.assertRaises(ValidationError):
            rechazar_parcialidad(actor=self.direccion, solicitud=solicitud, observaciones="")

    def test_parcial_aprobada_atomica_uso_unico_y_abono_siguiente(self):
        cuenta = Mensualidad.objects.get(inscripcion=self.formalizar(), mes=3)
        solicitud = self.aprobar(self.solicitar(cuenta))
        with self.assertRaises(ValidationError):
            self.cobrar(cuenta, "40", autorizacion=solicitud)
        otra = Mensualidad.objects.get(inscripcion=cuenta.inscripcion, mes=4)
        with self.assertRaises(ValidationError):
            self.cobrar(otra, "50", autorizacion=solicitud)
        with patch("apps.pagos.mensual_services.PagoMensualidad.save", side_effect=ValidationError("Fallo ficticio")):
            with self.assertRaises(ValidationError):
                self.cobrar(cuenta, "50", autorizacion=solicitud)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "APROBADA")
        self.assertFalse(PagoMensualidad.objects.exists())
        self.client.force_login(self.caja)
        url = f"/pagos/parcialidades/{solicitud.identificador}/cobro/"
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(url,{}).status_code,404)
        abono_historico(actor=self.caja,mensualidad=cuenta,monto="50",autorizacion=solicitud)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "UTILIZADA")
        self.assertIsNotNone(solicitud.fecha_uso)
        self.assertEqual(resumen_mensualidad(cuenta)["saldo"], Decimal("90.00"))
        self.assertEqual(resumen_mensualidad(cuenta)["estado_financiero"], "PARCIAL")
        with self.assertRaises(ValidationError):
            self.cobrar(cuenta, "50", autorizacion=solicitud)
        with self.assertRaises(ValidationError):
            self.cobrar(cuenta, "20")
        anterior = PagoMensualidad.objects.get()
        self.cobrar(cuenta, "90")
        anterior.refresh_from_db()
        self.assertEqual(anterior.saldo_restante, Decimal("90.00"))
        self.assertEqual(resumen_mensualidad(cuenta)["saldo"], Decimal("0.00"))

    def test_importes_caducidad_invalidacion_y_tokens_no_reutilizables(self):
        registro = self.formalizar()
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=4)
        for monto in ("0", "-1", "140.01", "NaN", "0.001", 1.5, True):
            with self.subTest(monto=monto), self.assertRaises(ValidationError):
                self.cobrar(cuenta, monto)
        solicitud = self.aprobar(self.solicitar(cuenta))
        with patch("django.utils.timezone.now", return_value=solicitud.vigente_hasta + timedelta(seconds=1)):
            with self.assertRaises(ValidationError):
                self.cobrar(cuenta, "50", autorizacion=solicitud)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "APROBADA")
        nueva = solicitud
        token = uuid.uuid4()
        self.cobrar(cuenta, "140", token=token)
        nueva.refresh_from_db()
        self.assertEqual(nueva.estado, "APROBADA")
        otra = Mensualidad.objects.get(inscripcion=registro, mes=5)
        with self.assertRaises(ValidationError):
            self.cobrar(otra, "140", token=token)
        self.assertEqual(PagoMensualidad.objects.count(), 1)

    def test_caja_independiente_minimo_privilegio_cuenta_inactiva_y_admin_inmutable(self):
        registro = self.formalizar()
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=6)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False, tipo_cobro="MENSUALIDAD")
        self.assertTrue(tiene_habilitacion_caja(self.caja))
        self.assertFalse(puede_registrar_mensualidad(self.caja))
        with self.assertRaises(PermissionDenied):
            self.cobrar(cuenta, "140")
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=True, tipo_cobro="MENSUALIDAD")
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False)
        self.assertFalse(puede_registrar_cobro(self.caja))
        self.assertTrue(puede_registrar_mensualidad(self.caja))
        self.assertTrue(puede_administrar_personal(self.direccion, "estado", self.caja))
        for campo in ("is_active", "debe_cambiar_password"):
            valor = False if campo == "is_active" else True
            get_user_model().objects.filter(pk=self.caja.pk).update(**{campo: valor})
            with self.assertRaises(PermissionDenied):
                self.cobrar(cuenta, "140")
            get_user_model().objects.filter(pk=self.caja.pk).update(**{campo: not valor})
        pago, _ = self.cobrar(cuenta, "140")
        for registro_financiero in (cuenta, pago):
            with self.assertRaises(ValidationError):
                registro_financiero.delete()
        with self.assertRaises(ValidationError):
            PagoMensualidad.objects.update(monto=Decimal("1"))
        request = RequestFactory().get("/admin/")
        request.user = self.tecnico
        for modelo in (Mensualidad, PagoMensualidad, SolicitudParcialMensualidad):
            controller = admin.site._registry[modelo]
            self.assertFalse(controller.has_add_permission(request))
            self.assertFalse(controller.has_change_permission(request))
            self.assertFalse(controller.has_delete_permission(request))
        self.assertEqual(self.direccion.user_permissions.count(), 0)
        self.assertEqual(len(self.direccion.get_group_permissions()), 17)

    def test_correcciones_personales_conservan_obligacion_y_academicas_siguen_bloqueadas(self):
        registro = self.formalizar()
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=7)
        with self.assertRaises(ValidationError):
            crear_solicitud(actor=self.caja, inscripcion=registro, propuestas={"inscripcion.oferta": self.primaria.pk}, motivo="Cambio ficticio")
        personal = crear_solicitud(
            actor=self.caja, inscripcion=registro,
            propuestas={"estudiante.direccion": "Dirección corregida ficticia"}, motivo="Corrección ficticia",
        )
        self.cobrar(cuenta, "140")
        aprobada = aprobar_solicitud(actor=self.coordinacion, solicitud=personal)
        self.assertEqual(aprobada.estado, "APROBADA")
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.importe_historico, Decimal("140.00"))
        self.assertEqual(Mensualidad.objects.filter(inscripcion=registro).count(), 10)
        self.assertEqual(resumen_mensualidad(cuenta)["saldo"], Decimal("0.00"))
