"""Seis escenarios de recepción integrada, exclusivamente en SQLite aislada."""
import uuid
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError, PermissionDenied
from django.test import override_settings
from django.urls import reverse
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.usuarios.personal_services import habilitar_caja_personal
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.pagos.registration import registrar_inscripcion_con_pago
from apps.pagos.recepcion import revisar_recepcion
from apps.pagos.models import PagoInscripcion
from apps.pagos.mensual_models import PagoMensualidad
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.recepcion_models import RecepcionInscripcion
from apps.estudiantes.models import Estudiante, Encargado
from .test_http import RegistroHTTPBase, imagen_ficticia
from .forms import InscripcionPagoForm
from .models import Inscripcion
from .services import registrar_preinscripcion


class PagoIntegradoTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.direccion=get_user_model().objects.create_user(username='integrado_direccion')
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.caja=get_user_model().objects.create_user(username='integrado_caja')
        cls.caja.groups.add(Group.objects.get(name=SECRETARIAT))
        for tipo in ('INSCRIPCION','MENSUALIDAD'):
            habilitar_caja_personal(actor=cls.direccion,objetivo_pk=cls.caja.pk,habilitada=True,tipo_cobro=tipo)

    def setUp(self):
        super().setUp()
        self.client.force_login(self.caja)
        self.jornada=asegurar_jornada_pruebas(actor=self.caja)

    def preparar(self, meses=(), **cambios):
        raw=self.obtener_datos(accion_registro='REVISION',encargado_nombre_completo='María de la Cruz',meses_pago=list(meses),**cambios)
        form=InscripcionPagoForm(raw,actor=self.caja)
        self.assertTrue(form.is_valid(),form.errors)
        datos=form.cleaned_data
        revision,firma=revisar_recepcion(actor=self.caja,datos=datos,token=datos['token_registro'],meses=meses)
        return raw,datos,revision,firma

    def cobrar_integrado(self, datos, firma, meses=(), **extra):
        return registrar_inscripcion_con_pago(actor=self.caja,datos=datos,
            token_registro=datos['token_registro'],confirmado=True,meses=meses,revision=firma,**extra)

    def test_nueva_exige_pago_completo_y_revision(self):
        raw,datos,revision,firma=self.preparar()
        with self.assertRaises(ValidationError): registrar_preinscripcion(actor=self.caja,datos=datos,token_registro=datos['token_registro'])
        with self.assertRaises(ValidationError): self.cobrar_integrado(datos,'')
        with self.assertRaises(ValidationError): self.cobrar_integrado(datos,firma,monto='1.00')
        raw['accion_registro'] = 'PREINSCRIPCION'
        self.assertIn('accion_registro', self.client.post(reverse('inscripciones:nueva'), raw).context['form'].errors)
        self.assertFalse(Inscripcion.objects.exists())
        self.assertFalse(Estudiante.objects.exists())
        self.assertFalse(Encargado.objects.exists())
        registro,pago,_=self.cobrar_integrado(datos,firma)
        self.assertEqual(registro.estado,'INSCRITO')
        self.assertFalse(Inscripcion.objects.filter(estado='PREINSCRITO').exists())
        self.assertEqual(pago.saldo_restante,0)
        self.assertEqual(MovimientoCaja.objects.count(),1)
        self.assertFalse(PagoMensualidad.objects.exists())

    def test_registro_sin_recepcion_y_cobro_directo_historico_bloqueados(self):
        from django.db import transaction
        from .services import _registrar_expediente
        from apps.pagos.services import confirmar_pago

        _, datos, _, _ = self.preparar()
        with transaction.atomic(), self.assertRaises(ValidationError):
            _registrar_expediente(actor=self.caja, datos=datos,
                                  token_registro=datos["token_registro"])
        self.assertFalse(Inscripcion.objects.exists())
        historico = self.registrar(nombres="Expediente histórico ficticio")
        url = reverse("pagos:registrar_abono", args=[historico.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"monto": str(historico.costo_inscripcion)}).status_code, 403)
        with patch("apps.pagos.services._fixture_historica_aislada", return_value=False):
            with self.assertRaisesMessage(ValidationError, "registro histórico sin formalizar"):
                confirmar_pago(actor=self.caja, inscripcion=historico,
                    monto=historico.costo_inscripcion, token_operacion=uuid.uuid4(), confirmado=True)
        self.assertEqual(Inscripcion.objects.get(pk=historico.pk).estado, "PREINSCRITO")
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertEqual(self.client.get(reverse("pagos:historial", args=[historico.pk])).status_code, 200)

    def test_sin_caja_o_autorizacion_no_crea_registros(self):
        raw,datos,revision,firma=self.preparar()
        with patch('apps.pagos.caja_services.jornada_para_cobro',side_effect=ValidationError('Caja cerrada')):
            with self.assertRaises(ValidationError): self.cobrar_integrado(datos,firma)
        with self.assertRaises(PermissionDenied):
            revisar_recepcion(actor=self.direccion,datos=datos,token=datos['token_registro'])
        self.assertFalse(Estudiante.objects.exists())
        self.assertFalse(Encargado.objects.exists())
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertNotContains(self.client.get(reverse('inscripciones:nueva')),'Guardar preinscripción')
        # El traslado conserva autoridad separada sin crear una preinscripción.
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from django.test import Client
        from apps.pagos.testing import cerrar_jornada_vacia_pruebas
        from .traslado_models import VerificacionTraslado
        cerrar_jornada_vacia_pruebas(jornada=self.jornada,contador=self.caja,autoridad=self.caja)
        with patch('django.utils.timezone.now',return_value=datetime(2027,5,10,10,tzinfo=ZoneInfo('America/Guatemala'))):
            self.client.force_login(self.caja)
            asegurar_jornada_pruebas(actor=self.caja)
            url=reverse('inscripciones:verificar_traslado')
            self.assertEqual(self.client.get(url).status_code,403)
            autoridad=Client(enforce_csrf_checks=True);autoridad.force_login(self.direccion)
            pagina=autoridad.get(url)
            propuesta=dict(nombres='Traslado verificado',apellidos='Prueba HTTP',fecha_nacimiento='2022-04-10',
                oferta=self.primaria.pk,establecimiento_origen='Escuela de origen ficticia',tipo_establecimiento='PUBLICO',
                fecha_traslado='2027-05-10',inicio_ciclo_en_origen='on',referencia='Acta de verificación ficticia',
                confirmar='on',token=pagina.context['form']['token'].value())
            self.assertEqual(autoridad.post(url,propuesta).status_code,403)
            propuesta['csrfmiddlewaretoken']=autoridad.cookies['csrftoken'].value
            resultado=autoridad.post(url,propuesta)
            self.assertFalse(resultado.context['form'].errors)
            verificacion=VerificacionTraslado.objects.get()
            self.assertFalse(Inscripcion.objects.exists())
            raw=self.obtener_datos(oferta=self.primaria,nombres=propuesta['nombres'],tipo_ingreso='TRASLADO',estudia_en_colegio='',
                establecimiento_origen=propuesta['establecimiento_origen'],tipo_establecimiento='PUBLICO',
                fecha_traslado=propuesta['fecha_traslado'],inicio_ciclo_en_origen='on',
                verificacion_traslado=str(verificacion.identificador))
            respuesta=self.post_integrado(raw)
            self.assertEqual(respuesta.status_code,200)
            self.assertContains(respuesta, 'Inscripción confirmada')
            verificacion.refresh_from_db()
            self.assertEqual(verificacion.inscripcion.estado,'INSCRITO')
            self.assertEqual(verificacion.inscripcion.traslado_verificado_por_id,self.direccion.pk)
            with self.assertRaises(ValidationError):
                from .traslados import resolver_verificacion
                resolver_verificacion({'verificacion_traslado':verificacion.identificador},self.caja)

    def test_meses_individuales_resumen_http_y_comprobante(self):
        raw,datos,revision,firma=self.preparar((1,3))
        esperado=Decimal(revision['inscripcion'])+2*self.oferta.tarifa_vigente.mensualidad
        respuesta=self.client.post(reverse('inscripciones:nueva'),raw)
        self.assertEqual(respuesta.status_code,200)
        self.assertContains(respuesta,'TOTAL GENERAL A RECIBIR')
        raw.update(accion_registro='PAGO',revision_cobro=respuesta.context['firma_revision'],confirmar_cobro='on')
        respuesta=self.client.post(reverse('inscripciones:nueva'),raw)
        self.assertEqual(respuesta.status_code,200)
        self.assertContains(respuesta, 'Entrega inicial de accesos')
        recibo=RecepcionInscripcion.objects.get()
        self.assertEqual(Decimal(recibo.detalle['total']),esperado)
        self.assertEqual(PagoMensualidad.objects.count(),2)
        self.assertEqual(MovimientoCaja.objects.count(),3)
        recepcion = self.client.get(reverse('pagos:recepcion_integrada',args=[recibo.pago_inscripcion.identificador]))
        self.assertContains(recepcion, 'Imprimir convenio')
        self.assertContains(recepcion, 'Imprimir comprobante')
        self.assertLess(recepcion.content.index(b'Imprimir convenio'), recepcion.content.index(b'Imprimir comprobante'))
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'),raw).status_code,302)
        self.assertEqual(MovimientoCaja.objects.count(),3)

    def test_todo_el_anio_diez_meses_total_exacto(self):
        meses=tuple(range(1,11))
        _,datos,revision,firma=self.preparar(meses)
        registro,pago,_=self.cobrar_integrado(datos,firma,meses)
        self.assertEqual(PagoMensualidad.objects.count(),10)
        self.assertEqual(MovimientoCaja.objects.count(),11)
        total=sum(MovimientoCaja.objects.values_list('monto',flat=True),Decimal('0.00'))
        self.assertEqual(total,registro.costo_inscripcion+10*registro.costo_mensualidad)
        self.assertEqual(total,Decimal(revision['total']))
        self.assertEqual(registro.mensualidades.count(),10)
        self.client.force_login(self.direccion)
        reporte=self.client.get(reverse('pagos:finanzas',args=['recaudacion']))
        self.assertEqual(dict(reporte.context['datos']['resumen'])['Bruto académico'],total)
        panel=self.client.get(reverse('core:dashboard'))
        self.assertEqual(panel.context['indicadores']['academico']['inscritos'],1)
        self.assertEqual(panel.context['indicadores']['academico']['preinscritos'],0)

    def test_atomicidad_reintentos_y_fotografia(self):
        _,datos,revision,firma=self.preparar((1,2))
        datos['fotografia']=imagen_ficticia()
        from apps.pagos.mensual_services import confirmar_pago_mensualidad
        veces=[]
        def fallo(**kw):
            veces.append(kw)
            if len(veces)==2: raise ValidationError('Fallo del segundo mes')
            return confirmar_pago_mensualidad(**kw)
        with patch('apps.pagos.mensual_services.confirmar_pago_mensualidad',side_effect=fallo):
            with self.assertRaises(ValidationError): self.cobrar_integrado(datos,firma,(1,2))
        self.assertFalse(Inscripcion.objects.exists())
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(PagoMensualidad.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())
        self.assertFalse(self.archivos_media())
        datos['fotografia']=imagen_ficticia()
        registro,pago,_=self.cobrar_integrado(datos,firma,(1,2))
        self.assertTrue(registro.estudiante.fotografia_disponible)
        _,repetido,creada=self.cobrar_integrado(datos,firma,(1,2))
        self.assertEqual(pago.pk,repetido.pk)
        self.assertFalse(creada)
        self.assertEqual(MovimientoCaja.objects.count(),3)

    def test_importes_cambiantes_beca_y_permisos(self):
        _,datos,revision,firma=self.preparar((1,))
        from apps.academico.models import TarifaAcademica
        TarifaAcademica.objects.filter(pk=self.oferta.tarifa_vigente.pk).update(inscripcion=Decimal('251.00'))
        with self.assertRaises(ValidationError): self.cobrar_integrado(datos,firma,(1,))
        self.assertFalse(Inscripcion.objects.exists())
        habilitar_caja_personal(actor=self.direccion,objetivo_pk=self.caja.pk,habilitada=False,tipo_cobro='MENSUALIDAD')
        with self.assertRaises(PermissionDenied): self.cobrar_integrado(datos,firma,(1,))
        revision,firma=revisar_recepcion(actor=self.caja,datos=datos,token=datos['token_registro'])
        self.cobrar_integrado(datos,firma)
        self.assertEqual(MovimientoCaja.objects.count(),1)
        # Regularización histórica conserva fecha/documentos y beca aprobada.
        from apps.pagos.beca_services import solicitar_beca,resolver_beca
        from apps.pagos.services import confirmar_pago,resumen_inscripcion
        from apps.pagos.mensual_services import resumen_mensualidad
        historica=self.registrar(nombres='Histórica con beca aprobada')
        fecha=historica.fecha_registro
        documentos=list(historica.lista_documental.values_list('pk',flat=True))
        beca=solicitar_beca(actor=self.caja,inscripcion=historica,token_operacion=uuid.uuid4(),datos={
            'tipo':'INTERNA','porcentaje':100,'monto_fijo':None,'mes_inicial':1,'mes_final':10,
            'tercero_financiador':'','motivo':'Beca histórica aprobada de prueba'})
        resolver_beca(actor=self.direccion,beca=beca,accion='APROBADA',motivo='Aprobación de prueba')
        with self.assertRaises(ValidationError):
            confirmar_pago(actor=self.caja,inscripcion=historica,monto='1.00',token_operacion=uuid.uuid4(),confirmado=True)
        confirmar_pago(actor=self.caja,inscripcion=historica,monto=historica.costo_inscripcion,token_operacion=uuid.uuid4(),confirmado=True)
        historica.refresh_from_db()
        self.assertEqual(historica.fecha_registro,fecha)
        self.assertEqual(list(historica.lista_documental.values_list('pk',flat=True)),documentos)
        self.assertEqual(resumen_inscripcion(historica)['saldo'],0)
        self.assertTrue(all(resumen_mensualidad(c)['saldo']==0 for c in historica.mensualidades.all()))

    def test_comprobante_consolidado_diez_meses_sin_ingreso_duplicado(self):
        meses=tuple(range(1,11))
        _,datos,_,firma=self.preparar(meses)
        _,pago,_=self.cobrar_integrado(datos,firma,meses)
        recibo=RecepcionInscripcion.objects.get(pago_inscripcion=pago)
        with override_settings(CSA_SYSTEM_URL='https://csa.ejemplo.edu.gt'):
            respuesta=self.client.get(reverse('pagos:recepcion_integrada',args=[pago.identificador]))
        self.assertEqual(respuesta.status_code,200)
        self.assertContains(respuesta,'class="pre03-copy"',count=2)
        self.assertContains(respuesta,'Mensualidades enero–octubre',count=2)
        self.assertContains(respuesta,'<th scope="row">TOTAL</th>',count=2)
        self.assertNotContains(respuesta,'No constituye factura fiscal')
        self.assertContains(respuesta,'Atendido por',count=1)
        self.assertContains(respuesta,f'<dt>Atendido por</dt><dd>{self.caja.username}</dd>',count=1)
        self.assertContains(respuesta,'pre03-copy-label">Estudiante',count=1)
        self.assertContains(respuesta,'https://csa.ejemplo.edu.gt/',count=1)
        with override_settings(CSA_SYSTEM_URL='https://csa.ejemplo.edu.gt'):
            reimpresion=self.client.get(reverse('pagos:comprobante',args=[pago.identificador]))
        self.assertContains(reimpresion,'class="pre03-copy"',count=2)
        self.assertContains(reimpresion,'https://csa.ejemplo.edu.gt/',count=1)
        self.assertNotContains(reimpresion,'Contraseña temporal')
        for mensualidad in PagoMensualidad.objects.all():
            self.assertNotContains(respuesta,mensualidad.referencia)
        esperado=pago.monto+sum(PagoMensualidad.objects.values_list('monto',flat=True),Decimal('0.00'))
        self.assertEqual(Decimal(recibo.detalle['total']),esperado)
        self.assertEqual(sum(MovimientoCaja.objects.values_list('monto',flat=True),Decimal('0.00')),esperado)
        self.assertEqual(MovimientoCaja.objects.count(),11)
