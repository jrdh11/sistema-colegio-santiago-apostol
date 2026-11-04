"""Ocho escenarios financieros con expedientes y usuarios únicamente de pruebas."""

from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, RequestFactory
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.correcciones.services import aprobar_solicitud, crear_solicitud, rechazar_solicitud
from apps.estudiantes.models import Estudiante, Encargado, EstudianteEncargado
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase, imagen_ficticia
from apps.usuarios.caja import HabilitacionCaja, tiene_habilitacion_caja
from apps.usuarios.personal_policy import puede_administrar_personal, personal_autorizado
from apps.usuarios.personal_services import cambiar_estado_personal, habilitar_caja_personal, restablecer_credenciales_personal

from .models import PagoInscripcion
from .services import resumen_inscripcion
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import asegurar_jornada_pruebas


class CobrosInscripcionTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        users = get_user_model()
        for atributo, rol in (("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION), ("caja", SECRETARIAT)):
            cuenta = users.objects.create_user(username=f"cobros_ficticio_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.caja.pk, habilitada=True)

    def setUp(self):
        super().setUp()
        self.jornada_pruebas = asegurar_jornada_pruebas(actor=self.direccion)

    def cobrar(self, registro, monto, token=None, **extra):
        return confirmar_pago(
            actor=self.caja, inscripcion=registro, monto=monto,
            token_operacion=token or uuid.uuid4(), confirmado=True, **extra,
        )

    def registrar_pagando(self, modalidad="TOTAL", monto=None, **extra):
        self.client.force_login(self.caja)
        datos = self.obtener_datos(
            accion_registro="PAGO", modalidad_pago=modalidad,
            confirmar_cobro="on", monto_pago=monto or "", **extra,
        )
        if modalidad == 'PARCIAL':
            self.assertEqual(self.client.post(reverse('inscripciones:nueva'),datos).status_code,200)
            registro=self.guardar_historico(datos)
            self.cobrar(registro,monto,token=datos['token_registro'])
            registro.refresh_from_db()
            return registro,datos
        respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, "context", None))
        return Inscripcion.objects.order_by("pk").last(), datos

    def test_guardar_preinscripcion_no_crea_pago_ni_formalizacion(self):
        registro = self.registrar()
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertEqual(registro.estado, "PREINSCRITO")
        self.assertIsNone(registro.fecha_formalizacion)
        self.assertIsNone(registro.formalizado_por_id)
        resumen = resumen_inscripcion(registro)
        self.assertEqual(resumen["total_pagado"], Decimal("0.00"))
        self.assertEqual(resumen["saldo"], registro.costo_inscripcion)
        self.assertEqual(resumen["estado_financiero"], "PREINSCRITO")
        respuesta = self.client.get(reverse("inscripciones:ficha", args=[registro.pk]))
        self.assertNotContains(respuesta, "Liquidar inscripción")

    def test_pago_total_inicial_formaliza_y_comprobante_es_historico_privado(self):
        registro, datos = self.registrar_pagando()
        pago = PagoInscripcion.objects.get()
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(pago.monto, registro.costo_inscripcion)
        self.assertEqual(registro.fecha_formalizacion, pago.fecha_confirmacion)
        self.assertEqual(registro.formalizado_por_id, self.caja.pk)
        self.assertEqual(registro.registrado_por_id, self.caja.pk)
        self.assertLessEqual(registro.fecha_registro, registro.fecha_formalizacion)
        self.assertEqual(resumen_inscripcion(registro)["estado_financiero"], "INSCRITO_PAGADO")
        receipt = reverse("pagos:comprobante", args=[pago.identificador])
        self.assertContains(self.client.get(receipt), pago.referencia)
        self.assertContains(self.client.get(receipt), "Inscripción 2027")
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 302)
        self.assertEqual(PagoInscripcion.objects.count(), 1)
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(receipt).status_code, 403)
        with self.assertRaises(ValidationError):
            registro.estado = "PREINSCRITO"
            registro.save()

    def test_pago_parcial_inicial_conserva_obligacion_y_deriva_saldo(self):
        registro, _ = self.registrar_pagando("PARCIAL", "100.25")
        pago = PagoInscripcion.objects.get()
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(pago.monto, Decimal("100.25"))
        self.assertEqual(pago.costo_inscripcion, Decimal("250.00"))
        self.assertEqual(pago.saldo_restante, Decimal("149.75"))
        self.assertEqual(resumen_inscripcion(registro), {
            "costo": Decimal("250.00"), "total_pagado": Decimal("100.25"),
            "saldo": Decimal("149.75"), "estado_financiero": "INSCRITO_CON_SALDO",
        })
        self.assertContains(self.client.get(reverse("inscripciones:ficha", args=[registro.pk])), "Liquidar inscripción")

    def test_abono_posterior_completa_saldo_sin_cambiar_formalizacion_ni_recibo_anterior(self):
        registro = self.registrar()
        primer_pago, _ = self.cobrar(registro, Decimal("100.25"))
        registro.refresh_from_db()
        fecha, origen = registro.fecha_formalizacion, registro.registrado_por_id
        self.client.force_login(self.caja)
        url = reverse("pagos:registrar_abono", args=[registro.pk])
        response = self.client.get(url)
        token = response.context["form"]["token_operacion"].value()
        post = {"token_operacion": token, "monto": "149.75", "confirmar_cobro": "on"}
        self.assertEqual(self.client.post(url, post).status_code, 302)
        self.assertEqual(self.client.post(url, post).status_code, 302)
        registro.refresh_from_db()
        primer_pago.refresh_from_db()
        self.assertEqual(registro.fecha_formalizacion, fecha)
        self.assertEqual(registro.registrado_por_id, origen)
        self.assertEqual(primer_pago.saldo_restante, Decimal("149.75"))
        self.assertEqual(PagoInscripcion.objects.count(), 2)
        self.assertEqual(resumen_inscripcion(registro)["saldo"], Decimal("0.00"))
        self.assertContains(self.client.get(reverse("pagos:historial", args=[registro.pk])), primer_pago.referencia)
        self.assertNotContains(self.client.get(reverse("inscripciones:ficha", args=[registro.pk])), "Liquidar inscripción")

    def test_importes_invalidos_excesivos_anulacion_y_edicion_se_rechazan(self):
        registro = self.registrar()
        for monto in ("0", "-1", "250.01", "NaN", "Infinity", "0.001", 1.25, True):
            with self.subTest(monto=monto), self.assertRaises(ValidationError):
                self.cobrar(registro, monto)
        with self.assertRaises(ValidationError):
            confirmar_pago(actor=self.caja, inscripcion=registro, monto="1", token_operacion=uuid.uuid4(), confirmado=False)
        with self.assertRaises(ValidationError):
            self.cobrar(999999, "1")
        pago, _ = self.cobrar(registro, "250.00")
        with self.assertRaises(ValidationError):
            self.cobrar(registro, "0.01")
        with self.assertRaises(ValidationError):
            pago.monto = Decimal("1.00")
            pago.save()
        with self.assertRaises(ValidationError):
            pago.delete()
        with self.assertRaises(ValidationError):
            PagoInscripcion.objects.update(monto=Decimal("1.00"))
        request = RequestFactory().get("/admin/")
        request.user = self.tecnico
        controller = admin.site._registry[PagoInscripcion]
        self.assertFalse(controller.has_add_permission(request))
        self.assertFalse(controller.has_change_permission(request, pago))
        self.assertFalse(controller.has_delete_permission(request, pago))
        anulada = self.registrar(nombres="Preinscripción anulada ficticia")
        Inscripcion._base_manager.filter(pk=anulada.pk).update(estado="ANULADO")
        with self.assertRaises(ValidationError):
            self.cobrar(anulada, "1.00")

    def test_idempotencia_rechaza_reutilizacion_con_importe_actor_o_accion_distintos(self):
        registro = self.registrar()
        token = uuid.uuid4()
        pago, creado = self.cobrar(registro, "50.00", token)
        repetido, duplicado = self.cobrar(registro, "50.00", token)
        self.assertTrue(creado)
        self.assertFalse(duplicado)
        self.assertEqual(repetido.pk, pago.pk)
        with self.assertRaises(ValidationError):
            self.cobrar(registro, "60.00", token)
        self.assertEqual(PagoInscripcion.objects.count(), 1)
        self.client.force_login(self.caja)
        previo = self.obtener_datos(nombres="Otra persona ficticia")
        self.guardar_historico(previo)
        convertido = {**previo, "accion_registro": "PAGO", "modalidad_pago": "TOTAL", "confirmar_cobro": "on"}
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), convertido).status_code, 200)
        self.assertEqual(PagoInscripcion.objects.count(), 1)

    def test_habilitacion_de_caja_limitada_a_direccion_y_permiso_real_sin_escalamiento(self):
        users = get_user_model()
        secretaria = users.objects.create_user(username="secretaria_adicional_ficticia")
        secretaria.groups.add(Group.objects.get(name=SECRETARIAT))
        registro = self.registrar()
        for actor in (secretaria, self.coordinacion, self.ordinario, self.tecnico):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                confirmar_pago(actor=actor, inscripcion=registro, monto="1", token_operacion=uuid.uuid4(), confirmado=True)
        for actor in (self.coordinacion, self.tecnico, secretaria):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                habilitar_caja_personal(actor=actor, objetivo_pk=secretaria.pk, habilitada=True)
        cuenta, evidencia = habilitar_caja_personal(actor=self.direccion, objetivo_pk=secretaria.pk, habilitada=True)
        self.assertTrue(tiene_habilitacion_caja(cuenta))
        self.assertFalse(cuenta.is_staff or cuenta.is_superuser)
        self.assertEqual(set(cuenta.user_permissions.values_list("codename", flat=True)), {"consultar_pagos", "registrar_cobro_inscripcion"})
        self.assertEqual(evidencia.autorizado_por_id, self.direccion.pk)
        cantidad = HabilitacionCaja.objects.count()
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=secretaria.pk, habilitada=True)
        self.assertEqual(HabilitacionCaja.objects.count(), cantidad)
        self.assertTrue(puede_administrar_personal(self.direccion, "estado", cuenta))
        self.assertIn(cuenta, personal_autorizado(self.direccion))
        cambiar_estado_personal(actor=self.direccion, objetivo_pk=cuenta.pk, activo=False)
        with self.assertRaises(PermissionDenied):
            confirmar_pago(actor=cuenta, inscripcion=registro, monto="1", token_operacion=uuid.uuid4(), confirmado=True)
        cambiar_estado_personal(actor=self.direccion, objetivo_pk=cuenta.pk, activo=True)
        restablecer_credenciales_personal(actor=self.direccion, objetivo_pk=cuenta.pk)
        with self.assertRaises(PermissionDenied):
            confirmar_pago(actor=cuenta, inscripcion=registro, monto="1", token_operacion=uuid.uuid4(), confirmado=True)
        permiso_ajeno = Permission.objects.get(content_type__app_label="usuarios", codename="autorizar_anulacion_pago")
        cuenta.user_permissions.add(permiso_ajeno)
        self.assertFalse(puede_administrar_personal(self.direccion, "estado", cuenta))
        self.assertFalse(tiene_habilitacion_caja(cuenta))
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.caja)
        self.assertEqual(protected.post(reverse("pagos:registrar_abono", args=[registro.pk]), {}).status_code, 403)

    def test_correcciones_academicas_bloquean_cobros_y_fallo_inicial_revierte_fotografia(self):
        registro = self.registrar()
        solicitud = crear_solicitud(actor=self.caja, inscripcion=registro, propuestas={"inscripcion.oferta": self.primaria.pk}, motivo="Cambio académico ficticio")
        with self.assertRaises(ValidationError):
            self.cobrar(registro, "1")
        self.assertFalse(PagoInscripcion.objects.exists())
        rechazar_solicitud(actor=self.direccion, solicitud=solicitud, observaciones="Oferta anterior conservada")
        personal = crear_solicitud(actor=self.caja, inscripcion=registro, propuestas={"estudiante.direccion": "Nueva dirección ficticia"}, motivo="Datos personales ficticios")
        self.cobrar(registro, "10.00")
        aprobada = aprobar_solicitud(actor=self.coordinacion, solicitud=personal)
        self.assertEqual(aprobada.estado, "APROBADA")
        with self.assertRaises(ValidationError):
            crear_solicitud(actor=self.caja, inscripcion=registro, propuestas={"inscripcion.oferta": self.primaria.pk}, motivo="Cambio posterior no permitido")
        anteriores = {modelo: modelo.objects.count() for modelo in (Estudiante, Encargado, EstudianteEncargado, Inscripcion, PagoInscripcion)}
        self.client.force_login(self.caja)
        datos = self.obtener_datos(nombres="Expediente fallido ficticio", accion_registro="PAGO", modalidad_pago="TOTAL", confirmar_cobro="on", fotografia=imagen_ficticia())
        with patch("apps.pagos.registration.confirmar_pago", side_effect=ValidationError("Fallo de cobro ficticio")):
            response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertEqual({modelo: modelo.objects.count() for modelo in anteriores}, anteriores)
        self.assertEqual(self.archivos_media(), [])
