"""Acceso y consulta técnica con registros ficticios en la base aislada de Django."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.pagos.caja_models import JornadaCaja, MovimientoCaja
from apps.pagos.testing import asegurar_caja_general_pruebas, verificar_base_aislada_pruebas

from .role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT


class AuditoriaTecnicaTests(TestCase):
    @classmethod
    def setUpClass(cls):
        verificar_base_aislada_pruebas()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        caja = asegurar_caja_general_pruebas()
        usuario = get_user_model()
        cls.tecnico = usuario.objects.create_user(username="auditoria_tecnica", is_staff=True, is_superuser=True)
        cls.secretaria = usuario.objects.create_user(username="auditoria_secretaria")
        cls.secretaria.groups.add(Group.objects.get_or_create(name=SECRETARIAT)[0])
        cls.direccion = usuario.objects.create_user(username="auditoria_direccion")
        cls.direccion.groups.add(Group.objects.get_or_create(name=DIRECTION)[0])
        cls.coordinacion = usuario.objects.create_user(username="auditoria_coordinacion")
        cls.coordinacion.groups.add(Group.objects.get_or_create(name=ACADEMIC_COORDINATION)[0])
        cls.solo_staff = usuario.objects.create_user(username="auditoria_staff", is_staff=True)
        cls.solo_superusuario = usuario.objects.create_user(username="auditoria_super", is_superuser=True)
        cls.inactivo = usuario.objects.create_user(username="auditoria_inactivo", is_staff=True, is_superuser=True, is_active=False)
        cls.jornada = JornadaCaja.objects.create(
            caja=caja, fecha_operativa=timezone.localdate(), secuencia=1,
            fondo_inicial=Decimal("600.00"), abierta_por=cls.secretaria,
            token_operacion=uuid.uuid4(),
        )
        ahora = timezone.now()
        for indice in range(26):
            MovimientoCaja.objects.create(
                jornada=cls.jornada, tipo_retiro="DEPOSITO", token_retiro=uuid.uuid4(),
                destinatario_retiro="Acredicom R.L.", motivo_retiro="Retiro ficticio de auditoría",
                monto=Decimal("1.00"), fecha=ahora - timedelta(seconds=indice),
                recibido_por=cls.secretaria,
            )

    def test_acceso_tecnico_y_bloqueo_institucional(self):
        url = reverse("core:auditoria_tecnica")
        self.assertEqual(self.client.get(url).status_code, 302)
        detalle_url = reverse("core:auditoria_detalle", args=["movimientos", MovimientoCaja.objects.first().pk])
        for usuario in (self.direccion, self.coordinacion, self.secretaria, self.solo_staff, self.solo_superusuario):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.get(detalle_url).status_code, 403)
            self.assertNotContains(self.client.get(reverse("core:dashboard")), "Auditoría técnica")
        self.client.force_login(self.inactivo)
        self.assertNotEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.tecnico)
        respuesta = self.client.get(url)
        self.assertContains(respuesta, "Auditoría técnica")
        self.assertContains(respuesta, reverse("core:auditoria_tecnica"))
        self.assertEqual(respuesta.context["page_obj"].paginator.per_page, 25)
        self.assertEqual(respuesta.context["page_obj"].paginator.count, 26)
        self.assertContains(respuesta, "Retiro para depósito")

    def test_filtros_detalle_y_solo_lectura(self):
        self.client.force_login(self.tecnico)
        url = reverse("core:auditoria_tecnica")
        for tipo in ("cortes", "retiros", "evidencias", "jornadas", "arqueos", "cierres",
                     "inscripciones", "mensualidades", "anulaciones", "reversiones"):
            self.assertEqual(self.client.get(url, {"tipo": tipo}).status_code, 200)
        pagina_dos = self.client.get(url, {"tipo": "retiros", "page": "2"})
        self.assertEqual(len(pagina_dos.context["filas"]), 1)
        pendientes = self.client.get(url, {"tipo": "retiros", "estado": "PENDIENTE",
                                           "responsable": "auditoria_secretaria"})
        self.assertEqual(pendientes.context["page_obj"].paginator.count, 26)
        self.assertEqual(self.client.get(url, {"tipo": "retiros", "estado": "COMPROBADO"}).context["page_obj"].paginator.count, 0)
        self.assertEqual(self.client.get(url, {"tipo": "retiros", "desde": (timezone.localdate() + timedelta(days=1)).isoformat()}).context["page_obj"].paginator.count, 0)
        registro = MovimientoCaja.objects.first()
        detalle = reverse("core:auditoria_detalle", args=["retiros", registro.pk])
        self.assertContains(self.client.get(detalle), registro.referencia)
        self.assertEqual(self.client.post(url, {"tipo": "retiros"}).status_code, 405)
        self.assertEqual(self.client.post(detalle).status_code, 405)
        self.assertEqual(MovimientoCaja.objects.count(), 26)
