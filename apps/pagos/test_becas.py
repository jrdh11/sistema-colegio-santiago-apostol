"""Seis garantías de becas; todas las personas y cobros son fixtures aisladas."""
import uuid
from datetime import timedelta, datetime
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from apps.core.role_catalog import DIRECTION, SECRETARIAT, ACADEMIC_COORDINATION
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal
from .beca_models import BecaEstudiante, HistorialBeca
from .beca_services import (solicitar_beca, resolver_beca, preview_aplicacion, aplicar_beca_existente, puede_consultar_becas)
from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import resumen_mensualidad, confirmar_pago_mensualidad, solicitar_parcialidad, aprobar_parcialidad, resumenes_inscripcion
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import asegurar_jornada_pruebas
from .testing_historico import solicitud_historica, aprobacion_historica, abono_historico
from .caja_models import MovimientoCaja
from .reportes_financieros import estado_cuenta, construir_reporte, FiltrosFinancierosForm
from .indicadores import resumen_financiero_ciclo

class BecasTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for nombre, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT), ("coordinacion", ACADEMIC_COORDINATION)):
            actor = get_user_model().objects.create_user(username="beca_ficticia_"+nombre)
            actor.groups.add(Group.objects.get(name=rol))
            setattr(cls, nombre, actor)
        for tipo in ("INSCRIPCION", "MENSUALIDAD"):
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.caja.pk, habilitada=True, tipo_cobro=tipo, permitir_anulaciones=True)
    def setUp(self):
        super().setUp()
        self.jornada = asegurar_jornada_pruebas(actor=self.direccion)
    def solicitud(self, registro, **cambios):
        datos = dict(tipo="INTERNA", porcentaje="40", monto_fijo=None, mes_inicial=1, mes_final=10, tercero_financiador="", motivo="Solicitud sintética")
        datos.update(cambios)
        return solicitar_beca(actor=self.caja, inscripcion=registro, datos=datos, token_operacion=uuid.uuid4())
    def aprobar(self, beca):
        if beca.tipo == "EXTERNA":
            self.assertEqual(beca.estado, "REGISTRADA")
            self.assertIsNone(beca.aprobado_por_id)
            return beca
        return resolver_beca(actor=self.direccion, beca=beca, accion="APROBADA", motivo="Resolución sintética")
    def formalizar(self, registro):
        confirmar_pago(actor=self.caja, inscripcion=registro, monto="1.00", token_operacion=uuid.uuid4(), confirmado=True)
        registro.refresh_from_db()
        return registro.mensualidades.get(mes=1)
    def aplicar(self, beca, cuota):
        _,token = preview_aplicacion(actor=self.direccion, beca=beca, cuenta=cuota)
        return aplicar_beca_existente(actor=self.direccion, beca=beca, cuenta=cuota, token=token, motivo="Revisión sintética", confirmado=True)
    def externo(self):
        r=self.registrar()
        b=self.aprobar(self.solicitud(r,tipo="EXTERNA",porcentaje="60",tercero_financiador="Patrocinador sintético"))
        return r,b,self.formalizar(r)
    def abono(self, cuota, monto, origen="TERCERO"):
        s,_=solicitud_historica(actor=self.caja,mensualidad=cuota,monto=monto,origen_pago=origen,motivo="Abono sintético",token_operacion=uuid.uuid4())
        aprobacion_historica(actor=self.direccion,solicitud=s,vigente_hasta=timezone.now()+timedelta(hours=2))
        return abono_historico(actor=self.caja,mensualidad=cuota,monto=monto,origen_pago=origen,autorizacion=s,confirmado=True,token_operacion=uuid.uuid4())[0]

    def test_interna_porcentual_y_cien_por_ciento_sin_efectivo(self):
        for porcentaje in ("40", "100", "33.33"):
            with self.subTest(porcentaje=porcentaje):
                r=self.registrar(nombres="Caso sintético "+porcentaje)
                b=self.aprobar(self.solicitud(r,porcentaje=porcentaje))
                self.assertFalse(r.mensualidades.exists())
                cuota=self.formalizar(r)
                descuento=(r.costo_mensualidad*Decimal(porcentaje)/100).quantize(Decimal(".01"))
                self.assertEqual(cuota.importe_historico,r.costo_mensualidad)
                self.assertEqual(cuota.descuento_beca,descuento)
                self.assertEqual(resumen_mensualidad(cuota)["saldo"],r.costo_mensualidad-descuento)
                self.assertEqual(cuota.beca_snapshot["autoridad_id"],self.direccion.pk)
                self.assertFalse(cuota.pagos.exists())
        self.assertEqual(MovimientoCaja.objects.count(),3) # Solo matrícula real.
        self.assertEqual(resumen_mensualidad(Mensualidad.objects.filter(beca__porcentaje=100).first())["estado_financiero"],"CUBIERTA POR BECA")

    def test_externa_compromiso_no_reduce_saldo_y_validaciones(self):
        r,b,c=self.externo()
        self.assertEqual(c.cobertura_externa,(r.costo_mensualidad*Decimal(".60")).quantize(Decimal(".01")))
        self.assertEqual(c.importe_neto,r.costo_mensualidad)
        self.assertEqual(resumen_mensualidad(c)["saldo"],r.costo_mensualidad)
        self.assertFalse(c.pagos.exists())
        with self.assertRaises(ValidationError):
            self.solicitud(r)
        r2=self.registrar(nombres="Otra solicitud sintética")
        for cambios in ({"porcentaje":0},{"porcentaje":101},{"mes_inicial":8,"mes_final":2},{"tipo":"EXTERNA","tercero_financiador":""},{"tipo":"EXTERNA","porcentaje":None,"monto_fijo":"99999","tercero_financiador":"Entidad sintética"},{"porcentaje":None}):
            with self.subTest(cambios=cambios),self.assertRaises(ValidationError):
                self.solicitud(r2,**cambios)
        fija=self.aprobar(self.solicitud(r2,tipo="EXTERNA",porcentaje=None,monto_fijo="50",tercero_financiador="Entidad sintética"))
        c2=self.formalizar(r2)
        self.assertEqual(c2.cobertura_externa,Decimal("50"))
        # No auto-concesión ni resolución del propio solicitante.
        r3=self.registrar(nombres="Solicitud de autoridad sintética")
        datos=dict(tipo="INTERNA",porcentaje="10",monto_fijo=None,mes_inicial=1,mes_final=10,tercero_financiador="",motivo="Separación de autoridad")
        propia=solicitar_beca(actor=self.direccion,inscripcion=r3,datos=datos,token_operacion=uuid.uuid4())
        with self.assertRaises(PermissionDenied):
            self.aprobar(propia)
        with patch("apps.pagos.beca_services.hoy", return_value=__import__("datetime").date(2027,2,1)):
            with self.assertRaises(ValidationError):
                self.solicitud(r3,mes_inicial=1,mes_final=1)

    def test_abonos_externos_reales_caja_idempotencia_y_origen(self):
        r,b,c=self.externo()
        monto=(c.cobertura_externa/2).quantize(Decimal(".01"))
        p=self.abono(c,monto)
        self.assertEqual(p.tercero_financiador,b.tercero_financiador)
        self.assertEqual(p.movimiento_caja.monto,monto)
        self.assertEqual(p.recibido_por,self.caja)
        repetido,creado=confirmar_pago_mensualidad(actor=self.caja,mensualidad=c,monto=monto,origen_pago="TERCERO",autorizacion=p.autorizacion,confirmado=True,token_operacion=p.token_operacion)
        self.assertFalse(creado)
        self.assertEqual(p.pk,repetido.pk)
        self.abono(c,c.cobertura_externa-monto)
        with self.assertRaises(ValidationError):
            self.abono(c,".01")
        saldo=resumen_mensualidad(c)["saldo"]
        confirmar_pago_mensualidad(actor=self.caja,mensualidad=c,monto=saldo,confirmado=True,token_operacion=uuid.uuid4())
        balance=resumen_mensualidad(c)
        self.assertEqual(balance["saldo"],0)
        self.assertEqual(balance["pagos_tercero"],c.cobertura_externa)
        self.assertEqual(balance["pagos_familia"],r.costo_mensualidad-c.cobertura_externa)
        self.assertEqual(MovimientoCaja.objects.count(),4)
        from .anulacion_services import crear_solicitud_anulacion, aprobar_anulacion, ejecutar_anulacion
        solicitud,_=crear_solicitud_anulacion(actor=self.caja,pago=p,motivo="Reversión sintética",token_operacion=uuid.uuid4())
        aprobar_anulacion(actor=self.direccion,solicitud=solicitud)
        ejecutar_anulacion(actor=self.caja,solicitud=solicitud,token_operacion=uuid.uuid4(),confirmado=True)
        self.assertEqual(resumen_mensualidad(c)["saldo"],monto)
        self.assertEqual(resumen_mensualidad(c)["pagos_tercero"],c.cobertura_externa-monto)
        self.assertEqual(MovimientoCaja.objects.count(),4) # La reversión no inventa devolución física.
        self.assertEqual(PagoMensualidad.objects.get(pk=p.pk).tercero_financiador,b.tercero_financiador)

    def test_solicitud_inscripcion_roles_csrf_y_resolucion_separada(self):
        self.client.force_login(self.caja)
        r=self.registrar(estudiante_becado="on",beca_tipo="INTERNA",beca_porcentaje="40",beca_mes_inicial="1",beca_mes_final="10",beca_motivo="Beca sintética solicitada")
        b=r.becas.get()
        self.assertEqual(b.estado,"SOLICITADA")
        self.assertFalse(r.mensualidades.exists())
        self.assertFalse(PagoMensualidad.objects.exists())
        for actor in (self.caja,self.coordinacion,self.tecnico,self.ordinario):
            with self.subTest(actor=actor.pk),self.assertRaises(PermissionDenied):
                resolver_beca(actor=actor,beca=b,accion="APROBADA",motivo="Intento no autorizado")
        self.assertFalse(puede_consultar_becas(self.coordinacion))
        url=reverse("pagos:becas_panel",args=[r.pk])
        self.assertContains(self.client.get(url),"Solicitada")
        c=Client(enforce_csrf_checks=True);c.force_login(self.direccion)
        self.assertEqual(c.post(url+"?beca="+str(b.pk),{"accion":"APROBADA","motivo":"Prueba","confirmar":"on"}).status_code,403)
        self.aprobar(b)
        self.client.force_login(self.direccion)
        self.assertContains(self.client.get(reverse("inscripciones:ficha",args=[r.pk])),"Becas")
        for actor in (self.coordinacion,self.tecnico,self.ordinario):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(url).status_code,403)

    def test_historicos_y_revision_explicita_sin_recalculo(self):
        r=self.registrar()
        c=self.formalizar(r)
        antes=list(r.mensualidades.values())
        b=self.aprobar(self.solicitud(r))
        self.assertEqual(list(r.mensualidades.values()),antes)
        self.client.force_login(self.direccion)
        url=reverse("pagos:beca_aplicar",args=[b.pk,c.pk])
        respuesta=self.client.get(url)
        self.assertContains(respuesta,"Neto anterior")
        token=respuesta.context["form"]["token"].value()
        self.assertEqual(self.client.post(url,{"token":token,"motivo":"Revisión sintética"}).status_code,200)
        c.refresh_from_db()
        self.assertIsNone(c.beca_id)
        self.assertEqual(self.client.post(url,{"token":token,"motivo":"Revisión sintética","confirmar":"on"}).status_code,302)
        c.refresh_from_db()
        self.assertEqual(c.descuento_beca,(r.costo_mensualidad*Decimal(".40")).quantize(Decimal(".01")))
        with self.assertRaises(ValidationError):
            self.aplicar(b,c)
        febrero=r.mensualidades.get(mes=2)
        confirmar_pago_mensualidad(actor=self.caja,mensualidad=febrero,monto=febrero.importe_historico,confirmado=True,token_operacion=uuid.uuid4())
        with self.assertRaises(ValidationError):
            self.aplicar(b,febrero)
        evidencia=list(r.mensualidades.values())
        resolver_beca(actor=self.direccion,beca=b,accion="FINALIZADA",motivo="Fin sintético")
        self.assertEqual(list(r.mensualidades.values()),evidencia)
        self.assertEqual(HistorialBeca.objects.filter(accion="APLICACION_EXPLICITA").count(),1)
        self.assertEqual(r.costo_mensualidad,c.importe_historico)
        marzo=r.mensualidades.get(mes=3)
        with self.assertRaises(ValidationError):
            self.aplicar(b,marzo)
        # Los registros previos sin beca permanecen con tarifa íntegra y sin snapshot.
        self.assertEqual(marzo.importe_neto,marzo.importe_historico)
        self.assertEqual(marzo.beca_snapshot,{})
        self.assertEqual(febrero.pagos.get().importe_mensualidad,febrero.importe_historico)

    def test_estado_cuenta_reportes_dashboard_y_lecturas_sin_escritura(self):
        r,b,c=self.externo()
        pago=self.abono(c,"25.00")
        r2=self.registrar(nombres="Descuento sintético")
        self.aprobar(self.solicitud(r2,porcentaje="40"))
        cuota=self.formalizar(r2)
        antes=(Mensualidad.objects.count(),PagoMensualidad.objects.count(),MovimientoCaja.objects.count())
        informe=estado_cuenta(actor=self.direccion,inscripcion=r)
        self.assertEqual(informe["secciones"][0]["filas"][0][8],Decimal("25"))
        filtros=FiltrosFinancierosForm({},actor=self.direccion,apartado="recaudacion")
        reporte=construir_reporte(actor=self.direccion,apartado="recaudacion",filtros=filtros)
        self.assertEqual(dict(reporte["resumen"])["Cobros vigentes de terceros (incluidos en recaudación)"],Decimal("25"))
        dashboard=resumen_financiero_ciclo(actor=self.direccion,ciclo=r.ciclo_escolar)
        esperado=sum((f["saldo"] for reg in (r,r2) for f in resumenes_inscripcion(reg) if f["habilitada"]),Decimal("0"))
        self.assertEqual(dashboard["saldo_mensualidades"],esperado)
        self.client.force_login(self.caja)
        self.assertContains(self.client.get(reverse("pagos:mensualidad_comprobante",args=[pago.identificador])),"Patrocinador sintético")
        self.assertEqual((Mensualidad.objects.count(),PagoMensualidad.objects.count(),MovimientoCaja.objects.count()),antes)
