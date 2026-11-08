"""Seis escenarios de mora y efectivo, con reloj y datos exclusivamente aislados."""
import uuid
from datetime import date,datetime,timedelta
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied,ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from apps.core.role_catalog import DIRECTION,SECRETARIAT,ACADEMIC_COORDINATION
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal
from .mora_services import (GT,fechas_habiles,configurar_mora,configuracion_actual,estimar_mora,materializar_mora,excepcionar)
from .mora_models import ConfiguracionMora,CargoMora,ExcepcionMora
from .mensual_models import Mensualidad,PagoMensualidad
from .mensual_services import confirmar_pago_mensualidad,resumen_mensualidad,solicitar_parcialidad,aprobar_parcialidad
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .beca_services import solicitar_beca,resolver_beca
from .caja_models import JornadaCaja,MovimientoCaja
from .caja_services import registrar_arqueo,cerrar_caja,resumen_jornada,solicitar_cierre_caja
from .testing import asegurar_jornada_pruebas,cantidades_para_arqueo_pruebas
from .testing_historico import solicitud_historica, aprobacion_historica, abono_historico
from .reportes_financieros import estado_cuenta,construir_reporte,FiltrosFinancierosForm
from .indicadores import resumen_financiero_ciclo
from .anulacion_services import crear_solicitud_anulacion,aprobar_anulacion,ejecutar_anulacion

class MoraTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for nombre,rol in (("direccion",DIRECTION),("caja",SECRETARIAT),("coordinacion",ACADEMIC_COORDINATION)):
            actor=get_user_model().objects.create_user(username="mora_ficticia_"+nombre)
            actor.groups.add(Group.objects.get(name=rol))
            setattr(cls,nombre,actor)
        for tipo in ("INSCRIPCION","MENSUALIDAD"):
            habilitar_caja_personal(actor=cls.direccion,objetivo_pk=cls.caja.pk,habilitada=True,tipo_cobro=tipo,permitir_anulaciones=True)
    def setUp(self):
        self.ahora=datetime(2027,1,1,10,tzinfo=GT)
        reloj=patch("django.utils.timezone.now",side_effect=lambda:self.ahora)
        reloj.start();self.addCleanup(reloj.stop)
        super().setUp()
    def viajar(self,mes,dia):
        abierta=JornadaCaja.objects.filter(estado="ABIERTA").first()
        if abierta:
            total=resumen_jornada(actor=self.direccion,jornada=abierta)["efectivo_esperado"]
            arqueo,_=registrar_arqueo(actor=self.caja,jornada=abierta,desglose=cantidades_para_arqueo_pruebas(total),
                token_operacion=uuid.uuid4(),confirmado=True,observaciones="Conteo sintético")
            solicitud,_=solicitar_cierre_caja(actor=self.caja,jornada=abierta,confirmado=True,
                arqueo_revisado=arqueo.identificador,token_operacion=uuid.uuid4())
            cerrar_caja(actor=self.direccion,jornada=abierta,confirmado=True,
                arqueo_revisado=arqueo.identificador,solicitud=solicitud.identificador)
        self.ahora=datetime(2027,mes,dia,10,tzinfo=GT)
    def configurar(self,habilitada=True,inhabiles=None,actor=None,confirmado=True):
        ciclo=self.oferta.ciclo_escolar
        anterior=configuracion_actual(ciclo)
        return configurar_mora(actor=actor or self.direccion,ciclo=ciclo,version=anterior.version if anterior else 0,
            habilitada=habilitada,inhabiles=inhabiles if inhabiles is not None else anterior.inhabiles if anterior else [],
            motivo="Calendario sintético",confirmado=confirmado)
    def cuota(self,mes=2,beca=None):
        registro=self.registrar(nombres="Caso mora "+uuid.uuid4().hex[:7])
        if beca:
            datos=dict(tipo="INTERNA",porcentaje="40",monto_fijo=None,mes_inicial=1,mes_final=10,tercero_financiador="",motivo="Beca sintética")
            datos.update(beca)
            if datos["tipo"] == "EXTERNA":
                from .testing_historico import beca_externa_historica
                b=beca_externa_historica(actor=self.caja,inscripcion=registro,
                    porcentaje=datos["porcentaje"],monto_fijo=datos["monto_fijo"],
                    mes_inicial=datos["mes_inicial"],mes_final=datos["mes_final"],
                    tercero_financiador=datos["tercero_financiador"],motivo=datos["motivo"])
            else:
                b=solicitar_beca(actor=self.caja,inscripcion=registro,datos=datos,token_operacion=uuid.uuid4())
            if b.tipo=="INTERNA":
                resolver_beca(actor=self.direccion,beca=b,accion="APROBADA",motivo="Resolución sintética")
        asegurar_jornada_pruebas(actor=self.direccion)
        confirmar_pago(actor=self.caja,inscripcion=registro,monto="1",token_operacion=uuid.uuid4(),confirmado=True)
        return Mensualidad.objects.get(inscripcion=registro,mes=mes)
    def pagar(self,cuota,monto=None,mora="0",confirmar_mora=False,**extra):
        asegurar_jornada_pruebas(actor=self.direccion)
        return confirmar_pago_mensualidad(actor=self.caja,mensualidad=cuota,monto=cuota.importe_neto if monto is None else monto,
            monto_mora=mora,confirmar_mora=confirmar_mora,confirmado=True,token_operacion=extra.pop("token",uuid.uuid4()),**extra)[0]
    def parcial(self,cuota,monto,origen="FAMILIA"):
        s,_=solicitud_historica(actor=self.caja,mensualidad=cuota,monto=monto,origen_pago=origen,motivo="Parcial sintético",token_operacion=uuid.uuid4())
        aprobacion_historica(actor=self.direccion,solicitud=s,vigente_hasta=self.ahora+timedelta(hours=2))
        return abono_historico(actor=self.caja,mensualidad=cuota,monto=monto,autorizacion=s,origen_pago=origen)[0]

    def test_cinco_habiles_y_sexto_sin_confundir_dia_calendario(self):
        self.assertEqual(fechas_habiles(2027,2),(date(2027,2,5),date(2027,2,8)))
        self.assertEqual(fechas_habiles(2027,5),(date(2027,5,7),date(2027,5,10)))
        self.configurar()
        cuota=self.cuota()
        self.viajar(2,5)
        self.assertFalse(estimar_mora(cuota)["elegible"])
        self.viajar(2,6)
        self.assertFalse(estimar_mora(cuota)["elegible"])
        self.viajar(2,8)
        self.assertTrue(estimar_mora(cuota)["elegible"])
        self.assertEqual(CargoMora.objects.count(),0)

    def test_enero_exento_inhabiles_e_inmutabilidad_del_cargo(self):
        self.configurar(inhabiles=[{"fecha":"2027-02-01","motivo":"Cierre sintético confirmado"}])
        enero=self.cuota(1)
        febrero=self.cuota(2)
        self.viajar(2,8)
        self.assertEqual(estimar_mora(enero)["motivo"],"Enero exento.")
        self.assertFalse(estimar_mora(febrero)["elegible"])
        self.viajar(2,9)
        cargo=materializar_mora(actor=self.caja,cuenta=febrero,confirmado=True)
        self.assertEqual(cargo.inicio_mora,date(2027,2,9))
        self.configurar(False)
        self.configurar(False,[])
        cargo.refresh_from_db()
        self.assertEqual(estimar_mora(febrero)["inicio_mora"],date(2027,2,9))
        self.assertEqual(cargo.importe,Decimal("25"))
        self.assertEqual(ConfiguracionMora.objects.count(),3)

    def test_configuracion_roles_csrf_activacion_sin_retroactividad(self):
        cuota=self.cuota()
        self.assertIsNone(configuracion_actual(cuota.ciclo_escolar))
        for actor in (self.caja,self.coordinacion,self.tecnico,self.ordinario):
            with self.subTest(actor=actor.pk),self.assertRaises(PermissionDenied):
                self.configurar(actor=actor)
        with self.assertRaises(ValidationError):
            self.configurar(confirmado=False)
        self.client.force_login(self.direccion)
        url=reverse("pagos:mora_configuracion")
        self.assertContains(self.client.get(url),"Habilitar cobro de mora")
        self.assertFalse(ConfiguracionMora.objects.exists())
        c=Client(enforce_csrf_checks=True);c.force_login(self.direccion)
        self.assertEqual(c.post(url,{}).status_code,403)
        self.viajar(2,9)
        self.configurar()
        self.assertFalse(estimar_mora(cuota)["elegible"])
        marzo=Mensualidad.objects.get(inscripcion=cuota.inscripcion,mes=3)
        self.viajar(3,9)
        self.assertTrue(estimar_mora(marzo)["elegible"])
        self.configurar(False)
        self.assertFalse(estimar_mora(marzo)["elegible"])
        self.configurar()
        self.assertFalse(estimar_mora(marzo)["elegible"])

    def test_cargo_unico_get_no_escribe_excepcion_y_pago_a_tiempo(self):
        self.configurar()
        cuota=self.cuota()
        cubierta=self.cuota()
        exenta=self.cuota()
        self.pagar(cubierta)
        excepcionar(actor=self.direccion,cuenta=exenta,motivo="Excepción sintética",confirmado=True)
        self.viajar(2,8)
        self.assertFalse(estimar_mora(cubierta)["elegible"])
        self.assertFalse(estimar_mora(exenta)["elegible"])
        self.client.force_login(self.caja)
        url=reverse("pagos:mora_liquidacion",args=[cuota.pk])
        self.assertContains(self.client.get(url),"Mora estimada")
        self.assertFalse(CargoMora.objects.exists())
        with self.assertRaises(ValidationError):
            self.pagar(cuota,confirmar_mora=False)
        self.assertFalse(CargoMora.objects.exists())
        cargo=materializar_mora(actor=self.caja,cuenta=cuota,confirmado=True)
        self.assertEqual(materializar_mora(actor=self.caja,cuenta=cuota,confirmado=True).pk,cargo.pk)
        self.assertEqual(CargoMora.objects.count(),1)
        self.assertEqual(resumen_mensualidad(cuota)["mora_pendiente"],25)
        self.configurar(False)
        self.assertEqual(resumen_mensualidad(cuota)["mora_pendiente"],25)

    def test_becas_parcialidades_y_responsabilidad_externa_pendiente(self):
        self.configurar()
        total=self.cuota(beca={"porcentaje":"100"})
        parcial=self.cuota(beca={"porcentaje":"40"})
        externo=self.cuota(beca={"tipo":"EXTERNA","porcentaje":"60","tercero_financiador":"Entidad ficticia"})
        pagada=self.cuota(beca={"porcentaje":"40"})
        self.pagar(pagada)
        self.parcial(parcial,"20")
        self.parcial(externo,externo.importe_neto-externo.cobertura_externa)
        self.viajar(2,8)
        self.assertFalse(estimar_mora(total)["elegible"])
        self.assertFalse(estimar_mora(pagada)["elegible"])
        self.assertTrue(estimar_mora(parcial)["elegible"])
        self.assertTrue(estimar_mora(externo)["elegible"])
        self.assertEqual(estimar_mora(externo)["incidencia"],"")
        principal=resumen_mensualidad(parcial)["saldo"]
        pago=self.pagar(parcial,principal,mora="25",confirmar_mora=True)
        self.assertEqual(pago.monto_principal,principal)
        self.assertEqual(pago.movimiento_caja.monto,principal+25)

    def test_cobro_desglosado_reintento_anulacion_reportes_y_caja(self):
        self.configurar()
        cuota=self.cuota()
        self.viajar(2,8)
        token=uuid.uuid4()
        pago=self.pagar(cuota,mora="25",confirmar_mora=True,token=token)
        self.assertEqual(self.pagar(cuota,mora="25",confirmar_mora=True,token=token).pk,pago.pk)
        self.assertEqual(PagoMensualidad.objects.count(),1)
        self.assertEqual(MovimientoCaja.objects.count(),2)
        self.assertEqual(pago.monto,cuota.importe_neto+25)
        balance=resumen_mensualidad(cuota)
        self.assertEqual(balance["total_pendiente"],0)
        self.assertEqual(balance["estado_vencimiento"],"Pagada con mora liquidada")
        self.client.force_login(self.caja)
        self.assertContains(self.client.get(reverse("pagos:mensualidad_comprobante",args=[pago.identificador])),"Mora recibida")
        informe=estado_cuenta(actor=self.direccion,inscripcion=cuota.inscripcion)
        fila=next(f for f in informe["secciones"][0]["filas"] if f[0]=="Febrero")
        self.assertEqual(fila[-4:],[Decimal("25"),Decimal("25"),Decimal("0"),Decimal("0")])
        filtros=FiltrosFinancierosForm({},actor=self.direccion,apartado="recaudacion")
        reporte=construir_reporte(actor=self.direccion,apartado="recaudacion",filtros=filtros)
        resumen=dict(reporte["resumen"])
        por_cajero=reporte["secciones"][1]
        fila_cajero=por_cajero["filas"][0]
        self.assertEqual(fila_cajero[por_cajero["columnas"].index("Mensualidades")],cuota.importe_neto)
        self.assertEqual(fila_cajero[por_cajero["columnas"].index("Mora recibida")],25)
        self.assertEqual(resumen["Mora recibida"],25)
        self.assertEqual(resumen["Mensualidades"],cuota.importe_neto)
        solicitud,_=crear_solicitud_anulacion(actor=self.caja,pago=pago,motivo="Anulación sintética",token_operacion=uuid.uuid4())
        aprobar_anulacion(actor=self.direccion,solicitud=solicitud)
        ejecutar_anulacion(actor=self.caja,solicitud=solicitud,token_operacion=uuid.uuid4(),confirmado=True)
        balance=resumen_mensualidad(cuota)
        self.assertEqual(balance["saldo"],cuota.importe_neto)
        self.assertEqual(balance["mora_pendiente"],25)
        self.assertEqual(MovimientoCaja.objects.count(),2)
        with self.assertRaises(ValidationError):
            self.pagar(cuota,"0",mora="10.25")
        self.assertEqual(resumen_mensualidad(cuota)["mora_pendiente"],25)
        solo=self.pagar(cuota,cuota.importe_neto,mora="25")
        self.assertEqual(solo.monto_principal,cuota.importe_neto)
        self.assertEqual(resumen_mensualidad(cuota)["saldo"],0)
        self.assertEqual(CargoMora.objects.count(),1)
        dashboard=resumen_financiero_ciclo(actor=self.direccion,ciclo=cuota.ciclo_escolar)
        self.assertEqual(dashboard["saldo_mora"],0)
