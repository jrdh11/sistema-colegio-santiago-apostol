"""Seis escenarios de lectura financiera con servicios reales y SQLite aislada."""

from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.inscripciones.models import Inscripcion
from apps.usuarios.personal_services import habilitar_caja_personal

from .anulacion_services import aprobar_anulacion, crear_solicitud_anulacion, ejecutar_anulacion
from .caja_models import JornadaCaja, MovimientoCaja
from .caja_services import resumen_jornada
from .mensual_models import Mensualidad
from .mensual_services import confirmar_pago_mensualidad
from .testing_historico import solicitud_historica, aprobacion_historica, abono_historico
from .models import PagoInscripcion
from .reportes_financieros import estado_cuenta, exigir_finanzas
from .services import resumen_inscripcion
from .testing_historico import pago_inscripcion_historico as confirmar_pago
from .testing import asegurar_jornada_pruebas


class ReportesFinancierosTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for nombre, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT), ("otra_caja", SECRETARIAT), ("coordinacion", ACADEMIC_COORDINATION), ("docente", TEACHER), ("sin_caja", SECRETARIAT)):
            actor = get_user_model().objects.create_user(username="reporte_financiero_ficticio_" + nombre)
            actor.groups.add(Group.objects.get(name=rol)); setattr(cls, nombre, actor)
        for caja in (cls.caja, cls.otra_caja):
            for tipo in ("INSCRIPCION", "MENSUALIDAD"):
                habilitar_caja_personal(actor=cls.direccion, objetivo_pk=caja.pk, habilitada=True, tipo_cobro=tipo, permitir_anulaciones=True)

    def setUp(self):
        super().setUp()
        self.jornada = asegurar_jornada_pruebas(actor=self.direccion)

    def pago(self, registro, monto="50.00", actor=None):
        p, _ = confirmar_pago(actor=actor or self.caja, inscripcion=registro, monto=monto, token_operacion=uuid.uuid4(), confirmado=True)
        registro.refresh_from_db()
        return p

    def mes(self, registro, mes=1, actor=None):
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=mes)
        return confirmar_pago_mensualidad(actor=actor or self.caja, mensualidad=cuenta, monto=str(cuenta.importe_historico), token_operacion=uuid.uuid4(), confirmado=True)[0]

    def reporte(self, apartado="recaudacion", actor=None, **filtros):
        self.client.force_login(actor or self.direccion)
        respuesta = self.client.get(reverse("pagos:finanzas", args=[apartado]), filtros)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.context["filtros"].errors)
        return respuesta.context["datos"]

    def anular(self, pago):
        solicitud, _ = crear_solicitud_anulacion(actor=self.caja, pago=pago, motivo="Error ficticio verificado", token_operacion=uuid.uuid4())
        aprobar_anulacion(actor=self.direccion, solicitud=solicitud)
        return ejecutar_anulacion(actor=self.caja, solicitud=solicitud, token_operacion=uuid.uuid4(), confirmado=True)[0]

    def test_recaudacion_por_concepto_filtros_combinados_y_sin_fondo_como_ingreso(self):
        registro = self.registrar()
        self.pago(registro)
        self.pago(registro, "30.00", actor=self.otra_caja)
        self.mes(registro)
        resultado = self.reporte()
        resumen = dict(resultado["resumen"])
        self.assertEqual(resumen["Inscripciones"], Decimal("80.00"))
        self.assertEqual(resumen["Mensualidades"], Decimal("140.00"))
        self.assertEqual(resumen["Bruto académico"], Decimal("220.00"))
        filtrado = self.reporte(tipo="INSCRIPCION", cajero=self.otra_caja.pk, jornada=registro.oferta.jornada_id, nivel=registro.oferta.nivel_id, grado=registro.oferta.grado_id)
        self.assertEqual(dict(filtrado["resumen"])["Bruto académico"], Decimal("30.00"))
        self.assertEqual(len(filtrado["secciones"][-1]["filas"]), 1)
        self.assertEqual(len(self.reporte(grado=self.primaria.grado_id)["secciones"][-1]["filas"]), 0)
        self.assertEqual(MovimientoCaja.objects.count(), 3)

    def test_abonos_saldos_historicos_y_estado_cuenta_sin_crear_obligaciones(self):
        registro = self.registrar(nombres="Expediente con abonos ficticios")
        self.pago(registro, "50.00"); self.pago(registro, "25.00", self.otra_caja)
        pre = self.registrar(nombres="Preinscripción ficticia sin pagos")
        informe = self.reporte("inscripciones")
        self.assertEqual(len(informe["secciones"][0]["filas"]), 2)
        self.assertEqual(dict(informe["resumen"])["Registros históricos sin pago"], 1)
        self.assertEqual(dict(informe["resumen"])["Saldo pendiente"], Decimal("175.00"))
        from .indicadores import resumen_financiero_ciclo
        self.assertEqual(resumen_financiero_ciclo(actor=self.direccion,
            ciclo=registro.ciclo_escolar)["saldo_inscripcion"], Decimal("175.00"))
        saldo = resumen_inscripcion(registro)
        self.assertEqual(saldo["saldo"], Decimal("175.00"))
        filtrado = self.reporte("inscripciones", cajero=self.otra_caja.pk, estado="PARCIAL")
        fila = filtrado["secciones"][0]["filas"][0]
        self.assertEqual((fila[4], fila[5], fila[6]), (Decimal("250.00"), Decimal("75.00"), Decimal("175.00")))
        antes = (Mensualidad.objects.count(), MovimientoCaja.objects.count(), list(Inscripcion.objects.values()))
        cuenta = estado_cuenta(actor=self.direccion, inscripcion=registro)
        self.client.force_login(self.direccion)
        pantalla = self.client.get(reverse("pagos:estado_cuenta", args=[registro.pk]))
        self.assertContains(pantalla, "Obligaciones y saldos")
        self.assertContains(pantalla, "Saldo pendiente")
        self.assertNotContains(pantalla, "Histórico sin clasificación")
        self.assertContains(self.client.get(reverse("pagos:estado_cuenta", args=[registro.pk]),
            {"tab": "pagos"}), "Historial financiero")
        self.assertEqual(dict(cuenta["resumen"])["Saldo de inscripción"], saldo["saldo"])
        estado_cuenta(actor=self.direccion, inscripcion=pre)
        self.assertEqual(antes, (Mensualidad.objects.count(), MovimientoCaja.objects.count(), list(Inscripcion.objects.values())))
        self.assertEqual(pre.estado, "PREINSCRITO")

    def test_estado_cuenta_imprimible_con_diez_meses_y_saldos_vigentes(self):
        registro = self.registrar(nombres="Estudiante de prueba imprimible")
        self.pago(registro, "250.00")
        self.mes(registro, mes=1)
        self.client.force_login(self.direccion)
        respuesta = self.client.get(reverse("pagos:estado_cuenta_imprimir", args=[registro.pk]))

        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, "pagos/reportes/estado_cuenta_imprimir.html")
        self.assertEqual(len(respuesta.context["meses_familiares"]), 10)
        self.assertEqual(respuesta.context["meses_familiares"][0]["estado"], "Pagada")
        self.assertEqual(respuesta.context["meses_familiares"][-1]["mes"], "Octubre")
        resumen = dict(respuesta.context["resumen_familiar"])
        self.assertEqual(resumen["Monto pagado"], Decimal("390.00"))
        self.assertEqual(resumen["Saldo de inscripción"], Decimal("0.00"))
        self.assertEqual(resumen["Total pendiente"], resumen["Mensualidades pendientes"] + resumen["Mora pendiente"])
        self.assertContains(respuesta, "Cuota")
        self.assertContains(respuesta, "Monto pagado")
        self.assertNotContains(respuesta, "No constituye factura fiscal")
        self.assertNotContains(respuesta, "Histórico sin clasificación")
        self.assertNotContains(respuesta, "Tarifa oficial")

        for mes in (2, 3, 4):
            self.mes(registro, mes=mes)
        extenso = self.client.get(reverse("pagos:estado_cuenta_imprimir", args=[registro.pk]))
        self.assertEqual(len(extenso.context["meses_familiares"]), 10)
        self.assertIsNone(extenso.context["pagos_breves"])
        self.assertContains(extenso, "El historial completo de pagos está disponible en el sistema y en Excel.")

    def test_mensualidades_parciales_anticipadas_periodo_local_y_no_habilitadas(self):
        registro = self.registrar()
        self.pago(registro, "1.00")
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=2)
        solicitud, _ = solicitud_historica(actor=self.caja, mensualidad=cuenta, monto="40.00", motivo="Abono ficticio autorizado", token_operacion=uuid.uuid4())
        aprobacion_historica(actor=self.direccion, solicitud=solicitud, vigente_hasta=timezone.now() + timedelta(hours=1))
        abono_historico(actor=self.caja, mensualidad=cuenta, monto="40.00", autorizacion=solicitud, confirmado=True, token_operacion=uuid.uuid4())
        tarde = timezone.make_aware(datetime.combine(timezone.localdate(), datetime.min.time()).replace(hour=23, minute=55))
        with patch("django.utils.timezone.now", return_value=tarde):
            self.mes(registro)
        resultado = self.reporte("mensualidades")
        self.assertEqual(dict(resultado["resumen"])["Preparadas"], 10)
        self.assertEqual(dict(resultado["resumen"])["Con abonos"], 1)
        self.assertEqual(dict(resultado["resumen"])["Con pago anticipado vigente"], 2)
        fecha = timezone.localdate(tarde).isoformat()
        cobros = self.reporte(tipo="MENSUALIDAD", desde=fecha, hasta=fecha)
        self.assertEqual(dict(cobros["resumen"])["Mensualidades"], Decimal("180.00"))
        # Fixture histórica de ingreso tardío: solo prueba; no usa UPDATE del modelo.
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("UPDATE pagos_mensualidad SET habilitada = 0 WHERE inscripcion_id = %s AND mes = 3", [registro.pk])
        resultado = self.reporte("mensualidades")
        self.assertEqual(dict(resultado["resumen"])["No habilitadas (sin exigir)"], 1)
        self.assertEqual(dict(resultado["resumen"])["Saldo habilitado pendiente"], Decimal("1080.00"))
        self.assertEqual(len(estado_cuenta(actor=self.direccion, inscripcion=registro)["secciones"][0]["filas"]), 9)

    def test_cajeros_autoria_original_y_consulta_secretaria_limitada(self):
        registro = self.registrar()
        self.pago(registro, "30.00"); self.pago(registro, "20.00", self.otra_caja)
        datos = self.reporte("cajeros")
        self.assertEqual(len(datos["secciones"][0]["filas"]), 2)
        propios = self.reporte("cajeros", actor=self.caja)
        self.assertEqual(dict(propios["resumen"])["Bruto académico"], Decimal("30.00"))
        self.assertNotIn(self.otra_caja.username, str(propios))
        self.assertIn("Solo tus cobros", propios["nota"])
        self.assertEqual(dict(estado_cuenta(actor=self.caja, inscripcion=registro)["resumen"])["Abonado vigente"], Decimal("50.00"))
        with self.assertRaises(PermissionDenied):
            exigir_finanzas(self.caja, "recaudacion")

    def test_anulaciones_posteriores_al_periodo_no_restan_efectivo_y_preservan_historia(self):
        registro = self.registrar()
        pago = self.pago(registro, "10.00")
        self.pago(registro, "5.00")
        original = PagoInscripcion.objects.values().get(pk=pago.pk)
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(days=1)):
            reversion = self.anular(pago)
        datos = self.reporte("anulaciones", desde=timezone.localdate().isoformat(), hasta=timezone.localdate().isoformat())
        resumen = dict(datos["resumen"])
        self.assertEqual(resumen["Bruto académico"], Decimal("15.00"))
        self.assertEqual(resumen["Anulaciones administrativas"], Decimal("10.00"))
        self.assertEqual(resumen["Neto académico vigente"], Decimal("5.00"))
        self.assertEqual(resumen["Entradas físicas registradas"], Decimal("15.00"))
        self.assertEqual(resumen["Por conciliar institucional"], Decimal("10.00"))
        self.assertIn(reversion.referencia, str(datos["secciones"]))
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=self.jornada)["efectivo_esperado"], Decimal("15.00"))
        self.assertEqual(original, PagoInscripcion.objects.values().get(pk=pago.pk))
        self.assertEqual(dict(self.reporte(estado="VIGENTE")["resumen"])["Bruto académico"], Decimal("5.00"))
        # Evidencia anterior a la integración: fixture sin jornada artificial.
        PagoInscripcion.objects.create(
            inscripcion=registro, tarifa=registro.tarifa, monto=Decimal("2.50"), recibido_por=self.caja,
            token_operacion=uuid.uuid4(), costo_inscripcion=registro.costo_inscripcion,
            total_abonado_anterior=Decimal("5.00"), saldo_restante=Decimal("242.50"),
        )
        historico = dict(self.reporte()["resumen"])
        self.assertEqual(historico["Cobros sin integración de caja"], Decimal("2.50"))
        self.assertEqual(historico["Entradas físicas registradas"], Decimal("15.00"))
        self.assertEqual(historico["Bruto académico"], Decimal("17.50"))
        self.assertEqual(dict(self.reporte("mensualidades")["resumen"])["Preparadas"], 10)

    def test_permisos_excel_literal_impresion_y_parametros_sin_escrituras(self):
        registro = self.registrar(nombres="=SUM(A1:A2)")
        self.pago(registro)
        for actor in (self.coordinacion, self.docente, self.sin_caja, self.tecnico):
            self.client.force_login(actor)
            for ruta in ("finanzas", "finanzas_excel", "finanzas_imprimir"):
                self.assertEqual(self.client.get(reverse("pagos:" + ruta, args=["recaudacion"])).status_code, 403)
            self.assertEqual(self.client.get(reverse("pagos:estado_cuenta", args=[registro.pk])).status_code, 403)
        self.client.force_login(self.direccion)
        before = (list(Inscripcion.objects.values()), list(PagoInscripcion.objects.values()), list(MovimientoCaja.objects.values()), list(JornadaCaja.objects.values()))
        archivo = self.client.get(reverse("pagos:finanzas_excel", args=["inscripciones"]), {"nivel": registro.oferta.nivel_id})
        self.assertEqual(archivo.status_code, 200)
        libro = load_workbook(BytesIO(archivo.content))
        celdas = [c for hoja in libro for fila in hoja for c in fila]
        self.assertTrue(any(c.data_type == "s" and str(c.value).startswith("=SUM") for c in celdas))
        self.assertFalse(any(c.data_type == "f" or c.hyperlink for c in celdas))
        self.assertTrue(any(c.value == "Colegio Santiago Apóstol" for c in celdas))
        self.assertTrue(any(c.data_type == "n" and c.value == 200 for c in celdas))
        for ruta in ("estado_cuenta_excel", "estado_cuenta_imprimir"):
            self.assertEqual(self.client.get(reverse("pagos:" + ruta, args=[registro.pk])).status_code, 200)
        impreso = self.client.get(reverse("pagos:finanzas_imprimir", args=["recaudacion"]), {"tipo": "INSCRIPCION"})
        self.assertContains(impreso, "Reporte interno — No constituye factura fiscal")
        self.assertContains(impreso, "institution-document-heading")
        self.assertIn("no-store", impreso["Cache-Control"])
        self.assertEqual(before, (list(Inscripcion.objects.values()), list(PagoInscripcion.objects.values()), list(MovimientoCaja.objects.values()), list(JornadaCaja.objects.values())))
        self.assertEqual(self.client.get(reverse("pagos:finanzas_excel", args=["recaudacion"]), {"desde": "incorrecta"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("pagos:finanzas_excel", args=["recaudacion"]), {"tipo": ["INSCRIPCION", "MENSUALIDAD"]}).status_code, 400)
        self.assertEqual(self.client.post(reverse("pagos:finanzas", args=["recaudacion"])).status_code, 405)
        self.client.force_login(self.caja)
        self.assertEqual(self.client.get(reverse("pagos:finanzas_excel", args=["cajeros"]), {"cajero": self.otra_caja.pk}).status_code, 400)
        self.assertEqual(self.client.get(reverse("pagos:finanzas_excel", args=["inscripciones"])).status_code, 403)
        self.caja.has_perm("usuarios.registrar_cobro_mensualidad")
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False, tipo_cobro="MENSUALIDAD")
        limitado = estado_cuenta(actor=self.caja, inscripcion=registro)
        self.assertFalse(any(s["titulo"] == "Mensualidades habilitadas" for s in limitado["secciones"]))
