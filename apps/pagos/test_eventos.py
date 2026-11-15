"""Seis escenarios aislados de aportaciones voluntarias y caja."""
import uuid
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.contrib.auth.models import Permission
from django.test import TransactionTestCase,Client
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import models,connections,close_old_connections
from django.urls import reverse
from . import test_pagos_completos as preparacion
from . import evento_services as svc
from .evento_models import Evento,SolicitudEvento,ParticipanteEvento,PagoEvento,HistorialEvento,ReversionEvento
from .caja_models import MovimientoCaja
from .caja_services import resumen_jornada
from .reportes_financieros import construir_reporte,FiltrosFinancierosForm
from apps.usuarios.personal_services import habilitar_caja_personal
from apps.estudiantes.models import EstudianteEncargado
from apps.academico.models import OfertaAcademica

class EventosTests(TransactionTestCase):
    serialized_rollback=True
    datos=preparacion.PagosCompletosTests.datos
    obtener_datos=preparacion.PagosCompletosTests.obtener_datos
    registrar=preparacion.PagosCompletosTests.registrar
    cuota=preparacion.PagosCompletosTests.cuota
    def setUp(self):
        preparacion.PagosCompletosTests.setUp(self)
        # Los permisos en pruebas son explícitos, nunca automáticos por cargo.
        codigos = (
            "consultar_eventos", "crear_eventos", "editar_eventos",
            "publicar_eventos", "registrar_participacion_evento",
        )
        permisos = Permission.objects.filter(
            content_type__app_label="usuarios", content_type__model="usuario",
            codename__in=codigos,
        )
        self.assertEqual(permisos.count(), len(codigos))
        self.coordinacion.user_permissions.add(*permisos)
        # Dirección solo consulta eventos para autorizar anulaciones.
        self.direccion.user_permissions.add(permisos.get(codename="consultar_eventos"))

    def test_crear_evento_exige_permiso_explicito(self):
        permiso = Permission.objects.get(content_type__app_label="usuarios", codename="crear_eventos")
        self.coordinacion.user_permissions.remove(permiso)
        with self.assertRaises(PermissionDenied):
            self.evento()
        self.coordinacion.user_permissions.add(permiso)
        self.assertIsNotNone(self.evento().pk)
    def evento(self,modalidad="ESTUDIANTE",ofertas=()):
        return svc.guardar(actor=self.coordinacion,datos=dict(nombre="Actividad temporal",descripcion="Solo pruebas",ciclo=self.oferta.ciclo_escolar,fecha_evento=None,fecha_limite=date(2027,3,10),monto="50.00",modalidad=modalidad,alcance="OFERTAS" if ofertas else "GENERAL",voluntaria=True,fundamento="Verificación institucional sintética, sin uso real",observaciones=""),ofertas=ofertas)
    def publicar(self,e,agregar=False):
        e.refresh_from_db();v=svc.preview(actor=self.coordinacion,evento=e)
        svc.publicar(actor=self.coordinacion,evento=e,token=v["token"],confirmado=True,agregar=agregar)
        e.refresh_from_db();return v
    def aceptar(self,s):return svc.participacion(actor=self.coordinacion,solicitud=s,estado="ACEPTADA",motivo="Aceptación comunicada en prueba")
    def habilitar(self):habilitar_caja_personal(actor=self.direccion,objetivo_pk=self.caja.pk,habilitada=True,tipo_cobro="EVENTO",permitir_anulaciones=True)
    def pago(self,s,token=None,**kw):return svc.cobrar(actor=self.caja,solicitud=s,monto=kw.pop("monto","50"),confirmado=True,token=token or uuid.uuid4(),**kw)[0]
    def test_general_estudiantes_publicacion_snapshot_y_get_sin_escritura(self):
        uno=self.cuota().inscripcion;self.registrar(nombres="Preinscripción excluida")
        e=self.evento();v=self.publicar(e)
        self.assertEqual(e.solicitudes.count(),1)
        svc.publicar(actor=self.coordinacion,evento=e,token=v["token"],confirmado=True)
        self.assertEqual(e.solicitudes.count(),1)
        self.cuota();self.assertEqual(e.solicitudes.count(),1)
        antes=(HistorialEvento.objects.count(),SolicitudEvento.objects.count(),MovimientoCaja.objects.count())
        self.client.force_login(self.coordinacion)
        for url in (reverse("pagos:eventos"),reverse("pagos:evento_detalle",args=[e.pk]),reverse("pagos:evento_publicar",args=[e.pk])):
            self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(antes,(HistorialEvento.objects.count(),SolicitudEvento.objects.count(),MovimientoCaja.objects.count()))
        self.publicar(e,agregar=True);self.assertEqual(e.solicitudes.count(),2)
        with self.assertRaises(ValidationError):svc.guardar(actor=self.coordinacion,datos={},evento=e,version=e.version)
    def test_encargado_varios_hijos_conflictos_y_cambio_historico(self):
        a=self.cuota().inscripcion;b=self.cuota().inscripcion
        r=a.estudiante.encargado_principal
        models.QuerySet(model=EstudianteEncargado).filter(estudiante=b.estudiante,principal=True).update(encargado_id=r.encargado_id)
        e=self.evento("ENCARGADO");self.publicar(e)
        self.assertEqual(e.solicitudes.count(),1);self.assertEqual(e.solicitudes.get().participantes.count(),2)
        viejo=list(e.solicitudes.values());c=self.cuota().inscripcion
        models.QuerySet(model=EstudianteEncargado).filter(estudiante=c.estudiante,principal=True).update(principal=False)
        self.assertTrue(svc.preview(actor=self.coordinacion,evento=e)["conflictos"])
        otro=EstudianteEncargado.objects.filter(estudiante=c.estudiante).first()
        models.QuerySet(model=EstudianteEncargado).filter(pk=r.pk).update(encargado_id=otro.encargado_id)
        with self.assertRaises(ValidationError):self.publicar(e,agregar=True)
        self.assertEqual(list(e.solicitudes.values()),viejo)
    def test_grados_carreras_y_jornadas_exactas(self):
        ofertas=list(OfertaAcademica.objects.filter(ciclo_escolar__anio=2027,carrera__isnull=False).order_by("pk")[:3])
        self.assertEqual(len(ofertas),3)
        for oferta in ofertas:
            self.oferta=oferta;self.cuota()
        e=self.evento(ofertas=[ofertas[0],ofertas[2]]);self.publicar(e)
        self.assertEqual(e.solicitudes.count(),2)
        self.assertEqual(set(ParticipanteEvento.objects.filter(evento=e).values_list("oferta_original_id",flat=True)),{ofertas[0].pk,ofertas[2].pk})
        self.assertEqual(PagoEvento.objects.count(),0)
    def test_roles_habilitacion_independiente_csrf_y_borrador(self):
        e=self.evento()
        from .evento_policy import cobrar,administrar
        self.assertFalse(cobrar(self.coordinacion));self.assertFalse(cobrar(self.caja));self.assertFalse(administrar(self.direccion))
        with self.assertRaises(PermissionDenied):svc.guardar(actor=self.caja,datos={})
        self.habilitar()
        # has_perm conserva los permisos en caché en esta instancia de usuario.
        # Leer una instancia nueva refleja la autorización concedida.
        self.caja = type(self.caja).objects.get(pk=self.caja.pk)
        self.assertTrue(cobrar(self.caja))
        for actor in (self.tecnico,self.ordinario):
            self.client.force_login(actor);self.assertEqual(self.client.get(reverse("pagos:eventos")).status_code,403)
        seguro=Client(enforce_csrf_checks=True);seguro.force_login(self.coordinacion)
        self.assertEqual(seguro.post(reverse("pagos:evento_accion",args=[e.pk]),{}).status_code,403)
        habilitar_caja_personal(actor=self.direccion,objetivo_pk=self.caja.pk,habilitada=False,tipo_cobro="EVENTO")
        self.caja = type(self.caja).objects.get(pk=self.caja.pk)
        self.assertFalse(cobrar(self.caja))
    def test_cobro_completo_movimiento_comprobante_reintentos_y_concurrencia(self):
        self.cuota();e=self.evento();self.publicar(e);s=e.solicitudes.get();self.aceptar(s)
        with self.assertRaises(PermissionDenied):self.pago(s)
        self.habilitar()
        antes=MovimientoCaja.objects.count()
        with self.assertRaises(ValidationError):self.pago(s,monto="10")
        self.assertEqual(MovimientoCaja.objects.count(),antes)
        barrera=Barrier(2)
        def intento(token):
            close_old_connections()
            try:
                barrera.wait(timeout=10);self.pago(s,token);return True
            except ValidationError:return False
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:r=list(pool.map(intento,[uuid.uuid4(),uuid.uuid4()]))
        self.assertEqual(sum(r),1);p=PagoEvento.objects.get(solicitud=s)
        self.assertEqual(self.pago(s,p.token_operacion).pk,p.pk)
        self.assertEqual(MovimientoCaja.objects.count(),antes+1)
        self.client.force_login(self.caja);response=self.client.get(reverse("pagos:evento_comprobante",args=[p.identificador]))
        self.assertContains(response,"Comprobante interno no fiscal");self.assertContains(response,p.referencia)
        self.assertEqual(p.movimiento_caja.monto,50)
        resumen=resumen_jornada(actor=self.direccion,jornada=p.movimiento_caja.jornada)
        self.assertEqual(resumen["ingresos_evento"],50)
        self.assertEqual(resumen["ingresos_brutos"],51)
        from .indicadores import resumen_financiero_ciclo
        self.assertEqual(resumen_financiero_ciclo(actor=self.direccion,ciclo=e.ciclo)["recaudacion"]["Cuotas extraordinarias / eventos"],50)
        self.assertEqual(self.client.get(reverse("pagos:caja_estado")).status_code,200)
    def test_reportes_limite_cancelacion_reversion_y_conservacion(self):
        self.cuota();e=self.evento();self.publicar(e);s=e.solicitudes.get();self.aceptar(s);self.habilitar()
        self.ahora=self.ahora.replace(month=3,day=11)
        with self.assertRaises(ValidationError):self.pago(s)
        self.assertFalse(PagoEvento.objects.exists())
        svc.gestionar(actor=self.coordinacion,evento=e,accion="AMPLIAR",motivo="Extensión sintética",fecha=date(2027,3,12),version=e.version)
        # Regresar dentro de jornada original para probar caja; el plazo extendido persiste.
        self.ahora=self.ahora.replace(month=1,day=1)
        p=self.pago(s);snapshot=p.snapshot.copy();antes=MovimientoCaja.objects.count()
        reporte=construir_reporte(actor=self.direccion,apartado="recaudacion",filtros=FiltrosFinancierosForm({},actor=self.direccion,apartado="recaudacion"))
        self.assertEqual(dict(reporte["resumen"])["Cuotas extraordinarias / eventos"],50)
        svc.anular(actor=self.caja,pago=p,accion="SOLICITAR",motivo="Prueba de anulación")
        svc.anular(actor=self.direccion,pago=p,accion="APROBAR",motivo="Revisión independiente")
        svc.anular(actor=self.caja,pago=p,accion="EJECUTAR",motivo="Sin devolución física")
        svc.anular(actor=self.caja,pago=p,accion="EJECUTAR",motivo="Reintento")
        self.assertEqual(ReversionEvento.objects.count(),1);self.assertEqual(MovimientoCaja.objects.count(),antes)
        from apps.core.dashboard_services import _caja
        self.assertEqual(_caja(self.direccion)["anulaciones"],{"cantidad":1,"monto":50})
        self.assertEqual(svc.reporte(e)["anulado"],50);p.refresh_from_db();self.assertEqual(p.snapshot,snapshot)
        e.refresh_from_db();svc.gestionar(actor=self.coordinacion,evento=e,accion="CANCELADO",motivo="Cancelar sin alterar evidencia",version=e.version)
        with self.assertRaises(ValidationError):self.pago(s)
        self.assertEqual(PagoEvento.objects.count(),1)
        cerrado=self.evento();self.publicar(cerrado);otra=cerrado.solicitudes.get();self.aceptar(otra)
        svc.gestionar(actor=self.coordinacion,evento=cerrado,accion="CERRADO",motivo="Cierre",version=cerrado.version)
        with self.assertRaises(ValidationError):self.pago(otra)
