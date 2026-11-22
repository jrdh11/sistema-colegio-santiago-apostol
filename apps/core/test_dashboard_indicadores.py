"""Cinco verificaciones de indicadores reales con datos exclusivamente aislados."""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection, models
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academico.models import CicloEscolar
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.inscripciones import test_reportes as academico_apoyo
from apps.pagos import test_reportes_financieros as financiero_apoyo
from apps.pagos.caja_models import ArqueoCaja, JornadaCaja, MovimientoCaja
from apps.pagos.caja_services import registrar_arqueo
from apps.pagos import evento_services
from apps.pagos.custodia_services import confirmar_control, iniciar_control
from apps.pagos.mensual_models import Mensualidad
from apps.pagos.reportes_financieros import FiltrosFinancierosForm, construir_reporte
from apps.pagos.testing import asegurar_jornada_pruebas, cantidades_para_arqueo_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER


class DashboardIndicadoresTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for nombre, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT), ("otra_caja", SECRETARIAT), ("coordinacion", ACADEMIC_COORDINATION), ("docente", TEACHER), ("sin_caja", SECRETARIAT)):
            actor = get_user_model().objects.create_user(username="dash_ficticio_" + nombre)
            actor.groups.add(Group.objects.get(name=rol)); setattr(cls, nombre, actor)
        for actor in (cls.caja, cls.otra_caja):
            for tipo in ("INSCRIPCION", "MENSUALIDAD"):
                habilitar_caja_personal(actor=cls.direccion, objetivo_pk=actor.pk, habilitada=True, tipo_cobro=tipo, permitir_anulaciones=True)
        cls.secretaria = cls.caja

    pago = financiero_apoyo.ReportesFinancierosTests.pago
    mes = financiero_apoyo.ReportesFinancierosTests.mes
    anular = financiero_apoyo.ReportesFinancierosTests.anular
    regla = academico_apoyo.ReportesInscripcionesTests.regla
    recibir = academico_apoyo.ReportesInscripcionesTests.recibir

    def panel(self, actor=None, **parametros):
        self.client.force_login(actor or self.direccion)
        respuesta = self.client.get(reverse("core:dashboard"), parametros)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def test_matricula_documentacion_y_distribuciones_sin_duplicados(self):
        self.registrar(nombres="Sin catálogo ficticio")
        self.regla()
        completo = self.registrar(nombres="Expediente ficticio completo")
        self.recibir(completo)
        pendiente = self.registrar(nombres="Expediente ficticio pendiente")
        revision = self.registrar(nombres="Matrícula ficticia a revisar")
        asegurar_jornada_pruebas(actor=self.direccion)
        self.pago(pendiente, "10.00"); self.pago(pendiente, "5.00")
        # Inconsistencia de fixture: el panel advierte sin reparar el estado.
        models.QuerySet(model=Inscripcion).filter(pk=revision.pk).update(estado="INSCRITO", fecha_formalizacion=timezone.now(), formalizado_por=self.direccion)
        respuesta = self.panel(); datos = respuesta.context["indicadores"]
        self.assertEqual((datos["academico"]["estudiantes"], datos["academico"]["inscritos"], datos["academico"]["preinscritos"], datos["academico"]["revision"]), (4, 1, 2, 1))
        self.assertEqual(datos["documentacion"], {"completos": 1, "pendientes": 2, "sin_configurar": 1})
        for distribucion in datos["academico"]["distribuciones"]:
            self.assertEqual(sum(f["total"] for f in distribucion["filas"]), 4)
        self.assertContains(respuesta, "Inscritos por nivel")
        self.assertNotContains(respuesta, "Expedientes completos")
        revision.refresh_from_db(); self.assertEqual(revision.estado, "INSCRITO")

    def test_graficas_muestran_solo_matriculas_vigentes_del_ciclo(self):
        preinscrito = self.registrar(nombres="Antecedente ficticio sin pago")
        preprimaria = self.registrar(nombres="Inscrito ficticio de Preprimaria")
        primaria = self.registrar(self.primaria, nombres="Inscrito ficticio de Primaria")
        asegurar_jornada_pruebas(actor=self.direccion)
        self.pago(preprimaria, str(preprimaria.costo_inscripcion))
        self.pago(primaria, str(primaria.costo_inscripcion))
        respuesta = self.panel()
        datos = respuesta.context["indicadores"]
        self.assertEqual(datos["academico"]["inscritos"], 2)
        self.assertEqual(datos["academico"]["preinscritos"], 1)
        self.assertEqual({fila["nombre"]: fila["total"] for fila in datos["graficos"]["niveles"]},
                         {"Preprimaria": 1, "Primaria": 1, "Básico": 0, "Diversificado": 0})
        self.assertEqual({fila["nombre"]: fila["total"] for fila in datos["graficos"]["jornadas"]},
                         {"Matutina": 2, "Vespertina": 0})
        self.assertContains(respuesta, "Estudiantes inscritos formalmente")
        self.assertNotContains(respuesta, "Preinscritos")
        self.assertNotContains(respuesta, preinscrito.estudiante.nombre_completo)
        vacio = CicloEscolar.objects.create(anio=2028)
        sin_datos = self.panel(ciclo_escolar=vacio.pk)
        self.assertEqual(sin_datos.context["indicadores"]["academico"]["inscritos"], 0)
        self.assertContains(sin_datos, "Todavía no hay estudiantes inscritos formalmente en este ciclo.")

    def test_recaudacion_y_saldos_coinciden_con_reportes_con_precision_y_sin_n_mas_uno(self):
        from apps.pagos.caja_services import abrir_caja
        abrir_caja(actor=self.caja, fondo_inicial="100.01", token_operacion=uuid.uuid4(), confirmado=True)
        registro = self.registrar(nombres="Importes ficticios exactos")
        self.pago(registro, "1.01"); self.pago(registro, "0.29", self.otra_caja)
        self.mes(registro)
        revertido = self.pago(registro, "2.03"); self.anular(revertido)
        respuesta = self.panel(); datos = respuesta.context["indicadores"]
        importes = dict(datos["finanzas"]["tarjetas"])
        resumen_dashboard = datos["finanzas"]["resumen"]
        self.assertEqual([nombre for nombre, _ in resumen_dashboard], ["Neto académico vigente", "Mensualidades pendientes"])
        self.assertNotContains(respuesta, "Saldo de inscripción")
        filtro = FiltrosFinancierosForm({"ciclo_escolar": str(registro.ciclo_escolar_id)}, actor=self.direccion, apartado="recaudacion")
        reporte = construir_reporte(actor=self.direccion, apartado="recaudacion", filtros=filtro)
        self.assertEqual(importes["Inscripciones recibidas"], dict(reporte["resumen"])["Inscripciones"])
        self.assertEqual(importes["Neto académico vigente"], dict(reporte["resumen"])["Neto académico vigente"])
        self.assertEqual(importes["Mensualidades pendientes"], Decimal("1260.00"))
        self.assertEqual(importes["Neto académico vigente"], Decimal("141.30"))
        for apartado, clave, esperado in (("inscripciones", "Saldo pendiente", Decimal("248.70")), ("mensualidades", "Saldo habilitado pendiente", importes["Mensualidades pendientes"])):
            filtro = FiltrosFinancierosForm({"ciclo_escolar": str(registro.ciclo_escolar_id)}, actor=self.direccion, apartado=apartado)
            informe = construir_reporte(actor=self.direccion, apartado=apartado, filtros=filtro)
            self.assertEqual(esperado, dict(informe["resumen"])[clave])
        with CaptureQueriesContext(connection) as corto:
            self.client.get(reverse("core:dashboard"))
        for indice in range(4):
            self.registrar(nombres=f"Expediente ficticio adicional {indice}")
        with CaptureQueriesContext(connection) as largo:
            self.client.get(reverse("core:dashboard"))
        self.assertEqual(len(corto), len(largo))
        self.assertFalse(any("SELECT" in q["sql"] and '"pagos_pagoinscripcion".*' in q["sql"] for q in largo))

    def test_roles_no_reciben_cifras_financieras_ajenas_y_conservan_el_dashboard_docente(self):
        asegurar_jornada_pruebas(actor=self.direccion)
        self.assertEqual(dict(self.panel(self.caja).context["indicadores"]["finanzas"]["resumen"])["Mi recaudación de hoy"], Decimal("0.00"))
        registro = self.registrar(); self.pago(registro, "41.37"); self.pago(registro, "17.09", self.otra_caja)
        for actor in (self.coordinacion, self.sin_caja):
            with patch("apps.core.dashboard_services.resumen_financiero_ciclo", side_effect=AssertionError("No debe consultar finanzas")):
                respuesta = self.panel(actor)
            self.assertNotIn("finanzas", respuesta.context["indicadores"])
            self.assertIsNone(respuesta.context["indicadores"]["caja"])
            self.assertNotContains(respuesta, "41.37"); self.assertNotContains(respuesta, "58.46")
        respuesta = self.panel(self.caja)
        self.assertEqual(dict(respuesta.context["indicadores"]["finanzas"]["resumen"])["Mi recaudación de hoy"], Decimal("41.37"))
        self.assertNotContains(respuesta, "58.46"); self.assertNotContains(respuesta, "Saldo de inscripción")
        otro_ciclo = CicloEscolar.objects.create(anio=2028)
        self.assertEqual(dict(self.panel(self.caja, ciclo_escolar=otro_ciclo.pk).context["indicadores"]["finanzas"]["resumen"])["Mi recaudación de hoy"], Decimal("41.37"))
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(days=1)):
            self.assertEqual(dict(self.panel(self.caja).context["indicadores"]["finanzas"]["resumen"])["Mi recaudación de hoy"], Decimal("0.00"))
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False, tipo_cobro="MENSUALIDAD")
        self.assertNotContains(self.panel(self.caja), "Neto académico propio")
        permiso = Permission.objects.get(content_type__app_label="usuarios", codename="consultar_pagos")
        self.docente.user_permissions.add(permiso)
        for actor in (self.docente, self.tecnico):
            respuesta = self.panel(actor)
            self.assertIsNone(respuesta.context["indicadores"])
            self.assertEqual(len(respuesta.context["modules"]), 8)
            self.assertNotContains(respuesta, "dash-finance-title")
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=False)
        self.assertNotIn("finanzas", self.panel(self.caja).context["indicadores"])
        self.sin_caja.debe_cambiar_password = True; self.sin_caja.save(update_fields=["debe_cambiar_password"])
        self.client.force_login(self.sin_caja)
        self.assertRedirects(self.client.get(reverse("core:dashboard")), reverse("usuarios:cambiar_password"))

    def test_seleccion_ciclo_ceros_y_filtros_invalidos_sin_mezclar_datos(self):
        self.registrar()
        vacio = CicloEscolar.objects.create(anio=2028)
        respuesta = self.panel()
        self.assertEqual(respuesta.context["indicadores"]["ciclo"].anio, 2027)
        otro = self.panel(ciclo_escolar=vacio.pk).context["indicadores"]
        self.assertEqual(otro["academico"]["estudiantes"], 0)
        self.assertTrue(all(v == 0 for _, v in otro["finanzas"]["tarjetas"]))
        self.assertTrue(all(v == 0 for v in otro["documentacion"].values()))
        for parametros in ({"ciclo_escolar": "999999"}, {"ciclo_escolar": ""}, {"ciclo_escolar": ["1", "2"]}, {"usuario": "otro"}):
            invalido = self.panel(**parametros).context["indicadores"]
            self.assertIsNone(invalido["ciclo"])
            self.assertNotIn("academico", invalido); self.assertNotIn("finanzas", invalido)
        self.assertContains(self.panel(ciclo_escolar=vacio.pk), f"ciclo_escolar={vacio.pk}")

    def test_caja_real_independiente_del_ciclo_alertas_y_consulta_sin_escrituras(self):
        asegurar_jornada_pruebas(actor=self.direccion)
        registro = self.registrar(); pago = self.pago(registro, "10.00"); self.anular(pago)
        self.assertEqual(dict(self.panel(self.caja).context["indicadores"]["finanzas"]["resumen"])["Mi recaudación de hoy"], Decimal("10.00"))
        jornada = JornadaCaja.objects.get()
        control, _ = iniciar_control(actor=self.caja, jornada=jornada, token_operacion=uuid.uuid4())
        confirmar_control(actor=self.caja, operacion=control, desglose=cantidades_para_arqueo_pruebas("11.00"), confirmado=True, token_operacion=uuid.uuid4(), observaciones="Sobrante ficticio para revisión")
        registrar_arqueo(actor=self.caja, jornada=jornada, desglose=cantidades_para_arqueo_pruebas("9.00"), confirmado=True, token_operacion=uuid.uuid4(), observaciones="Faltante ficticio para revisión")
        self.client.force_login(self.direccion)
        modelos = (Inscripcion, Mensualidad, MovimientoCaja, JornadaCaja, ArqueoCaja)
        antes = {m.__name__: list(m.objects.values()) for m in modelos}
        with CaptureQueriesContext(connection) as consultas:
            respuesta = self.client.get(reverse("core:dashboard"), {"ciclo_escolar": registro.ciclo_escolar_id})
        caja = respuesta.context["indicadores"]["caja"]
        self.assertEqual(caja["estado"], "En arqueo")
        self.assertTrue(caja["arqueo_con_diferencia"] and caja["control_con_diferencia"])
        self.assertEqual(caja["anulaciones"], {"cantidad": 1, "monto": Decimal("10.00")})
        self.assertFalse(any(q["sql"].lstrip().split()[0].upper() in ("INSERT", "UPDATE", "DELETE", "REPLACE") for q in consultas))
        self.assertEqual(antes, {m.__name__: list(m.objects.values()) for m in modelos})
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(days=1)):
            self.assertTrue(self.panel().context["indicadores"]["caja"]["fuera_fecha"])
        self.assertIn("no-store", respuesta["Cache-Control"])
        self.assertEqual(self.client.post(reverse("core:dashboard")).status_code, 405)

    def test_requisitos_documentales_no_aparecen_en_menu_de_direccion(self):
        self.assertNotContains(self.panel(self.direccion), "Requisitos documentales")
        self.assertContains(self.panel(self.coordinacion), "Requisitos documentales")

    def test_recaudacion_de_hoy_incluye_inscripcion_mensualidad_y_evento(self):
        asegurar_jornada_pruebas(actor=self.direccion)
        registro = self.registrar(nombres="Cobros diarios ficticios")
        inscripcion = self.pago(registro, str(registro.costo_inscripcion))
        mensualidad = self.mes(registro)
        permisos = Permission.objects.filter(
            content_type__app_label="usuarios", codename__in=(
                "crear_eventos", "publicar_eventos", "registrar_participacion_evento",
            ),
        )
        self.coordinacion.user_permissions.add(*permisos)
        evento = evento_services.guardar(actor=self.coordinacion, datos={
            "nombre": "Actividad ficticia", "descripcion": "Solo pruebas",
            "ciclo": registro.ciclo_escolar, "fecha_evento": None,
            "fecha_limite": date(2027, 3, 10), "monto": "50.00",
            "modalidad": "ESTUDIANTE", "alcance": "GENERAL", "voluntaria": True,
            "fundamento": "Verificación ficticia", "observaciones": "",
        })
        vista = evento_services.preview(actor=self.coordinacion, evento=evento)
        evento_services.publicar(actor=self.coordinacion, evento=evento, token=vista["token"], confirmado=True)
        solicitud = evento.solicitudes.get()
        evento_services.participacion(actor=self.coordinacion, solicitud=solicitud, estado="ACEPTADA", motivo="Prueba ficticia")
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.caja.pk, habilitada=True, tipo_cobro="EVENTO", permitir_anulaciones=True)
        cajero = get_user_model().objects.get(pk=self.caja.pk)
        pago_evento, _ = evento_services.cobrar(actor=cajero, solicitud=solicitud, monto="50.00", token=uuid.uuid4(), confirmado=True)
        importe_hoy = dict(self.panel(cajero).context["indicadores"]["finanzas"]["resumen"])["Mi recaudación de hoy"]
        self.assertEqual(importe_hoy, inscripcion.monto + mensualidad.monto + pago_evento.monto)
