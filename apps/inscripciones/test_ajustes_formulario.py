"""Cuatro regresiones agrupadas; usuarios y medios exclusivamente de pruebas."""
from datetime import date
from io import StringIO
from unittest.mock import patch
from django.core.management import call_command
from django.urls import reverse
from apps.estudiantes.models import Encargado, EstudianteEncargado
from apps.pagos.models import PagoInscripcion
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.testing import asegurar_jornada_pruebas
from .test_http import RegistroHTTPBase, imagen_ficticia
from . import test_pago_integrado as integrado
from .forms import InscripcionPagoForm
from .models import Inscripcion


class AjustesFormularioTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from apps.core.role_catalog import DIRECTION, SECRETARIAT
        from apps.usuarios.personal_services import habilitar_caja_personal
        cls.direccion=get_user_model().objects.create_user(username='aj_direccion')
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.caja=get_user_model().objects.create_user(username='aj_secretaria')
        cls.caja.groups.add(Group.objects.get(name=SECRETARIAT))
        for tipo in ('INSCRIPCION','MENSUALIDAD'):
            habilitar_caja_personal(actor=cls.direccion,objetivo_pk=cls.caja.pk,habilitada=True,tipo_cobro=tipo)
        call_command('configurar_documentos_2027',actor_id=cls.direccion.pk,stdout=StringIO())

    def setUp(self):
        super().setUp()
        self.client.force_login(self.caja)
        self.jornada=asegurar_jornada_pruebas(actor=self.caja)

    preparar=integrado.PagoIntegradoTests.preparar
    cobrar_integrado=integrado.PagoIntegradoTests.cobrar_integrado

    def test_fotografia_privada_y_ampliacion(self):
        _,datos,_,firma=self.preparar()
        datos['fotografia']=imagen_ficticia()
        registro,_,_=self.cobrar_integrado(datos,firma)
        ficha=self.client.get(reverse('inscripciones:ficha',args=[registro.pk]))
        self.assertContains(ficha,'data-photo-dialog')
        self.assertContains(ficha,'data-photo-enlarge')
        url=reverse('estudiantes:foto',args=[registro.estudiante.numero_expediente])
        imagen=self.client.get(url)
        self.assertEqual(imagen.status_code,200)
        imagen.close()
        self.client.logout()
        self.assertNotEqual(self.client.get(url).status_code,200)
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(reverse('inscripciones:documentacion_previa'),{'oferta':self.oferta.pk}).status_code,403)

    def test_buscadores_nombre_acentuado_y_reutilizacion(self):
        original=self.registrar(encargado_nombre_completo='MARÍA DE LA CRUZ')
        encargado=original.estudiante.encargados.get(principal=True).encargado
        raw=self.obtener_datos(nombres='Segundo hijo',accion_registro='REVISION')
        consulta=self.client.get(reverse('inscripciones:buscar_encargados'),{'q':'María','token_registro':raw['token_registro']})
        self.assertEqual(consulta.status_code,200)
        resultado=consulta.json()['resultados'][0]
        self.assertEqual(resultado['referencia'],encargado.pk)
        self.assertNotIn('direccion',resultado)
        raw.update(encargado_nombre_completo=resultado['nombre_completo'],encargado_telefono=resultado['telefono'],
            encargado_telefono_alternativo=resultado['telefono_alternativo'],encargado_seleccion=resultado['seleccion'])
        form=InscripcionPagoForm(raw,actor=self.caja)
        self.assertTrue(form.is_valid(),form.errors)
        from apps.pagos.recepcion import revisar_recepcion
        _,firma=revisar_recepcion(actor=self.caja,datos=form.cleaned_data,token=raw['token_registro'])
        nuevo,_,_=self.cobrar_integrado(form.cleaned_data,firma)
        self.assertEqual(Encargado.objects.count(),1)
        self.assertEqual(EstudianteEncargado.objects.filter(encargado=encargado).count(),2)
        raw['encargado_nombre_completo']='Otra identidad'
        self.assertFalse(InscripcionPagoForm(raw,actor=self.caja).is_valid())
        listado=self.client.get(reverse('inscripciones:listado'),{'q':'Segundo','ciclo_escolar':nuevo.ciclo_escolar_id})
        self.assertEqual(listado.context['page_obj'].paginator.count,1)
        self.assertContains(listado,'listado_filtros.js?v=csarev04c1')
        self.assertContains(listado,'data-back-top')

    def test_origen_simplificado_desconocidos_y_limite(self):
        raw=self.obtener_datos(oferta=self.primaria,accion_registro='REVISION',curso_grado_anterior='true',curso_preparatoria='true',dispone_codigo_personal='false')
        raw.pop('tipo_ingreso')
        form=InscripcionPagoForm(raw,actor=self.caja)
        self.assertTrue(form.is_valid(),form.errors)
        self.assertEqual(form.cleaned_data['tipo_ingreso'],'REINGRESO')
        for campo in ('curso_grado_anterior','curso_preparatoria','dispone_codigo_personal'):
            self.assertIsNone(form.cleaned_data[campo])
        previa=self.client.get(reverse('inscripciones:documentacion_previa'),{'oferta':self.primaria.pk,'estudia_en_colegio':'on'})
        self.assertContains(previa,'Pendiente de definir requisito')
        self.assertContains(previa,'Por verificar en archivo')
        desconocidos=self.client.get(reverse('inscripciones:documentacion_previa'),{'oferta':self.primaria.pk})
        self.assertContains(desconocidos,'Pendiente de definir requisito')
        ciclo = self.primaria.ciclo_escolar
        ciclo.fecha_limite_ordinaria = date(2027, 3, 31)
        ciclo.save(update_fields=['fecha_limite_ordinaria'])
        with patch('apps.inscripciones.ingreso.fecha_local',return_value=date(2027,4,1)):
            raw.update(accion_registro='PAGO',confirmar_cobro='on',modalidad_pago='TOTAL',estudia_en_colegio='',establecimiento_origen='',tipo_establecimiento='')
            tardio=InscripcionPagoForm(raw,actor=self.caja)
            self.assertFalse(tardio.is_valid())
            self.assertIn('traslado',str(tardio.errors))
        self.assertFalse(Inscripcion.objects.exists())

    def test_checklist_sin_escrituras_y_flujo_completo(self):
        raw=self.obtener_datos(accion_registro='REVISION',encargado_nombre_completo='Contacto nuevo')
        raw.pop('tipo_ingreso')
        for _ in range(2):
            r=self.client.get(reverse('inscripciones:documentacion_previa'),{'oferta':self.oferta.pk})
            self.assertEqual(r.status_code,200)
        self.assertFalse(Inscripcion.objects.exists())
        self.assertFalse(PagoInscripcion.objects.exists())
        revision=self.client.post(reverse('inscripciones:nueva'),raw)
        self.assertContains(revision,'Documentación necesaria')
        self.assertNotContains(revision,'name="curso_grado_anterior"')
        self.assertNotContains(revision,'name="tipo_ingreso"')
        self.assertNotContains(revision,'name="observaciones"')
        self.assertContains(revision,'Subir foto')
        raw.update(accion_registro='PAGO',revision_cobro=revision.context['firma_revision'],confirmar_cobro='on')
        respuesta=self.client.post(reverse('inscripciones:nueva'),raw)
        self.assertEqual(respuesta.status_code,200)
        registro=Inscripcion.objects.get()
        self.assertEqual(registro.estado,'INSCRITO')
        self.assertEqual(registro.lista_documental.get(vigente=True).finalidad,'ENTREGA')
        self.assertFalse(registro.lista_documental.get(vigente=True).documentos.exclude(estado='PENDIENTE').exists())
        self.assertEqual(MovimientoCaja.objects.count(),1)
        self.assertEqual(self.client.post(reverse('inscripciones:nueva'),raw).status_code,302)
        self.assertEqual(MovimientoCaja.objects.count(),1)
