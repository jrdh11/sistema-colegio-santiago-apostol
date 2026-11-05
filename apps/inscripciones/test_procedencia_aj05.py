"""Procedencia y requisitos de CSA-AJ-05 con caja y medios de prueba aislados."""
import uuid
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.urls import reverse

from apps.academico.models import OfertaAcademica
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.documentacion.models import DocumentoInscripcion
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.models import PagoInscripcion
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .documentacion_previa import requisitos_previos
from .forms import InscripcionPagoForm
from .models import Inscripcion
from .test_http import RegistroHTTPBase
from .traslado_models import VerificacionTraslado
from .traslados import identidad


class ProcedenciaAJ05Tests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        users = get_user_model()
        cls.direccion = users.objects.create_user(username='aj05_direccion')
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.caja = users.objects.create_user(username='aj05_secretaria')
        cls.caja.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.caja.pk,
            habilitada=True, tipo_cobro='INSCRIPCION')
        call_command('configurar_documentos_2027', actor_id=cls.direccion.pk, stdout=StringIO())

    def setUp(self):
        super().setUp()
        self.client.force_login(self.caja)
        asegurar_jornada_pruebas(actor=self.caja)

    def entrada(self, oferta=None, **cambios):
        datos = self.obtener_datos(oferta=oferta or self.oferta,
            encargado_nombre_completo='Responsable ficticio AJ05', **cambios)
        from apps.pagos.recepcion import firmar_tarifas_mostradas

        datos.update(accion_registro='PAGO', modalidad_pago='TOTAL', confirmar_cobro='on',
            revision_cobro=firmar_tarifas_mostradas(actor=self.caja, token=datos['token_registro']))
        return datos

    def test_prekinder_no_conserva_procedencia_ficticia(self):
        datos = self.entrada(estudia_en_colegio='on',
            establecimiento_origen='Colegio ficticio', tipo_establecimiento='PUBLICO')
        form = InscripcionPagoForm(datos, actor=self.caja)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['tipo_ingreso'], 'PRIMER_INGRESO')
        self.assertEqual(form.cleaned_data['establecimiento_origen'], '')
        self.assertFalse(form.cleaned_data['estudia_en_colegio'])
        respuesta = self.client.post(reverse('inscripciones:nueva'), datos)
        self.assertEqual(respuesta.status_code, 302, dict(respuesta.context['form'].errors) if respuesta.context else None)
        registro = Inscripcion.objects.get()
        self.assertEqual((registro.estado, registro.tipo_ingreso, registro.establecimiento_origen),
            ('INSCRITO', 'PRIMER_INGRESO', ''))
        self.assertEqual((PagoInscripcion.objects.count(), MovimientoCaja.objects.count()), (1, 1))

    def test_primer_ingreso_solo_grados_iniciales_y_sin_certificado_anterior(self):
        ofertas = [OfertaAcademica.objects.get(ciclo_escolar__anio=2027,
            nivel__codigo=nivel, grado__codigo=grado) for nivel, grado in (
                ('preprimaria', 'kinder'), ('preprimaria', 'preparatoria'), ('primaria', 'primero'))]
        for oferta in ofertas:
            with self.subTest(grado=oferta.grado.codigo):
                filas = requisitos_previos(oferta, {'primer_ingreso_escolar': True})
                certificado = next(f for f in filas if f['nombre'].lower().startswith('certificación de estudios'))
                self.assertEqual(certificado['aplicabilidad'], 'NO_APLICA')
                datos = self.entrada(oferta=oferta, estudia_en_colegio='', primer_ingreso_escolar='on')
                form = InscripcionPagoForm(datos, actor=self.caja)
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data['tipo_ingreso'], 'PRIMER_INGRESO')
                self.assertIs(form.cleaned_data['curso_grado_anterior'], False)
        otro = OfertaAcademica.objects.get(ciclo_escolar__anio=2027,
            nivel__codigo='primaria', grado__codigo='segundo')
        datos = self.entrada(oferta=otro, estudia_en_colegio='', primer_ingreso_escolar='on')
        self.assertIn('primer_ingreso_escolar', InscripcionPagoForm(datos, actor=self.caja).errors)

    def test_traslado_reingreso_coexisten_con_autoridad_previa_sin_codigo_visible(self):
        with patch('apps.inscripciones.ingreso.fecha_local', return_value=date(2027, 5, 10)):
            datos = self.entrada(oferta=self.primaria, estudia_en_colegio='on', es_traslado='on',
                establecimiento_origen='Escuela externa ficticia', tipo_establecimiento='PUBLICO')
            self.assertFalse(InscripcionPagoForm(datos, actor=self.caja).is_valid())
            contexto = {**datos, 'oferta': self.primaria,
                'fecha_nacimiento': date.fromisoformat(datos['fecha_nacimiento']),
                'fecha_traslado': date(2027, 5, 9)}
            verificacion = VerificacionTraslado.objects.create(token=uuid.uuid4(),
                datos=identidad(contexto), referencia='Acta ficticia AJ05', verificado_por=self.direccion)
            form = InscripcionPagoForm(datos, actor=self.caja)
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data['tipo_ingreso'], 'TRASLADO')
            self.assertEqual(form.cleaned_data['fecha_traslado'], date(2027, 5, 9))
            respuesta = self.client.post(reverse('inscripciones:nueva'), datos)
            self.assertEqual(respuesta.status_code, 302, dict(respuesta.context['form'].errors) if respuesta.context else None)
            verificacion.refresh_from_db()
            self.assertEqual(verificacion.inscripcion.tipo_ingreso, 'TRASLADO')
            self.assertTrue(verificacion.inscripcion.estudia_en_colegio)
            self.assertEqual(verificacion.inscripcion.traslado_verificado_por_id, self.direccion.pk)
            self.assertNotContains(self.client.get(reverse('inscripciones:nueva')),
                'Código de verificación previa de traslado')

    def test_documentos_marcados_y_cobro_se_confirman_juntos(self):
        requisito = next(f for f in requisitos_previos(self.primaria,
            {'estudia_en_colegio': True}) if f['seleccionable'])
        datos = self.entrada(oferta=self.primaria,
            documentos_confirmados=[str(requisito['id'])])
        datos['telefono_propio'] = '123'
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'), datos).status_code, 200)
        self.assertFalse(Inscripcion.objects.exists())
        self.assertFalse(DocumentoInscripcion.objects.exists())
        datos['telefono_propio'] = ''
        respuesta = self.client.post(reverse('inscripciones:nueva'), datos)
        self.assertEqual(respuesta.status_code, 302, dict(respuesta.context['form'].errors) if respuesta.context else None)
        self.assertEqual(Inscripcion.objects.get().estado, 'INSCRITO')
        self.assertEqual(DocumentoInscripcion.objects.get(requisito_id=requisito['id']).estado,
            'EN_PODER_COLEGIO')
        self.assertTrue(DocumentoInscripcion.objects.filter(estado='PENDIENTE').exists())
        self.assertEqual((PagoInscripcion.objects.count(), MovimientoCaja.objects.count()), (1, 1))
