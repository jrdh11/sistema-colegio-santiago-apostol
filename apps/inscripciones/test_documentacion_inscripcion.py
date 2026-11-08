"""Recepción documental inicial dentro del cobro, con SQLite y medios aislados."""
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.documentacion.models import DocumentoInscripcion, HistorialDocumento
from apps.documentacion.services import resumen_documentacion
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.models import PagoInscripcion
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .documentacion_previa import requisitos_previos
from .models import Inscripcion
from .test_http import RegistroHTTPBase


class DocumentosAlInscribirTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        users = get_user_model()
        cls.direccion = users.objects.create_user(username='aj04_direccion_ficticia')
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.caja = users.objects.create_user(username='aj04_secretaria_ficticia')
        cls.caja.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.caja.pk,
            habilitada=True, tipo_cobro='INSCRIPCION')
        call_command('configurar_documentos_2027', actor_id=cls.direccion.pk, stdout=StringIO())

    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.caja)
        asegurar_jornada_pruebas(actor=self.caja)

    def entrada(self, oferta=None, **cambios):
        oferta = oferta or self.oferta
        pagina = self.client.get(reverse('inscripciones:nueva'))
        datos = self.datos(oferta, encargado_nombre_completo='Encargada de documentos', **cambios)
        datos.update(token_registro=pagina.context['form']['token_registro'].value(),
            revision_cobro=pagina.context['firma_revision'], accion_registro='PAGO',
            modalidad_pago='TOTAL', confirmar_cobro='on',
            csrfmiddlewaretoken=self.client.cookies['csrftoken'].value)
        return datos

    def test_documentos_nuevos_y_reingresos_sin_procedencia_inventada(self):
        url = reverse('inscripciones:documentacion_previa')
        vista = self.client.get(url, {'oferta': self.oferta.pk})
        self.assertContains(vista, 'name="documentos_confirmados"')
        self.assertNotContains(vista, ' checked')
        primero = next(fila for fila in requisitos_previos(self.oferta, {}) if fila['seleccionable'])
        datos = self.entrada(estudia_en_colegio='', nombres='Documento nuevo')
        datos['documentos_confirmados'] = [str(primero['id'])]
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'), datos).status_code, 200)
        nuevo = Inscripcion.objects.get(estudiante__nombres='Documento nuevo')
        doc = DocumentoInscripcion.objects.get(lista__inscripcion=nuevo, requisito_id=primero['id'])
        self.assertEqual((doc.estado, doc.verificado_por_id), ('EN_PODER_COLEGIO', self.caja.pk))
        self.assertIsNotNone(doc.fecha_recepcion)
        evento = doc.historial.get()
        self.assertEqual((evento.estado_anterior, evento.estado_posterior, evento.actor_id),
            ('PENDIENTE', 'EN_PODER_COLEGIO', self.caja.pk))
        self.assertContains(self.client.get(reverse('inscripciones:ficha', args=[nuevo.pk])), 'En poder del colegio')

        reingreso = requisitos_previos(self.primaria, {'estudia_en_colegio': True})
        marcado = next(fila for fila in reingreso if fila['seleccionable'])
        for nombre in ('Documento archivado', 'Documento entregado hoy'):
            datos = self.entrada(self.primaria, nombres=nombre)
            datos['documentos_confirmados'] = [str(marcado['id'])]
            self.assertEqual(self.client.post(reverse('inscripciones:nueva'), datos).status_code, 200)
            registro = Inscripcion.objects.get(estudiante__nombres=nombre)
            resumen = resumen_documentacion(actor=self.caja, inscripcion=registro)
            self.assertEqual(resumen['lista'].finalidad, 'ARCHIVO')
            disponible = DocumentoInscripcion.objects.get(lista__inscripcion=registro, requisito_id=marcado['id'])
            self.assertEqual((disponible.estado, disponible.verificado_por_id), ('EN_PODER_COLEGIO', self.caja.pk))
            self.assertIsNotNone(disponible.fecha_recepcion)
            cambio = disponible.historial.get()
            self.assertEqual((cambio.estado_posterior, cambio.actor_id), ('EN_PODER_COLEGIO', self.caja.pk))
            self.assertTrue(DocumentoInscripcion.objects.filter(lista__inscripcion=registro, estado='PENDIENTE').exists())
            self.assertFalse(DocumentoInscripcion.objects.filter(lista__inscripcion=registro,
                aplicabilidad='POR_DEFINIR').exclude(estado='PENDIENTE').exists())
            self.assertContains(self.client.get(reverse('inscripciones:ficha', args=[registro.pk])), 'En poder del colegio')

    def test_seleccion_invalida_error_de_cobro_y_reenvio_no_dejan_escrituras_parciales(self):
        requisito = next(fila for fila in requisitos_previos(self.oferta, {}) if fila['seleccionable'])
        datos = self.entrada(nombres='Documento atomico')
        consulta = self.client.post(reverse('inscripciones:nueva'), {**datos, 'accion_registro': 'DOCUMENTOS',
            'confirmar_cobro': ''})
        self.assertEqual(consulta.status_code, 200)
        self.assertContains(consulta, f'value="{requisito["id"]}"')
        self.assertFalse(Inscripcion.objects.exists())
        datos['documentos_confirmados'] = [str(requisito['id'])]
        datos['telefono_propio'] = '123'
        invalido = self.client.post(reverse('inscripciones:nueva'), datos)
        self.assertEqual(invalido.status_code, 200)
        self.assertContains(invalido, f'value="{requisito["id"]}" checked')
        self.assertFalse(Inscripcion.objects.exists())
        datos['telefono_propio'] = ''
        datos['documentos_confirmados'] = ['999999']
        alterado = self.client.post(reverse('inscripciones:nueva'), datos)
        self.assertContains(alterado, 'La selección documental cambió')
        indefinido = next(fila for fila in requisitos_previos(self.primaria,
            {'estudia_en_colegio': True}) if fila['aplicabilidad'] == 'POR_DEFINIR')
        otro = self.entrada(self.primaria, nombres='Documento no definido')
        otro['documentos_confirmados'] = [str(indefinido['id'])]
        rechazado = self.client.post(reverse('inscripciones:nueva'), otro)
        self.assertContains(rechazado, 'La selección documental cambió')
        self.assertEqual((Inscripcion.objects.count(), HistorialDocumento.objects.count(),
            PagoInscripcion.objects.count(), MovimientoCaja.objects.count()), (0, 0, 0, 0))
        datos['documentos_confirmados'] = [str(requisito['id'])]
        with patch('apps.pagos.registration.confirmar_pago', side_effect=ValidationError('Cobro rechazado de prueba')):
            rechazo = self.client.post(reverse('inscripciones:nueva'), datos)
        self.assertContains(rechazo, 'Cobro rechazado de prueba')
        self.assertEqual((Inscripcion.objects.count(), HistorialDocumento.objects.count(),
            PagoInscripcion.objects.count(), MovimientoCaja.objects.count()), (0, 0, 0, 0))
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'), datos).status_code, 200)
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'), datos).status_code, 302)
        self.assertEqual((Inscripcion.objects.count(), HistorialDocumento.objects.count(),
            PagoInscripcion.objects.count(), MovimientoCaja.objects.count()), (1, 1, 1, 1))
