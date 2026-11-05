"""Seis escenarios institucionales, exclusivamente en bases y medios aislados."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch
from django.test import TransactionTestCase, Client
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.db import connections, close_old_connections
from apps.pagos import test_pagos_completos as preparacion
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.pagos.services import confirmar_pago
from apps.pagos.mensual_services import confirmar_pago_mensualidad, resumen_mensualidad
from apps.pagos.mensual_models import Mensualidad, PagoMensualidad
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.indicadores import resumen_financiero_ciclo
from apps.pagos.reportes_financieros import estado_cuenta
from apps.pagos.mora_services import GT, estimar_mora
from apps.academico.models import OfertaAcademica, TarifaAcademica, ActualizacionTarifaria, Carrera
from apps.academico import tarifas
from .models import Inscripcion
from .retiros import retirar
from .retiro_models import RetiroInscripcion


class RetirosTarifasTests(TransactionTestCase):
    serialized_rollback = True
    datos = preparacion.PagosCompletosTests.datos
    obtener_datos = preparacion.PagosCompletosTests.obtener_datos
    registrar = preparacion.PagosCompletosTests.registrar

    def setUp(self):
        preparacion.PagosCompletosTests.setUp(self)
        self.jornada = asegurar_jornada_pruebas(actor=self.caja)

    def formal(self, **kw):
        registro = self.registrar(nombres='Prueba retiro '+uuid.uuid4().hex[:8], **kw)
        confirmar_pago(actor=self.caja, inscripcion=registro, monto=registro.costo_inscripcion, token_operacion=uuid.uuid4(), confirmado=True)
        registro.refresh_from_db()
        return registro

    def retiro(self, registro, fecha=date(2027,5,15), **kw):
        return retirar(actor=kw.pop('actor',self.direccion), inscripcion=registro, fecha_efectiva=fecha,
            motivo=kw.pop('motivo','Retiro sintético'), token=kw.pop('token',uuid.uuid4()), confirmado=kw.pop('confirmado',True), **kw)

    def pagar(self, cuota, token=None):
        return confirmar_pago_mensualidad(actor=self.caja, mensualidad=cuota, monto=cuota.importe_neto,
            confirmado=True, token_operacion=token or uuid.uuid4())[0]

    def test_retiro_autorizado_fecha_trazabilidad_csrf(self):
        r=self.formal(); self.ahora=datetime(2027,5,20,10,tzinfo=GT)
        antes=list(MovimientoCaja.objects.values())
        for actor in (self.caja,self.ordinario,self.tecnico):
            with self.assertRaises(PermissionDenied): self.retiro(r,actor=actor)
        for fecha in (date(2026,12,31),date(2027,5,21)):
            with self.assertRaises(ValidationError): self.retiro(r,fecha=fecha)
        for kw in ({'confirmado':False},{'motivo':' '}):
            with self.assertRaises(ValidationError): self.retiro(r,**kw)
        url=reverse('inscripciones:retirar',args=[r.pk]); c=Client(enforce_csrf_checks=True);c.force_login(self.coordinacion)
        pagina=c.get(url);self.assertEqual(pagina.status_code,200)
        self.assertContains(pagina,'value="2027-05-20"')
        self.assertFalse(RetiroInscripcion.objects.exists())
        post=dict(fecha_efectiva='2027-05-15',motivo='Traslado familiar sintético',confirmado='on',revision=pagina.context['form']['revision'].value())
        self.assertEqual(c.post(url,post).status_code,403)
        post['csrfmiddlewaretoken']=c.cookies['csrftoken'].value
        self.assertEqual(c.post(url,post).status_code,302)
        self.assertEqual(c.post(url,post).status_code,302)
        r.refresh_from_db();self.assertEqual(r.estado,'RETIRADO')
        self.assertEqual(r.retiro.registrado_por_id,self.coordinacion.pk)
        self.assertEqual(list(MovimientoCaja.objects.values()),antes)
        with self.assertRaises(ValidationError): self.retiro(r)
        with self.assertRaises(ValidationError): r.retiro.delete()
        with self.assertRaises(ValidationError): RetiroInscripcion.objects.all().update(motivo='Cambio')
        self.assertContains(c.get(reverse('inscripciones:ficha',args=[r.pk])),'RETIRADO')
        self.assertNotContains(c.get(reverse('inscripciones:ficha',args=[r.pk])),'Retirar estudiante')

    def test_suspension_meses_saldos_mora_becas_y_eventos(self):
        registros=[self.formal() for _ in range(4)]
        from apps.pagos import test_eventos as eventos
        from apps.pagos.evento_services import destinatarios, preview, publicar
        e=eventos.EventosTests.evento(self)
        previa=preview(actor=self.coordinacion,evento=e)
        publicar(actor=self.coordinacion,evento=e,token=previa['token'],confirmado=True)
        invitaciones=list(e.solicitudes.values())
        self.ahora=datetime(2027,12,20,10,tzinfo=GT)
        for r,fecha,cantidad in zip(registros,(date(2027,1,1),date(2027,5,15),date(2027,10,15),date(2027,11,1)),(9,5,0,0)):
            self.retiro(r,fecha=fecha)
            self.assertEqual(r.mensualidades.filter(suspension_retiro__isnull=False).count(),cantidad)
            self.assertEqual(r.mensualidades.count(),10)
            for c in r.mensualidades.all():
                resumen=resumen_mensualidad(c)
                self.assertEqual(resumen['saldo'],Decimal('0') if c.suspension_retiro_id else c.importe_neto)
                if c.suspension_retiro_id:self.assertFalse(estimar_mora(c)['elegible'])
        balance=resumen_financiero_ciclo(actor=self.direccion,ciclo=self.oferta.ciclo_escolar)
        self.assertEqual(balance['saldo_mensualidades'],26*Decimal('140'))
        self.assertEqual(balance['recaudacion']['Inscripciones'],4*Decimal('250'))
        cuenta=estado_cuenta(actor=self.direccion,inscripcion=registros[1])
        self.assertEqual(dict(cuenta['resumen'])['Saldo de mensualidades habilitadas'],Decimal('700'))
        self.assertFalse(destinatarios(e)[0])
        self.assertEqual(invitaciones,list(e.solicitudes.values()))
        self.client.force_login(self.direccion)
        listado=self.client.get(reverse('inscripciones:listado'),{'estado':'RETIRADO'})
        self.assertEqual(listado.context['page_obj'].paginator.count,4)
        reporte=self.client.get(reverse('inscripciones:reportes'),{'ciclo_escolar':self.oferta.ciclo_escolar_id})
        self.assertEqual((reporte.context['resumen']['retirados'],reporte.context['resumen']['inscritos']),(4,0))
        from apps.core.dashboard_services import indicadores_dashboard
        from django.http import QueryDict
        dashboard=indicadores_dashboard(actor=self.direccion,parametros=QueryDict('ciclo_escolar='+str(self.oferta.ciclo_escolar_id)))
        self.assertEqual(dashboard['academico']['retirados'],4)
        self.assertEqual(dashboard['academico']['inscritos'],0)

    def test_anticipos_y_mora_conservados_sin_devolucion(self):
        r=self.formal(); c=r.mensualidades.get(mes=6); token=uuid.uuid4();p=self.pagar(c,token)
        from apps.pagos.mora_models import ConfiguracionMora, CargoMora
        config=ConfiguracionMora.objects.create(ciclo=r.ciclo_escolar,version=1,habilitada=False,actor=self.direccion,motivo='Prueba')
        cargo=CargoMora.objects.create(mensualidad=r.mensualidades.get(mes=7),configuracion=config,vencimiento=date(2027,7,7),inicio_mora=date(2027,7,8),confirmado_por=self.direccion,fundamento={'prueba':'cargo histórico sintético'})
        antes=(list(PagoMensualidad.objects.values()),list(MovimientoCaja.objects.values()),list(CargoMora.objects.values()))
        self.ahora=datetime(2027,8,1,10,tzinfo=GT);retiro=self.retiro(r)
        self.assertEqual(antes,(list(PagoMensualidad.objects.values()),list(MovimientoCaja.objects.values()),list(CargoMora.objects.values())))
        c.refresh_from_db();s=resumen_mensualidad(c)
        self.assertEqual(s['saldo'],0);self.assertEqual(s['total_pagado'],p.monto)
        self.assertIn('PAGADA',s['estado_financiero'])
        self.assertEqual(self.pagar(c,token).pk,p.pk)
        self.assertTrue(next(d for d in retiro.detalle if d['mensualidad']==cargo.mensualidad_id)['revision'])
        # A 100% internal scholarship and external financing keep their evidence.
        self.ahora=datetime(2027,1,1,10,tzinfo=GT)
        from apps.pagos.beca_services import solicitar_beca,resolver_beca
        from apps.pagos.testing_historico import beca_externa_historica
        for tipo in ('INTERNA','EXTERNA'):
            previo=self.registrar(nombres='Beca '+tipo)
            b=(beca_externa_historica(actor=self.caja,inscripcion=previo,porcentaje='100',
                tercero_financiador='Entidad ficticia',motivo='Prueba') if tipo=='EXTERNA' else
                solicitar_beca(actor=self.caja,inscripcion=previo,datos=dict(tipo=tipo,porcentaje='100',monto_fijo=None,mes_inicial=1,mes_final=10,tercero_financiador='',motivo='Prueba'),token_operacion=uuid.uuid4()))
            if tipo=='INTERNA': resolver_beca(actor=self.direccion,beca=b,accion='APROBADA',motivo='Prueba aprobada')
            confirmar_pago(actor=self.caja,inscripcion=previo,monto=previo.costo_inscripcion,token_operacion=uuid.uuid4(),confirmado=True)
            previo.refresh_from_db();original=list(previo.mensualidades.values('importe_historico','descuento_beca','cobertura_externa','beca_snapshot'))
            self.retiro(previo,fecha=date(2027,1,1))
            self.assertEqual(original,list(previo.mensualidades.values('importe_historico','descuento_beca','cobertura_externa','beca_snapshot')))

    def test_cobro_retiro_concurrente_e_idempotente(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        r=self.formal();c=r.mensualidades.get(mes=6);token=uuid.uuid4();barrera=Barrier(2)
        def correr(pago):
            close_old_connections()
            try:
                barrera.wait(timeout=10)
                if pago:return self.pagar(c,token).pk
                return self.retiro(r,fecha=date(2027,1,1)).pk
            except ValidationError:return None
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados=list(pool.map(correr,(True,False)))
        if not RetiroInscripcion.objects.filter(inscripcion=r).exists():self.retiro(r,fecha=date(2027,1,1))
        self.assertEqual(RetiroInscripcion.objects.filter(inscripcion=r).count(),1)
        self.assertLessEqual(c.pagos.count(),1)
        self.assertEqual(MovimientoCaja.objects.count(),1+c.pagos.count())
        with self.assertRaises(ValidationError):self.pagar(c)
        self.client.force_login(self.caja)
        response=self.client.get(reverse('pagos:mensualidad_pagar',args=[c.pk]))
        self.assertContains(response,'Suspendida por retiro')

    def test_ofertas_excluidas_selector_e_historia(self):
        self.assertEqual(OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027).count(),23)
        self.client.force_login(self.caja);pagina=self.client.get(reverse('inscripciones:nueva'))
        for codigo in ('diseno-grafico','mecanica-automotriz'):
            carrera=Carrera.objects.get(codigo=codigo)
            self.assertFalse(OfertaAcademica.objects.disponibles().filter(carrera=carrera).exists())
            self.assertNotContains(pagina,carrera.nombre)
            self.assertTrue(Carrera.objects.filter(pk=carrera.pk).exists())

    def test_tarifas_23_versiones_preview_autoridad_historicos(self):
        r=self.formal(); antes=list(r.mensualidades.values());insc=dict(Inscripcion.objects.values().get(pk=r.pk))
        from apps.academico.models import CicloEscolar
        otro_ciclo=CicloEscolar.objects.create(anio=2028)
        otra_oferta=OfertaAcademica.objects.create(ciclo_escolar=otro_ciclo,nivel=self.oferta.nivel,grado=self.oferta.grado,jornada=self.oferta.jornada)
        otra_tarifa=TarifaAcademica.objects.create(oferta=otra_oferta,inscripcion='500.00',mensualidad='300.00')
        filas=tarifas.vista_previa();self.assertEqual(len(filas),23)
        revision=signing.dumps(dict(actor=self.direccion.pk,token=str(uuid.uuid4()),filas=filas),salt=tarifas.SALT)
        kwargs=dict(revision=revision,motivo='Matriz autorizada ficticia',confirmado=True)
        with self.assertRaises(PermissionDenied):tarifas.actualizar(actor=self.caja,**kwargs)
        with self.assertRaises(ValidationError):tarifas.actualizar(actor=self.direccion,**{**kwargs,'confirmado':False})
        historial=tarifas.actualizar(actor=self.direccion,**kwargs)
        self.assertEqual(tarifas.actualizar(actor=self.direccion,**kwargs).pk,historial.pk)
        self.assertEqual(TarifaAcademica.objects.count(),47)
        self.assertEqual(TarifaAcademica.objects.filter(activo=True).count(),24)
        self.assertEqual(ActualizacionTarifaria.objects.count(),1)
        for oferta in OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027):
            if oferta.nivel.codigo=='preprimaria':esperado=(265,155)
            elif oferta.nivel.codigo=='primaria':esperado=(275,165)
            elif oferta.nivel.codigo=='basico':esperado=(290,215 if oferta.grado.codigo=='primero' else 240)
            elif oferta.carrera.codigo=='bachillerato-biologicas':esperado=(390,365)
            else:esperado=(365,240 if oferta.grado.codigo=='cuarto' else 265)
            tarifa=oferta.tarifa_vigente;self.assertEqual((tarifa.inscripcion,tarifa.mensualidad),esperado)
        otra_tarifa.refresh_from_db();self.assertEqual((otra_tarifa.inscripcion,otra_tarifa.mensualidad,otra_tarifa.activo),(500,300,True))
        self.assertEqual(antes,list(r.mensualidades.values()));self.assertEqual(insc,Inscripcion.objects.values().get(pk=r.pk))
        nuevo=self.formal();self.assertEqual((nuevo.costo_inscripcion,nuevo.costo_mensualidad),(Decimal('265'),Decimal('155')))
        self.assertEqual(MovimientoCaja.objects.count(),2)
        self.client.force_login(self.direccion)
        self.assertContains(self.client.get(reverse('inscripciones:tarifas_2027')),'Matriz autorizada ficticia')
