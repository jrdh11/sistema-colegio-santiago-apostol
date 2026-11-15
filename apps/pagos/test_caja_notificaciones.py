"""Avisos de cierre calculados sobre Caja ficticia y base aislada."""

import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.core.role_catalog import DIRECTION, SECRETARIAT, TEACHER
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import delegar_cierre_personal, habilitar_caja_personal

from .caja_control_models import SolicitudCierreCaja
from .caja_services import (abrir_caja, cancelar_procedimiento_cierre, registrar_arqueo,
                            rechazar_cierre_caja, solicitar_cierre_caja)
from .testing import asegurar_caja_general_pruebas, cantidades_para_arqueo_pruebas, verificar_base_aislada_pruebas


class NotificacionesCierreCajaTests(RegistroHTTPBase):
    @classmethod
    def setUpClass(cls):
        verificar_base_aislada_pruebas()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        asegurar_caja_general_pruebas()
        usuarios = get_user_model().objects
        cls.direccion = usuarios.create_user(username="direccion_avisos_ficticia")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.contador = usuarios.create_user(username="contador_avisos_ficticio")
        cls.solicitante = usuarios.create_user(username="solicitante_avisos_ficticio")
        for cuenta in (cls.contador, cls.solicitante):
            cuenta.groups.add(Group.objects.get(name=SECRETARIAT))
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cuenta.pk,
                                    habilitada=True, tipo_cobro="INSCRIPCION")

    def setUp(self):
        super().setUp()
        self.jornada = abrir_caja(actor=self.contador, fondo_inicial="500.00",
                                  token_operacion=uuid.uuid4(), confirmado=True)[0]
        arqueo, _ = registrar_arqueo(
            actor=self.contador, jornada=self.jornada,
            desglose=cantidades_para_arqueo_pruebas("500.00"),
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        self.solicitud, _ = solicitar_cierre_caja(
            actor=self.solicitante, jornada=self.jornada,
            arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4(),
            confirmado=True,
        )
        self.url = reverse("correcciones:notificaciones")

    def _avisos(self, usuario):
        self.client.force_login(usuario)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def test_supervisor_ve_un_aviso_y_contador_sin_duplicados(self):
        primera = self._avisos(self.direccion)
        self.assertEqual(primera.context["notificaciones_no_leidas"], 1)
        self.assertContains(primera, "Hay un cierre de Caja General pendiente de aprobación")
        ruta_caja = reverse("pagos:caja_estado")
        self.assertContains(primera, f'href="{ruta_caja}"')
        self.assertNotContains(primera, reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk]))
        consulta = self.client.get(ruta_caja)
        self.assertEqual(consulta.status_code, 200)
        self.assertContains(consulta, "Cierre pendiente de aprobación")
        self.assertContains(consulta, "Aprobar cierre")
        self.assertContains(consulta, "Rechazar cierre")
        self.assertEqual(SolicitudCierreCaja.objects.get(pk=self.solicitud.pk).estado, "PENDIENTE")
        self.assertNotContains(primera, "Marcar leída")
        segunda = self.client.get(self.url)
        self.assertEqual(segunda.context["notificaciones_no_leidas"], 1)
        self.assertEqual(segunda.context["page_obj"].paginator.count, 1)
        docente = get_user_model().objects.create_user(username="docente_aviso_ficticio")
        docente.groups.add(Group.objects.get(name=TEACHER))
        self.assertEqual(self._avisos(docente).context["notificaciones_no_leidas"], 0)
        delegar_cierre_personal(actor=self.direccion, objetivo_pk=docente.pk, habilitada=True)
        self.assertEqual(self._avisos(docente).context["notificaciones_no_leidas"], 1)
        delegar_cierre_personal(actor=self.direccion, objetivo_pk=docente.pk, habilitada=False)
        self.assertEqual(self._avisos(docente).context["notificaciones_no_leidas"], 0)

    def test_solicitante_contador_y_cuenta_sin_permiso_no_reciben_aviso(self):
        for cuenta in (self.contador, self.solicitante, self.ordinario):
            with self.subTest(cuenta=cuenta.username):
                aviso = self._avisos(cuenta)
                self.assertEqual(aviso.context["notificaciones_no_leidas"], 0)
                self.assertNotContains(aviso, "Hay un cierre de Caja General pendiente de aprobación")
        for cuenta in (self.contador, self.solicitante):
            delegar_cierre_personal(actor=self.direccion, objetivo_pk=cuenta.pk, habilitada=True)
            aviso = self._avisos(cuenta)
            self.assertEqual(aviso.context["notificaciones_no_leidas"], 0)

    def test_rechazo_quita_aviso_sin_borrar_historial(self):
        rechazar_cierre_caja(actor=self.direccion, solicitud=self.solicitud.identificador,
                             motivo="Revisión ficticia.", confirmado=True)
        self.assertEqual(self._avisos(self.direccion).context["notificaciones_no_leidas"], 0)
        self.assertEqual(SolicitudCierreCaja.objects.count(), 1)
        self.assertEqual(SolicitudCierreCaja.objects.get().estado, "RECHAZADA")

    def test_cancelacion_quita_aviso_sin_borrar_historial(self):
        cancelar_procedimiento_cierre(actor=self.solicitante, jornada=self.jornada,
                                      motivo="Corrección ficticia del arqueo.", confirmado=True)
        self.assertEqual(self._avisos(self.direccion).context["notificaciones_no_leidas"], 0)
        self.assertEqual(SolicitudCierreCaja.objects.count(), 1)
        self.assertEqual(SolicitudCierreCaja.objects.get().estado, "CANCELADA")

    def test_aprobacion_quita_aviso_sin_borrar_historial(self):
        self.client.force_login(self.direccion)
        url = reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk])
        pantalla = self.client.get(url)
        self.assertEqual(pantalla.status_code, 200)
        token = pantalla.context["form"]["token_operacion"].value()
        self.assertEqual(self.client.post(url, {"token_operacion": token, "decision": "APROBAR"}).status_code, 302)
        self.assertEqual(self._avisos(self.direccion).context["notificaciones_no_leidas"], 0)
        self.assertEqual(SolicitudCierreCaja.objects.count(), 1)
        self.assertEqual(SolicitudCierreCaja.objects.get().estado, "APROBADA")
