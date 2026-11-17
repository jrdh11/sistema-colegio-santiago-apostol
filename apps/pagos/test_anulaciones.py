"""Ocho escenarios de reversión con datos exclusivamente aislados de pruebas."""

from datetime import timedelta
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

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.caja import tiene_habilitacion_anulacion
from apps.usuarios.personal_services import habilitar_caja_personal

from .anulacion_models import NotificacionAnulacion, ReversionPago, SolicitudAnulacionPago
from .anulacion_services import aprobar_anulacion, crear_solicitud_anulacion, ejecutar_anulacion, rechazar_anulacion
from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import confirmar_pago_mensualidad, resumen_mensualidad
from .testing_historico import solicitud_historica, aprobacion_historica, abono_historico
from .models import PagoInscripcion
from .services import resumen_inscripcion
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import asegurar_jornada_pruebas


class AnulacionesTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION), ("caja", SECRETARIAT)):
            cuenta = get_user_model().objects.create_user(username=f"anulacion_ficticia_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        for tipo in ("INSCRIPCION", "MENSUALIDAD"):
            habilitar_caja_personal(
                actor=cls.direccion, objetivo_pk=cls.caja.pk, habilitada=True,
                tipo_cobro=tipo, permitir_anulaciones=True,
            )

    def setUp(self):
        super().setUp()
        self.jornada_pruebas = asegurar_jornada_pruebas(actor=self.direccion)

    def formalizar(self, monto="250.00"):
        registro = self.registrar()
        pago, _ = confirmar_pago(
            actor=self.caja, inscripcion=registro, monto=monto,
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        registro.refresh_from_db()
        return registro, pago

    def solicitar(self, pago, token=None):
        return crear_solicitud_anulacion(
            actor=self.caja, pago=pago, motivo="Cobro registrado por error ficticio",
            token_operacion=token or uuid.uuid4(),
        )[0]

    def aprobar(self, solicitud):
        return aprobar_anulacion(
            actor=self.direccion, solicitud=solicitud,
            observaciones="Error de registro verificado en pruebas",
        )

    def ejecutar(self, solicitud, token=None):
        return ejecutar_anulacion(
            actor=self.caja, solicitud=solicitud, token_operacion=token or uuid.uuid4(), confirmado=True,
        )

    def cobrar_mes(self, cuenta, monto="140.00", **extra):
        return confirmar_pago_mensualidad(
            actor=self.caja, mensualidad=cuenta, monto=monto,
            token_operacion=uuid.uuid4(), confirmado=True, **extra,
        )[0]

    def test_solicitud_y_aprobacion_sin_reversion_notifican_privadamente(self):
        registro, pago = self.formalizar()
        original = PagoInscripcion.objects.values().get(pk=pago.pk)
        self.client.force_login(self.caja)
        url = reverse("pagos:anulacion_solicitar_inscripcion", args=[pago.identificador])
        token = self.client.get(url).context["form"]["token_operacion"].value()
        datos = {"token_operacion": token, "motivo": "Registro ficticio duplicado"}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        solicitud = SolicitudAnulacionPago.objects.get()
        self.assertEqual(solicitud.estado, "PENDIENTE")
        aviso = NotificacionAnulacion.objects.get()
        self.assertEqual(aviso.destinatario_id, self.direccion.pk)
        self.assertNotIn(registro.estudiante.nombres, aviso.mensaje)
        self.assertEqual(self.client.post(reverse("pagos:anulacion_notificacion_leer", args=[aviso.pk])).status_code, 404)
        self.client.force_login(self.direccion)
        self.assertContains(self.client.get(reverse("correcciones:notificaciones")), aviso.mensaje)
        resolver = reverse("pagos:anulacion_aprobar", args=[solicitud.identificador])
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(resolver, {"observaciones": "Error confirmado"}).status_code, 302)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "APROBADA")
        self.assertFalse(ReversionPago.objects.exists())
        self.assertEqual(PagoInscripcion.objects.values().get(pk=pago.pk), original)
        self.assertEqual(resumen_inscripcion(registro)["saldo"], Decimal("0.00"))
        self.assertEqual(NotificacionAnulacion.objects.filter(destinatario=self.caja).count(), 1)

    def test_autoridad_habilitacion_especifica_usuario_activo_y_csrf(self):
        registro, pago = self.formalizar()
        solicitud = self.solicitar(pago)
        for actor in (self.caja, self.coordinacion, self.tecnico, self.ordinario):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                aprobar_anulacion(actor=actor, solicitud=solicitud, observaciones="Prueba")
        self.caja.groups.add(Group.objects.get(name=DIRECTION))
        with self.assertRaises(PermissionDenied):
            aprobar_anulacion(actor=self.caja, solicitud=solicitud, observaciones="Autoaprobación")
        self.caja.groups.remove(Group.objects.get(name=DIRECTION))
        with self.assertRaises(ValidationError):
            rechazar_anulacion(actor=self.direccion, solicitud=solicitud, observaciones="")
        rechazada = rechazar_anulacion(actor=self.direccion, solicitud=solicitud, observaciones="Se conserva el movimiento")
        self.assertEqual(rechazada.estado, "RECHAZADA")
        with self.assertRaises(PermissionDenied):
            self.ejecutar(rechazada)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=True, tipo_cobro="MENSUALIDAD", permitir_anulaciones=False)
        self.assertTrue(tiene_habilitacion_anulacion(self.caja, "INSCRIPCION"))
        self.assertFalse(tiene_habilitacion_anulacion(self.caja, "MENSUALIDAD"))
        siguiente = self.aprobar(self.solicitar(pago))
        mensual = self.cobrar_mes(Mensualidad.objects.get(inscripcion=registro, mes=1))
        with self.assertRaises(PermissionDenied):
            self.solicitar(mensual)
        get_user_model().objects.filter(pk=self.caja.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            self.ejecutar(siguiente)
        seguro = Client(enforce_csrf_checks=True)
        seguro.force_login(self.direccion)
        self.assertEqual(seguro.post(reverse("pagos:anulacion_aprobar", args=[siguiente.identificador]), {}).status_code, 403)
        self.assertEqual(self.direccion.user_permissions.count(), 0)
        self.assertEqual(len(self.direccion.get_group_permissions()), 17)

    def test_reversion_inscripcion_con_otros_abonos_conserva_matricula_y_comprobantes(self):
        registro, original = self.formalizar("100.00")
        fecha, registrador = registro.fecha_formalizacion, registro.registrado_por_id
        confirmar_pago(actor=self.caja, inscripcion=registro, monto="150", token_operacion=uuid.uuid4(), confirmado=True)
        reversion, creada = self.ejecutar(self.aprobar(self.solicitar(original)))
        self.assertTrue(creada)
        self.assertEqual(reversion.monto, Decimal("100.00"))
        self.assertEqual(reversion.saldo_posterior, Decimal("100.00"))
        registro.refresh_from_db()
        original.refresh_from_db()
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(registro.fecha_formalizacion, fecha)
        self.assertEqual(registro.registrado_por_id, registrador)
        self.assertEqual(original.estado, "CONFIRMADO")
        self.assertEqual(original.saldo_restante, Decimal("150.00"))
        self.assertEqual(resumen_inscripcion(registro)["total_pagado"], Decimal("150.00"))
        self.client.force_login(self.caja)
        self.assertContains(self.client.get(reverse("pagos:comprobante", args=[original.identificador])), "Anulado")
        constancia = self.client.get(reverse("pagos:anulacion_constancia", args=[reversion.identificador]))
        self.assertContains(constancia, reversion.referencia)
        self.assertContains(constancia, original.referencia)
        self.assertContains(constancia, "factura fiscal")

    def test_ultimo_pago_anula_vigencia_conserva_evidencia_y_bloquea_liquidacion(self):
        registro, pago = self.formalizar()
        fecha, actor = registro.fecha_formalizacion, registro.formalizado_por_id
        fecha_registro = registro.fecha_registro
        reversion, _ = self.ejecutar(self.aprobar(self.solicitar(pago)))
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "ANULADO")
        self.assertEqual(registro.fecha_formalizacion, fecha)
        self.assertEqual(registro.formalizado_por_id, actor)
        self.assertEqual(registro.fecha_registro, fecha_registro)
        self.assertEqual(reversion.fecha_formalizacion_anterior, fecha)
        self.assertEqual(reversion.formalizado_por_anterior_id, actor)
        self.assertEqual(reversion.estado_inscripcion_anterior, "INSCRITO")
        self.assertEqual(reversion.estado_inscripcion_posterior, "ANULADO")
        self.assertEqual(resumen_inscripcion(registro)["saldo"], Decimal("250.00"))
        self.assertEqual(PagoInscripcion.objects.filter(pk=pago.pk).count(), 1)
        self.assertEqual(Mensualidad.objects.filter(inscripcion=registro).count(), 10)
        self.client.force_login(self.caja)
        self.assertEqual(self.client.get(reverse("pagos:comprobante", args=[pago.identificador])).status_code, 200)
        ficha = self.client.get(reverse("inscripciones:ficha", args=[registro.pk]))
        self.assertContains(ficha, "Diferencia histórica (no exigible)")
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=1)
        self.assertContains(ficha, reverse("pagos:mensualidad_historial", args=[cuenta.pk]))
        self.assertNotContains(ficha, reverse("pagos:mensualidad_pagar", args=[cuenta.pk]))
        self.assertEqual(reversion.solicitud.fecha_cierre, reversion.fecha_confirmacion)
        with self.assertRaises(ValidationError):
            self.cobrar_mes(Mensualidad.objects.get(inscripcion=registro, mes=1))
        with self.assertRaises(ValidationError):
            confirmar_pago(actor=self.caja, inscripcion=registro, monto="250",
                confirmado=True, token_operacion=uuid.uuid4())
        self.assertEqual(self.client.get(reverse("pagos:registrar_abono", args=[registro.pk])).status_code, 403)
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "ANULADO")
        self.assertEqual(Mensualidad.objects.filter(inscripcion=registro).count(), 10)
        reversion.refresh_from_db()
        self.assertEqual(reversion.fecha_formalizacion_anterior, fecha)
        from .indicadores import resumen_financiero_ciclo
        from .reportes_financieros import estado_cuenta
        self.assertEqual(resumen_financiero_ciclo(actor=self.direccion,
            ciclo=registro.ciclo_escolar)["saldo_inscripcion"], Decimal("0.00"))
        self.assertEqual(resumen_financiero_ciclo(actor=self.direccion,
            ciclo=registro.ciclo_escolar)["saldo_mensualidades"], Decimal("0.00"))
        self.assertEqual(dict(estado_cuenta(actor=self.direccion,
            inscripcion=registro)["resumen"])["Saldo de inscripción"], Decimal("0.00"))
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(reverse("inscripciones:reportes")).context["resumen"]["inscritos"], 0)
        informe = self.client.get(reverse("pagos:finanzas", args=["inscripciones"]))
        self.assertEqual(dict(informe.context["datos"]["resumen"])["Saldo pendiente"], Decimal("0.00"))

    def test_reversion_mensual_reabre_saldo_sin_reutilizar_parcialidad_ni_solicitudes_obsoletas(self):
        registro, _ = self.formalizar()
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=2)
        autorizacion, _ = solicitud_historica(actor=self.caja, mensualidad=cuenta, monto="50", motivo="Parcial ficticio", token_operacion=uuid.uuid4())
        autorizacion = aprobacion_historica(actor=self.direccion, solicitud=autorizacion, vigente_hasta=timezone.now() + timedelta(hours=2))
        pago, _ = abono_historico(actor=self.caja, mensualidad=cuenta, monto="50", autorizacion=autorizacion)
        pendiente, _ = solicitud_historica(actor=self.caja, mensualidad=cuenta, monto="20", motivo="Abono ficticio", token_operacion=uuid.uuid4())
        reversion, _ = self.ejecutar(self.aprobar(self.solicitar(pago)))
        self.assertEqual(reversion.monto, Decimal("50.00"))
        self.assertEqual(resumen_mensualidad(cuenta)["saldo"], Decimal("140.00"))
        self.assertEqual(resumen_mensualidad(cuenta)["estado_financiero"], "PROGRAMADA")
        autorizacion.refresh_from_db()
        pendiente.refresh_from_db()
        self.assertEqual(autorizacion.estado, "UTILIZADA")
        self.assertEqual(pendiente.estado, "INVALIDADA")
        with self.assertRaises(ValidationError):
            self.cobrar_mes(cuenta, "50", autorizacion=autorizacion)
        pago.refresh_from_db()
        self.assertEqual(pago.saldo_restante, Decimal("90.00"))

    def test_mensualidad_pagada_bloquea_anulacion_ultimo_pago_y_revalida_al_ejecutar(self):
        registro, pago = self.formalizar()
        solicitud = self.aprobar(self.solicitar(pago))
        mensual = self.cobrar_mes(Mensualidad.objects.get(inscripcion=registro, mes=3))
        with self.assertRaises(ValidationError):
            self.ejecutar(solicitud)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "INVALIDADA")
        self.assertFalse(ReversionPago.objects.exists())
        with self.assertRaises(ValidationError):
            self.solicitar(pago)
        self.ejecutar(self.aprobar(self.solicitar(mensual)))
        self.ejecutar(self.aprobar(self.solicitar(pago)))
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "ANULADO")
        self.assertEqual(PagoMensualidad.objects.count(), 1)
        self.assertEqual(ReversionPago.objects.count(), 2)

    def test_idempotencia_y_rechazo_de_doble_reversion_sin_importes_arbitrarios(self):
        registro, pago = self.formalizar()
        token_solicitud = uuid.uuid4()
        solicitud = self.solicitar(pago, token_solicitud)
        self.assertEqual(self.solicitar(pago, token_solicitud).pk, solicitud.pk)
        with self.assertRaises(ValidationError):
            self.solicitar(pago)
        self.aprobar(solicitud)
        solicitud.refresh_from_db()
        token = uuid.uuid4()
        reversion, _ = self.ejecutar(solicitud, token)
        repetida, creada = self.ejecutar(solicitud, token)
        self.assertFalse(creada)
        self.assertEqual(repetida.pk, reversion.pk)
        with self.assertRaises(ValidationError):
            self.ejecutar(solicitud)
        with self.assertRaises(ValidationError):
            self.solicitar(pago)
        self.assertEqual(ReversionPago.objects.count(), 1)
        self.client.force_login(self.caja)
        self.assertEqual(self.client.post(reverse("pagos:anulacion_ejecutar", args=[solicitud.identificador]), {"monto": "0.01", "confirmar": "on", "token_operacion": str(token)}).status_code, 200)
        self.assertEqual(resumen_inscripcion(registro)["total_pagado"], Decimal("0.00"))

    def test_fallo_revierte_operacion_completa_y_admin_no_permite_modificar_evidencia(self):
        registro, pago = self.formalizar()
        solicitud = self.aprobar(self.solicitar(pago))
        with patch.object(Inscripcion, "_revertir_formalizacion_por_anulacion", side_effect=ValidationError("Fallo ficticio de transición")):
            with self.assertRaises(ValidationError):
                self.ejecutar(solicitud)
        solicitud.refresh_from_db()
        registro.refresh_from_db()
        self.assertEqual(solicitud.estado, "APROBADA")
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertFalse(ReversionPago.objects.exists())
        self.assertEqual(resumen_inscripcion(registro)["saldo"], Decimal("0.00"))
        reversion, _ = self.ejecutar(solicitud)
        for evidencia in (pago, solicitud, reversion):
            with self.assertRaises(ValidationError):
                evidencia.delete()
        reversion.monto = Decimal("1.00")
        with self.assertRaises(ValidationError):
            reversion.save()
        request = RequestFactory().get("/admin/")
        request.user = self.tecnico
        for modelo in (SolicitudAnulacionPago, ReversionPago):
            controlador = admin.site._registry[modelo]
            self.assertFalse(controlador.has_add_permission(request))
            self.assertFalse(controlador.has_change_permission(request))
            self.assertFalse(controlador.has_delete_permission(request))
