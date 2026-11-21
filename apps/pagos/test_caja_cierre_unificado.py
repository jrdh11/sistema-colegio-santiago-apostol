"""Cierre unificado con Caja y personas ficticias en base aislada."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.caja import DelegacionCierreCaja
from apps.usuarios.personal_services import habilitar_caja_personal

from .caja_control_models import SolicitudCierreCaja
from .caja_forms import DecisionCierreForm
from .caja_models import ArqueoCaja
from .caja_services import abrir_caja, registrar_arqueo, registrar_arqueo_y_solicitar_cierre
from .custodia_services import _corte_actual
from .testing import asegurar_caja_general_pruebas, cantidades_para_arqueo_pruebas, verificar_base_aislada_pruebas


class CierreUnificadoTests(RegistroHTTPBase):
    @classmethod
    def setUpClass(cls):
        verificar_base_aislada_pruebas()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        asegurar_caja_general_pruebas()
        cls.direccion = get_user_model().objects.create_user(username="direccion_cierre_ficticia")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.cajero = get_user_model().objects.create_user(username="cajero_cierre_ficticio")
        cls.cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.cajero.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION")

    def setUp(self):
        super().setUp()
        self.client.force_login(self.cajero)
        self.jornada = abrir_caja(actor=self.cajero, fondo_inicial="500.00",
                                  token_operacion=uuid.uuid4(), confirmado=True)[0]
        self.url = reverse("pagos:caja_arqueo", args=[self.jornada.pk])

    def formulario(self, **extra):
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.jornada.refresh_from_db()
        self.assertEqual(self.jornada.estado, "ABIERTA")
        return {"token_operacion": respuesta.context["form"]["token_operacion"].value(),
                **cantidades_para_arqueo_pruebas("500.00"), **extra}

    def test_un_post_crea_arqueo_y_solicitud_sin_confirmaciones_y_reenvio_no_duplica(self):
        datos = self.formulario()
        pantalla = self.client.get(self.url)
        self.assertContains(pantalla, "Registrar arqueo y solicitar cierre")
        self.assertNotContains(pantalla, "Iniciar arqueo de cierre")
        self.assertNotContains(pantalla, "Confirmo el conteo físico")
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        self.jornada.refresh_from_db()
        self.assertEqual(self.jornada.estado, "EN_ARQUEO")
        self.assertEqual(ArqueoCaja.objects.filter(jornada=self.jornada).count(), 1)
        self.assertEqual(SolicitudCierreCaja.objects.filter(jornada=self.jornada, estado="PENDIENTE").count(), 1)
        resultado = self.client.get(reverse("pagos:caja_revision", args=[self.jornada.pk]))
        self.assertContains(resultado, "Cierre pendiente de aprobación")
        self.assertContains(resultado, "Consultar detalle del arqueo")
        self.assertEqual(self.client.get(reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk])).status_code, 403)
        self.client.force_login(self.direccion)
        decision = self.client.get(reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk]))
        self.assertEqual(decision.status_code, 200)
        self.assertContains(decision, "Desglose del arqueo registrado")
        rechazo_sin_motivo = DecisionCierreForm({
            "token_operacion": uuid.uuid4(), "decision": "RECHAZAR", "confirmado": "on",
        })
        self.assertFalse(rechazo_sin_motivo.is_valid())
        self.assertIn("motivo", rechazo_sin_motivo.errors)
        self.assertEqual(self.client.post(reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk]), {
            "token_operacion": decision.context["form"]["token_operacion"].value(),
            "decision": "APROBAR", "confirmado": "on",
        }).status_code, 302)
        self.jornada.refresh_from_db()
        self.assertEqual(self.jornada.estado, "CERRADA")
        self.client.force_login(self.cajero)
        manana = timezone.localdate() + timedelta(days=1)
        with patch("apps.pagos.caja_views.timezone.localdate", return_value=manana):
            revision = self.client.get(reverse("pagos:caja_revision", args=[self.jornada.pk]), follow=True)
            self.assertEqual(revision.status_code, 200)
            self.assertContains(revision, "Jornada cerrada y aprobada")
            self.assertEqual(self.client.get(reverse("pagos:caja_arqueo", args=[self.jornada.pk]), follow=True).status_code, 200)
            self.assertEqual(self.client.get(reverse("pagos:caja_reporte", args=[self.jornada.pk]), follow=True).status_code, 200)
            self.assertEqual(self.client.post(reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk]), {}).status_code, 403)
        otro_cajero = get_user_model().objects.create_user(username="otro_cajero_cierre_ficticio")
        otro_cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=otro_cajero.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION")
        self.client.force_login(otro_cajero)
        with patch("apps.pagos.caja_views.timezone.localdate", return_value=manana):
            self.assertEqual(self.client.get(reverse("pagos:caja_reporte", args=[self.jornada.pk])).status_code, 403)
            self.assertNotContains(self.client.get(reverse("pagos:caja_estado") + f"?cierre={self.jornada.pk}"),
                                   "Jornada cerrada y aprobada")
        self.client.force_login(self.direccion)
        with patch("apps.pagos.caja_views.timezone.localdate", return_value=manana):
            self.assertEqual(self.client.get(reverse("pagos:caja_reporte", args=[self.jornada.pk])).status_code, 200)
        self.assertEqual(SolicitudCierreCaja.objects.filter(jornada=self.jornada, estado="APROBADA").count(), 1)

    def test_errores_y_diferencia_no_dejan_arqueo_parcial(self):
        datos = self.formulario()
        datos["billete_200"] = "-1"
        error = self.client.post(self.url, datos)
        self.assertEqual(error.status_code, 200)
        self.assertEqual(error.context["form"]["billete_200"].value(), "-1")
        self.assertFalse(ArqueoCaja.objects.exists())
        datos["billete_200"] = "3"
        error = self.client.post(self.url, datos)
        self.assertContains(error, "Justifica la diferencia")
        self.assertFalse(ArqueoCaja.objects.exists())
        self.assertFalse(SolicitudCierreCaja.objects.exists())
        self.jornada.refresh_from_db()
        self.assertEqual(self.jornada.estado, "ABIERTA")
        datos["observaciones"] = "Sobrante ficticio bajo revisión."
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        self.assertEqual(ArqueoCaja.objects.get().diferencia, Decimal("200.00"))

    def test_fallo_de_solicitud_revierte_conteo_y_legacy_se_completa_sin_recontar(self):
        datos = self.formulario()
        with patch("apps.pagos.caja_services.solicitar_cierre_caja", side_effect=ValidationError("Fallo ficticio de revisión")):
            error = self.client.post(self.url, datos)
        self.assertContains(error, "Fallo ficticio de revisión")
        self.assertFalse(ArqueoCaja.objects.exists())
        self.assertFalse(SolicitudCierreCaja.objects.exists())
        self.jornada.refresh_from_db()
        self.assertEqual(self.jornada.estado, "ABIERTA")
        registrar_arqueo(actor=self.cajero, jornada=self.jornada,
                         desglose=cantidades_para_arqueo_pruebas("500.00"),
                         token_operacion=uuid.uuid4(), confirmado=True)
        legacy = self.client.get(self.url)
        self.assertContains(legacy, "Completar solicitud de cierre")
        self.assertNotContains(legacy, "billete_200")
        self.assertEqual(self.client.post(self.url, {
            "token_operacion": legacy.context["completar_form"]["token_operacion"].value(),
            "arqueo_revisado": legacy.context["completar_form"]["arqueo_revisado"].value(),
        }).status_code, 302)
        self.assertEqual(ArqueoCaja.objects.count(), 1)
        self.assertEqual(SolicitudCierreCaja.objects.count(), 1)

    def test_cierre_fuera_de_fecha_exige_motivo_y_permiso(self):
        dia_siguiente = timezone.localdate() + timedelta(days=1)
        with patch("django.utils.timezone.localdate", return_value=dia_siguiente):
            datos = self.formulario()
            error = self.client.post(self.url, datos)
            self.assertContains(error, "fuera de la fecha operativa")
            self.assertFalse(ArqueoCaja.objects.exists())
            datos["motivo_fuera_fecha"] = "Cierre ficticio diferido para revisión."
            self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        sin_permiso = get_user_model().objects.create_user(username="sin_caja_ficticio")
        self.client.force_login(sin_permiso)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_delegacion_docente_y_aprobacion_directa_desde_caja(self):
        datos = self.formulario()
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        docente = get_user_model().objects.create_user(username="docente_supervisor_ficticio")
        docente.groups.add(Group.objects.get(name=TEACHER))
        docente.user_permissions.add(Permission.objects.get(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename="consultar_inscripciones",
        ))
        ruta_delegacion = reverse("personal:supervision_cierre", args=[docente.pk])
        coordinacion = get_user_model().objects.create_user(username="coordinacion_sin_delegacion_ficticia")
        coordinacion.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))
        self.client.force_login(coordinacion)
        self.assertEqual(self.client.post(ruta_delegacion, {"accion": "HABILITAR"}).status_code, 403)
        self.client.force_login(docente)
        self.assertEqual(self.client.get(reverse("pagos:caja_estado")).status_code, 403)
        self.client.force_login(self.direccion)
        self.assertContains(self.client.get(reverse("personal:listado")), docente.username)
        self.assertEqual(self.client.post(ruta_delegacion, {"accion": "HABILITAR"}).status_code, 302)
        self.assertTrue(DelegacionCierreCaja.objects.filter(usuario=docente, habilitada=True,
                                                             autorizado_por=self.direccion).exists())
        self.client.force_login(docente)
        tablero = self.client.get(reverse("pagos:caja_estado"))
        self.assertContains(tablero, "Aprobar cierre")
        self.assertContains(tablero, "Rechazar cierre")
        token = tablero.context["token_supervision"]
        self.assertEqual(self.client.post(reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk]), {
            "token_operacion": token, "decision": "APROBAR",
        }).status_code, 302)
        self.jornada.refresh_from_db()
        self.assertEqual(self.jornada.estado, "CERRADA")
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.post(ruta_delegacion, {"accion": "REVOCAR"}).status_code, 302)
        self.assertEqual(DelegacionCierreCaja.objects.filter(usuario=docente).count(), 2)
        self.client.force_login(docente)
        self.assertEqual(self.client.get(reverse("pagos:caja_estado")).status_code, 403)

    def test_rechazo_directo_requiere_motivo_y_cajero_no_supervisa_su_conteo(self):
        datos = self.formulario()
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        self.client.force_login(self.direccion)
        ruta_delegacion = reverse("personal:supervision_cierre", args=[self.cajero.pk])
        self.assertEqual(self.client.post(ruta_delegacion, {"accion": "HABILITAR"}).status_code, 302)
        self.client.force_login(self.cajero)
        tablero = self.client.get(reverse("pagos:caja_estado"))
        self.assertNotContains(tablero, "Aprobar cierre")
        self.assertEqual(self.client.post(reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk]), {
            "token_operacion": str(uuid.uuid4()), "decision": "APROBAR",
        }).status_code, 403)
        self.client.force_login(self.direccion)
        tablero = self.client.get(reverse("pagos:caja_estado"))
        token = tablero.context["token_supervision"]
        ruta = reverse("pagos:caja_resolver_cierre", args=[self.jornada.pk])
        error = self.client.post(ruta, {"token_operacion": token, "decision": "RECHAZAR"})
        self.assertContains(error, "motivo", status_code=200)
        self.assertEqual(SolicitudCierreCaja.objects.get(jornada=self.jornada).estado, "PENDIENTE")
        self.assertEqual(self.client.post(ruta, {
            "token_operacion": token, "decision": "RECHAZAR", "motivo": "Diferencia ficticia por revisar.",
        }).status_code, 302)
        self.assertEqual(SolicitudCierreCaja.objects.get(jornada=self.jornada).estado, "RECHAZADA")


class CierreUnificadoConcurrenciaTests(TransactionTestCase):
    def setUp(self):
        verificar_base_aislada_pruebas()
        call_command("configurar_roles", stdout=StringIO())
        asegurar_caja_general_pruebas()
        direccion = get_user_model().objects.create_user(username="direccion_concurrencia_ficticia")
        direccion.groups.add(Group.objects.get(name=DIRECTION))
        self.cajero = get_user_model().objects.create_user(username="cajero_concurrencia_ficticio")
        self.cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=direccion, objetivo_pk=self.cajero.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION")
        self.jornada = abrir_caja(actor=self.cajero, fondo_inicial="500.00",
                                  token_operacion=uuid.uuid4(), confirmado=True)[0]

    def test_dos_solicitudes_simultaneas_no_duplican_conteo_ni_cierre(self):
        barrera = Barrier(2)
        huella = _corte_actual(self.jornada)[1]

        def enviar():
            close_old_connections()
            try:
                barrera.wait(timeout=10)
                registrar_arqueo_y_solicitar_cierre(
                    actor=self.cajero, jornada=self.jornada,
                    desglose=cantidades_para_arqueo_pruebas("500.00"),
                    token_operacion=uuid.uuid4(), corte_revisado=huella,
                )
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(lambda _: enviar(), range(2)))
        self.assertEqual(resultados.count(True), 1)
        self.assertEqual(ArqueoCaja.objects.filter(jornada=self.jornada).count(), 1)
        self.assertEqual(SolicitudCierreCaja.objects.filter(jornada=self.jornada).count(), 1)
