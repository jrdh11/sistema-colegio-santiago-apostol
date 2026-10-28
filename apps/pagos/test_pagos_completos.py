"""Seis escenarios CSA-PAG-02 en base aislada, incluida la carrera de liquidación."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from decimal import Decimal
from datetime import timedelta
from django.test import TransactionTestCase, Client
from django.db import connections, close_old_connections
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from apps.inscripciones.test_http import RegistroHTTPBase
from . import test_mora as mora_tests

from .mensual_models import Mensualidad, PagoMensualidad, SolicitudParcialMensualidad
from .mensual_services import confirmar_pago_mensualidad, resumen_mensualidad, solicitar_parcialidad, aprobar_parcialidad
from .beca_services import solicitar_beca, resolver_beca, modificar_externa, revision_externa, CAMPOS
from .beca_models import BecaEstudiante
from .caja_models import MovimientoCaja
from .mora_services import estimar_mora
from .mora_models import CargoMora
from .reportes_financieros import estado_cuenta, construir_reporte, FiltrosFinancierosForm
from .anulacion_services import crear_solicitud_anulacion, aprobar_anulacion, ejecutar_anulacion
from .testing_historico import solicitud_historica, aprobacion_historica, abono_historico

class PagosCompletosTests(TransactionTestCase):
    serialized_rollback = True
    # Reutiliza solo preparación y helpers, sin heredar métodos de prueba.
    datos=RegistroHTTPBase.datos
    obtener_datos=RegistroHTTPBase.obtener_datos
    registrar=RegistroHTTPBase.registrar
    viajar=mora_tests.MoraTests.viajar
    cuota=mora_tests.MoraTests.cuota
    configurar=mora_tests.MoraTests.configurar
    pagar=mora_tests.MoraTests.pagar

    def setUp(self):
        from datetime import datetime
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from apps.core.role_catalog import DIRECTION, SECRETARIAT, ACADEMIC_COORDINATION
        from apps.usuarios.personal_services import habilitar_caja_personal
        from .mora_services import GT
        RegistroHTTPBase.setUpTestData.__func__(type(self))
        for nombre, rol in (("direccion",DIRECTION),("caja",SECRETARIAT),("coordinacion",ACADEMIC_COORDINATION)):
            actor=get_user_model().objects.create_user(username="completo_ficticio_"+nombre)
            actor.groups.add(Group.objects.get(name=rol))
            setattr(self,nombre,actor)
        for tipo in ("INSCRIPCION","MENSUALIDAD"):
            habilitar_caja_personal(actor=self.direccion,objetivo_pk=self.caja.pk,habilitada=True,tipo_cobro=tipo,permitir_anulaciones=True)
        self.ahora=datetime(2027,1,1,10,tzinfo=GT)
        reloj=patch("django.utils.timezone.now",side_effect=lambda:self.ahora)
        reloj.start();self.addCleanup(reloj.stop)
        RegistroHTTPBase.setUp(self)

    def test_sin_beca_liquidacion_total_sin_dinero_insuficiente(self):
        cuota=self.cuota()
        antes=MovimientoCaja.objects.count()
        for monto in ("0","1","100","139.99","140.01"):
            with self.subTest(monto=monto),self.assertRaises(ValidationError):
                self.pagar(cuota,monto)
        self.assertEqual(MovimientoCaja.objects.count(),antes)
        self.assertFalse(PagoMensualidad.objects.exists())
        with self.assertRaises(PermissionDenied):
            confirmar_pago_mensualidad(actor=self.ordinario,mensualidad=cuota,monto=cuota.importe_neto,
                confirmado=True,token_operacion=uuid.uuid4())
        p=self.pagar(cuota)
        self.assertEqual(p.saldo_restante,0)
        self.assertEqual(p.aporte_familia,p.monto)
        self.assertEqual(p.aporte_tercero,0)
        self.assertEqual(MovimientoCaja.objects.count(),antes+1)
        otra=cuota.inscripcion.mensualidades.get(mes=3)
        p=self.pagar(otra,origen_pago="TERCERO",tercero_financiador="Persona sintética aportante")
        self.assertEqual(p.aporte_tercero,140)
        self.assertFalse(otra.inscripcion.becas.exists())

    def test_beca_interna_neto_completo_y_cien_por_ciento(self):
        cuota=self.cuota(beca={"porcentaje":"40"})
        self.assertEqual(cuota.importe_neto,Decimal("84"))
        with self.assertRaises(ValidationError):
            self.pagar(cuota,"80")
        with self.assertRaises(ValidationError):
            self.pagar(cuota,cuota.importe_historico)
        p=self.pagar(cuota)
        self.assertEqual(p.monto,84)
        cubierta=self.cuota(beca={"porcentaje":"100"})
        with self.assertRaises(ValidationError):
            self.pagar(cubierta,"0")
        self.assertEqual(resumen_mensualidad(cubierta)["estado_financiero"],"CUBIERTA POR BECA")
        r=self.registrar(nombres="Interna pendiente")
        b=solicitar_beca(actor=self.caja,inscripcion=r,datos=dict(tipo="INTERNA",porcentaje="40",monto_fijo=None,
            mes_inicial=1,mes_final=10,tercero_financiador="",motivo="Solicitud"),token_operacion=uuid.uuid4())
        with self.assertRaises(PermissionDenied):
            resolver_beca(actor=self.caja,beca=b,accion="APROBADA",motivo="No permitido")
        self.assertEqual(b.estado,"SOLICITADA")

    def test_externa_registro_edicion_sin_aprobacion_y_csrf(self):
        self.client.force_login(self.caja)
        r=self.registrar(nombres="Registro externo",estudiante_becado="on",beca_tipo="EXTERNA",
            beca_porcentaje="60",beca_mes_inicial="1",beca_mes_final="10",beca_tercero_financiador="Entidad sintética",
            beca_motivo="Financiamiento informado")
        b=r.becas.get()
        self.assertEqual(b.estado,"REGISTRADA")
        self.assertIsNone(b.aprobado_por_id)
        self.assertIsNone(b.fecha_aprobacion)
        self.assertFalse(MovimientoCaja.objects.exists())
        self.assertFalse(r.mensualidades.exists())
        url=reverse("pagos:beca_externa_editar",args=[b.pk])
        response=self.client.get(url)
        revision=response.context["form"]["revision"].value()
        datos={c:getattr(b,c) for c in CAMPOS}
        datos.update(tercero_financiador="Nueva entidad sintética",porcentaje=50,motivo="Actualización informativa")
        c=Client(enforce_csrf_checks=True);c.force_login(self.caja)
        self.assertEqual(c.post(url,{}).status_code,403)
        envio={k: str(v) if v is not None else "" for k,v in datos.items() if k!="tipo"}
        envio.update(revision=revision,token_operacion=str(response.context["form"]["token_operacion"].value()),confirmar="on")
        respuesta=self.client.post(url,envio)
        self.assertEqual(respuesta.status_code,302, respuesta.context["form"].errors if respuesta.status_code==200 else "")
        b.refresh_from_db()
        self.assertEqual(b.tercero_financiador,datos["tercero_financiador"])
        self.assertEqual(b.historial.count(),2)
        with self.assertRaises(ValidationError):
            modificar_externa(actor=self.caja,beca=b,datos=datos,revision=revision,confirmado=True)
        with self.assertRaises(PermissionDenied):
            modificar_externa(actor=self.coordinacion,beca=b,datos=datos,revision=revision_externa(b),confirmado=True)
        self.assertFalse(PagoMensualidad.objects.exists())

    def test_mixto_un_pago_una_entrada_y_recibo_inmutable(self):
        cuota=self.cuota(beca={"tipo":"EXTERNA","porcentaje":"60","tercero_financiador":"Entidad original"})
        b=cuota.beca
        antes=MovimientoCaja.objects.count()
        for f,t in (("50","80"),("50","100"),("0","140")):
            with self.subTest(f=f,t=t),self.assertRaises(ValidationError):
                self.pagar(cuota,origen_pago="MIXTO",aporte_familia=f,aporte_tercero=t)
        p=self.pagar(cuota,origen_pago="MIXTO",aporte_familia="56",aporte_tercero="84")
        self.assertEqual(PagoMensualidad.objects.count(),1)
        self.assertEqual(MovimientoCaja.objects.count(),antes+1)
        self.assertEqual(p.movimiento_caja.monto,140)
        balance=resumen_mensualidad(cuota)
        self.assertEqual((balance["saldo"],balance["pagos_familia"],balance["pagos_tercero"]),(0,56,84))
        self.client.force_login(self.caja)
        url=reverse("pagos:mensualidad_comprobante",args=[p.identificador])
        contenido=self.client.get(url).content
        self.assertIn(b"Aporte de familia",contenido)
        datos={c:getattr(b,c) for c in CAMPOS};datos.update(tercero_financiador="Entidad corregida",motivo="Corrección informativa")
        modificar_externa(actor=self.caja,beca=b,datos=datos,revision=revision_externa(b),confirmado=True)
        self.assertEqual(self.client.get(url).content.split(b"<article")[1].split(b"</article>")[0],contenido.split(b"<article")[1].split(b"</article>")[0])
        self.assertEqual(PagoMensualidad.objects.get(pk=p.pk).tercero_financiador,"Entidad original")

    def test_autorizacion_antigua_no_habilita_abonos_y_saldo_residual(self):
        cuota=self.cuota()
        with self.assertRaises(ValidationError):
            solicitar_parcialidad(actor=self.caja,mensualidad=cuota,monto="50",motivo="Nuevo",token_operacion=uuid.uuid4())
        s,_=solicitud_historica(actor=self.caja,mensualidad=cuota,monto="50",motivo="Historia",token_operacion=uuid.uuid4())
        with self.assertRaises(ValidationError):
            aprobar_parcialidad(actor=self.direccion,solicitud=s,vigente_hasta=self.ahora+timedelta(hours=2))
        aprobacion_historica(actor=self.direccion,solicitud=s,vigente_hasta=self.ahora+timedelta(hours=2))
        with self.assertRaises(ValidationError):
            self.pagar(cuota,"50",autorizacion=s)
        viejo,_=abono_historico(actor=self.caja,mensualidad=cuota,monto="50",autorizacion=s)
        evidencia=PagoMensualidad.objects.filter(pk=viejo.pk).values().get()
        with self.assertRaises(ValidationError):
            self.pagar(cuota,"40")
        p=self.pagar(cuota,"90")
        self.assertEqual(p.saldo_restante,0)
        self.assertEqual(PagoMensualidad.objects.filter(pk=viejo.pk).values().get(),evidencia)
        self.client.force_login(self.caja)
        self.assertEqual(self.client.get(reverse("pagos:mensualidad_solicitar",args=[cuota.pk])).status_code,403)
        self.assertEqual(self.client.post(reverse("pagos:parcialidad_cobrar",args=[s.identificador]),{}).status_code,403)

    def test_mora_reintentos_reversion_y_dos_liquidaciones_concurrentes(self):
        self.configurar()
        cuota=self.cuota(beca={"tipo":"EXTERNA","porcentaje":"60","tercero_financiador":"Tercero sintético"})
        carrera=self.cuota(mes=3)
        self.viajar(2,8)
        self.assertTrue(estimar_mora(cuota)["elegible"])
        self.assertFalse(CargoMora.objects.exists())
        with self.assertRaises(ValidationError):
            self.pagar(cuota,mora="10",confirmar_mora=True)
        self.assertFalse(CargoMora.objects.exists())
        token=uuid.uuid4()
        p=self.pagar(cuota,mora="25",confirmar_mora=True,token=token,origen_pago="MIXTO",aporte_familia="65",aporte_tercero="100")
        self.assertEqual(self.pagar(cuota,mora="25",confirmar_mora=True,token=token,origen_pago="MIXTO",aporte_familia="65",aporte_tercero="100").pk,p.pk)
        r=construir_reporte(actor=self.direccion,apartado="recaudacion",filtros=FiltrosFinancierosForm({},actor=self.direccion,apartado="recaudacion"))
        self.assertEqual(dict(r["resumen"])["Mora recibida"],25)
        self.assertEqual(dict(r["resumen"])["Cobros vigentes de terceros (incluidos en recaudación)"],100)
        fila=next(f for f in estado_cuenta(actor=self.direccion,inscripcion=cuota.inscripcion)["secciones"][0]["filas"] if f[0]=="Febrero")
        self.assertEqual(fila[-1],0)
        solicitud,_=crear_solicitud_anulacion(actor=self.caja,pago=p,motivo="Reversión sintética",token_operacion=uuid.uuid4())
        aprobar_anulacion(actor=self.direccion,solicitud=solicitud)
        ejecutar_anulacion(actor=self.caja,solicitud=solicitud,token_operacion=uuid.uuid4(),confirmado=True)
        self.assertEqual(resumen_mensualidad(cuota)["total_pendiente"],165)
        # Dos conexiones y tokens distintos compiten por una cuota: máximo un cobro.
        barrera=Barrier(2)
        def cobrar(token):
            close_old_connections()
            try:
                barrera.wait(timeout=10)
                confirmar_pago_mensualidad(actor=self.caja,mensualidad=carrera,monto="140",
                    confirmado=True,token_operacion=token)
                return "confirmado"
            except ValidationError:
                return "rechazado"
            finally:
                connections.close_all()
        tokens=[uuid.uuid4(),uuid.uuid4()]
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados=list(pool.map(cobrar,tokens))
        self.assertIn("confirmado",resultados)
        self.assertEqual(carrera.pagos.count(),1)
        self.assertEqual(MovimientoCaja.objects.filter(pago_mensualidad__mensualidad=carrera).count(),1)
