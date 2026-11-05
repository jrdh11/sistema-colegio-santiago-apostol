"""Cobro integrado desde un único envío, en una base de pruebas aislada."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.academico.models import TarifaAcademica
from apps.usuarios.personal_services import habilitar_caja_personal
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.pagos.models import PagoInscripcion
from apps.pagos.mensual_models import PagoMensualidad
from apps.pagos.caja_models import MovimientoCaja

from .models import Inscripcion
from .test_http import RegistroHTTPBase


class InscripcionDirectaTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        users = get_user_model()
        cls.direccion = users.objects.create_user(username='aj03_direccion_ficticia')
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.cajero = users.objects.create_user(username='aj03_cajero_ficticio')
        cls.cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        for tipo in ('INSCRIPCION', 'MENSUALIDAD'):
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.cajero.pk,
                habilitada=True, tipo_cobro=tipo)

    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.cajero)
        asegurar_jornada_pruebas(actor=self.cajero)

    def _entrada(self, meses=()):
        pagina = self.client.get(reverse('inscripciones:nueva'))
        self.assertEqual(pagina.status_code, 200)
        datos = self.datos(encargado_nombre_completo='Encargada de pruebas')
        datos.update(token_registro=pagina.context['form']['token_registro'].value(),
            revision_cobro=pagina.context['firma_revision'], accion_registro='PAGO',
            modalidad_pago='TOTAL', confirmar_cobro='on', meses_pago=list(meses),
            csrfmiddlewaretoken=self.client.cookies['csrftoken'].value)
        return pagina, datos

    def test_inscripcion_directa_y_reenvio_con_dos_meses(self):
        pagina, datos = self._entrada((1, 2))
        self.assertNotContains(pagina, 'Revisar total')
        self.assertContains(pagina, 'Inscribir')
        respuesta = self.client.post(reverse('inscripciones:nueva'), datos)
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, 'context', None))
        self.assertEqual(Inscripcion.objects.filter(estado='INSCRITO').count(), 1)
        self.assertEqual(PagoInscripcion.objects.count(), 1)
        self.assertEqual(PagoMensualidad.objects.count(), 2)
        self.assertEqual(MovimientoCaja.objects.count(), 3)
        total = sum(MovimientoCaja.objects.values_list('monto', flat=True), Decimal('0.00'))
        self.assertEqual(total, self.oferta.tarifa_vigente.inscripcion + 2 * self.oferta.tarifa_vigente.mensualidad)
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'), datos).status_code, 302)
        self.assertEqual((Inscripcion.objects.count(), MovimientoCaja.objects.count()), (1, 3))

    def test_tarifa_cambiada_rechaza_sin_escrituras_y_permite_reintentar(self):
        _, datos = self._entrada()
        tarifa = self.oferta.tarifa_vigente
        TarifaAcademica.objects.filter(pk=tarifa.pk).update(inscripcion=tarifa.inscripcion + Decimal('1.00'))
        respuesta = self.client.post(reverse('inscripciones:nueva'), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'tarifa o el calendario cambiaron')
        self.assertContains(respuesta, f'{tarifa.inscripcion + Decimal("1.00"):.2f}')
        self.assertEqual((Inscripcion.objects.count(), PagoInscripcion.objects.count(), MovimientoCaja.objects.count()), (0, 0, 0))
        datos['revision_cobro'] = respuesta.context['firma_revision']
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'), datos).status_code, 302)
        self.assertEqual((Inscripcion.objects.count(), PagoInscripcion.objects.count(), MovimientoCaja.objects.count()), (1, 1, 1))
