"""Caja PRE04 con cuentas e importes ficticios en SQLite de pruebas."""

import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal

from .caja_control_models import AutorizacionFondoCaja, CorteCaja, EvidenciaDepositoCaja, SolicitudCierreCaja
from .caja_control_services import autorizar_fondo_excepcional, datos_corte, registrar_corte, registrar_corte_con_retiro, registrar_evidencia_deposito, registrar_retiro
from .caja_models import JornadaCaja, MovimientoCaja
from .caja_policy import puede_aprobar_cierre
from .caja_services import abrir_caja, cerrar_caja, registrar_arqueo, solicitar_cierre_caja, resumen_jornada, reportes_rango, cancelar_procedimiento_cierre
from .models import PagoInscripcion
from .testing import asegurar_caja_general_pruebas, cantidades_para_arqueo_pruebas, verificar_base_aislada_pruebas


class ControlCajaPRE04Tests(RegistroHTTPBase):
    @classmethod
    def setUpClass(cls):
        verificar_base_aislada_pruebas()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        asegurar_caja_general_pruebas()
        for atributo, rol in (("direccion", DIRECTION), ("cajero", SECRETARIAT),
                              ("coordinacion", ACADEMIC_COORDINATION), ("docente", TEACHER)):
            cuenta = get_user_model().objects.create_user(username="pre04_ficticio_" + atributo)
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.cajero.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION", permitir_anulaciones=True)

    def abrir(self, fondo="2500.00", **extra):
        return abrir_caja(actor=self.cajero, fondo_inicial=fondo, token_operacion=uuid.uuid4(), confirmado=True, **extra)[0]

    def cortar(self, jornada, *, hora=16, minuto=0, token=None, contado=None, observaciones=""):
        instante = datetime.combine(jornada.fecha_operativa, time(hora, minuto),
                                    tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=instante):
            esperado = datos_corte(jornada)["saldo_actual"]
            return registrar_corte(actor=self.cajero, jornada=jornada,
                token_operacion=token or uuid.uuid4(), confirmado=True,
                desglose=cantidades_para_arqueo_pruebas(contado if contado is not None else esperado),
                observaciones=observaciones)

    def contar(self, jornada, monto):
        return registrar_arqueo(actor=self.cajero, jornada=jornada,
            desglose=cantidades_para_arqueo_pruebas(monto), token_operacion=uuid.uuid4(), confirmado=True)[0]

    def cerrar(self, jornada, monto, **extra):
        arqueo = self.contar(jornada, monto)
        solicitud, _ = solicitar_cierre_caja(actor=self.cajero, jornada=jornada,
            confirmado=True, arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4(), **extra)
        return cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            solicitud=solicitud.identificador, arqueo_revisado=arqueo.identificador, **extra)

    def test_apertura_post_con_fondo_trasladado_y_cambio_de_fecha(self):
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_abrir")
        primera_forma = self.client.get(url).context["form"]
        self.assertFalse(primera_forma.fields["fondo_inicial"].disabled)
        respuesta = self.client.post(url, {
            "token_operacion": primera_forma["token_operacion"].value(),
            "fondo_inicial": "2025.00", "confirmado": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        primera = JornadaCaja.objects.get()
        self.cerrar(primera, "2025.00")

        segunda_forma = self.client.get(url).context["form"]
        self.assertTrue(segunda_forma.fields["fondo_inicial"].disabled)
        self.assertEqual(segunda_forma["fondo_inicial"].value(), Decimal("2025.00"))
        pagina = self.client.get(url)
        self.assertContains(pagina, "Fondo trasladado:")
        self.assertContains(pagina, "Q2025.00")
        self.assertNotContains(pagina, "Fondo excepcional autorizado")
        datos = {"token_operacion": segunda_forma["token_operacion"].value(), "confirmado": "on"}
        error = self.client.post(url, datos)
        self.assertEqual(error.status_code, 200)
        self.assertContains(error, "Confirma y justifica expresamente la apertura excepcional")
        self.assertEqual(error.context["form"]["fondo_inicial"].value(), Decimal("2025.00"))
        self.assertEqual(JornadaCaja.objects.count(), 1)
        respuesta = self.client.post(url, {
            **datos, "fondo_inicial": "1.00", "confirmar_excepcional": "on",
            "motivo_excepcional": "Nueva jornada ficticia del mismo día",
        })
        self.assertEqual(respuesta.status_code, 302)
        segunda = JornadaCaja.objects.get(secuencia=2)
        self.assertEqual(segunda.fondo_inicial, Decimal("2025.00"))
        self.cerrar(segunda, "2025.00")

        manana = datetime.combine(timezone.localdate() + timedelta(days=1), time(10),
                                   tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=manana):
            tercera_forma = self.client.get(url).context["form"]
            self.assertTrue(tercera_forma.fields["fondo_inicial"].disabled)
            self.assertEqual(self.client.post(url, {
                "token_operacion": tercera_forma["token_operacion"].value(),
                "confirmado": "on",
            }).status_code, 302)
        tercera = JornadaCaja.objects.get(fecha_operativa=manana.date())
        self.assertEqual((tercera.secuencia, tercera.fondo_inicial), (1, Decimal("2025.00")))

    def test_apertura_post_con_fondo_autorizado_y_permiso_individual(self):
        primera = self.abrir("2025.00")
        self.cerrar(primera, "2025.00")
        with self.assertRaises(ValidationError):
            self.abrir("2000.00", confirmar_excepcional=True,
                       motivo_excepcional="Diferencia ficticia sin autorización")
        autorizacion, _ = autorizar_fondo_excepcional(
            actor=self.direccion, fondo="2000.00", motivo="Diferencia ficticia revisada",
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        url = reverse("pagos:caja_abrir")
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"confirmado": "on"}).status_code, 403)
        with self.assertRaises(PermissionDenied):
            registrar_evidencia_deposito(
                actor=self.direccion, movimiento=retiro.identificador, numero_boleta="AJENA-2",
                fecha_deposito=jornada.fecha_operativa, monto_depositado="1000.00",
                token_operacion=uuid.uuid4(), confirmado=True,
            )
        self.client.force_login(self.cajero)
        forma = self.client.get(url).context["form"]
        self.assertTrue(forma.fields["fondo_inicial"].disabled)
        self.assertContains(self.client.get(url), "Usar un fondo excepcional autorizado")
        datos = {
            "token_operacion": forma["token_operacion"].value(),
            "fondo_inicial": "1.00", "confirmado": "on",
            "confirmar_excepcional": "on", "motivo_excepcional": "Nueva jornada ficticia autorizada",
        }
        rechazo = self.client.post(url, {**datos, "autorizacion_fondo": str(uuid.uuid4())})
        self.assertEqual(rechazo.status_code, 200)
        self.assertContains(rechazo, "Escoja una opción válida")
        self.assertEqual(JornadaCaja.objects.count(), 1)
        respuesta = self.client.post(url, {
            **datos,
            "autorizacion_fondo": str(autorizacion.identificador),
        })
        self.assertEqual(respuesta.status_code, 302)
        segunda = JornadaCaja.objects.get(secuencia=2)
        self.assertEqual(segunda.fondo_inicial, Decimal("2000.00"))
        self.assertEqual(segunda.autorizacion_fondo.pk, autorizacion.pk)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.cajero.pk,
                                habilitada=False, tipo_cobro="INSCRIPCION")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_fondo_trasladado_y_excepcion_auditada(self):
        primera = self.abrir()
        arqueo = registrar_arqueo(actor=self.cajero, jornada=primera,
            desglose=cantidades_para_arqueo_pruebas("2400.00"), observaciones="Faltante ficticio de Q100",
            token_operacion=uuid.uuid4(), confirmado=True)[0]
        solicitud, _ = solicitar_cierre_caja(actor=self.cajero, jornada=primera,
            confirmado=True, arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4(),
            confirmar_incidencias=True, observaciones="Faltante ficticio pendiente de investigación")
        cerrar_caja(actor=self.direccion, jornada=primera, confirmado=True,
            solicitud=solicitud.identificador, arqueo_revisado=arqueo.identificador,
            confirmar_incidencias=True, observaciones="Faltante ficticio pendiente de investigación")
        primera.refresh_from_db()
        self.assertEqual(primera.arqueo_cierre.diferencia, Decimal("-100.00"))
        self.assertEqual(primera.resumen_cierre["arqueo"]["diferencia"], "-100.00")
        with self.assertRaises(ValidationError):
            self.abrir("2500.00")
        autorizacion, _ = autorizar_fondo_excepcional(actor=self.direccion, fondo="2300.00",
            motivo="Diferencia física investigada en prueba", token_operacion=uuid.uuid4(), confirmado=True)
        segunda = self.abrir("2300.00", autorizacion_fondo=autorizacion.identificador,
                            confirmar_excepcional=True, motivo_excepcional="Otra apertura ficticia")
        self.assertEqual(segunda.fondo_inicial, Decimal("2300.00"))
        self.assertEqual(primera.arqueo_cierre.diferencia, Decimal("-100.00"))
        self.assertEqual(AutorizacionFondoCaja.objects.get(pk=autorizacion.pk).jornada_apertura_id, segunda.pk)
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=segunda)["ingresos_brutos"], 0)

    def test_corte_opcional_y_retiros_con_fondo_minimo(self):
        jornada = self.abrir()
        corte, creado = self.cortar(jornada)
        self.assertTrue(creado)
        self.assertEqual(corte.ingresos_periodo, 0)
        with self.assertRaises(ValidationError):
            registrar_retiro(actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="2000.01",
                destinatario="Banco ficticio", referencia="REF-1", motivo="Depósito ficticio",
                token_operacion=uuid.uuid4(), confirmado=True)
        token = uuid.uuid4()
        datos = dict(actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="1500.00",
                     destinatario="Banco ficticio", referencia="REF-1", motivo="Depósito ficticio",
                     token_operacion=token, confirmado=True)
        retiro, _ = registrar_retiro(**datos)
        self.assertFalse(registrar_retiro(**datos)[1])
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"], Decimal("1000.00"))
        registrar_retiro(actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="500.00",
            destinatario="Banco ficticio", referencia="", motivo="Segundo depósito ficticio",
            token_operacion=uuid.uuid4(), confirmado=True)
        segundo, _ = self.cortar(jornada, minuto=30)
        self.assertEqual((segundo.retiros_periodo, segundo.efectivo_esperado),
                         (Decimal("2000.00"), Decimal("500.00")))
        self.assertEqual(CorteCaja.objects.count(), 2)
        self.cerrar(jornada, "500.00")
        self.client.force_login(self.cajero)
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, "Depósito pendiente de comprobante")
        evidencia_url = reverse("pagos:caja_deposito_evidencia", args=[retiro.identificador])
        self.assertContains(reporte, evidencia_url)
        formulario = self.client.get(evidencia_url)
        self.assertEqual(formulario.status_code, 200)
        respuesta = self.client.post(evidencia_url, {
            "token_operacion": formulario.context["form"]["token_operacion"].value(),
            "numero_boleta": "BANCO-1", "monto_depositado": "1500.00",
            "fecha_deposito": jornada.fecha_operativa.isoformat(),
            "confirmado": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        evidencia = EvidenciaDepositoCaja.objects.get(movimiento=retiro)
        self.assertEqual(EvidenciaDepositoCaja.objects.get(pk=evidencia.pk).movimiento_id, retiro.pk)
        self.assertContains(self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk])), "Depósito comprobado")
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["ingresos_brutos"], 0)

    def test_corte_integrado_sin_retiro_no_crea_movimientos(self):
        jornada = self.abrir("2500.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_corte", args=[jornada.pk])
        instante = datetime.combine(jornada.fecha_operativa, time(16), tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=instante):
            consulta = self.client.get(url)
            self.assertContains(consulta, "Realizar retiro para depósito bancario")
            datos = {
                "token_operacion": consulta.context["form"]["token_operacion"].value(),
                **cantidades_para_arqueo_pruebas("2500.00"), "confirmado": "on",
            }
            respuesta = self.client.post(url, datos)
            self.assertEqual(respuesta.status_code, 302, respuesta.context["form"].errors if respuesta.context else "")
            self.assertEqual(self.client.post(url, datos).status_code, 302)
            cambio = self.client.post(url, {
                **datos, "retirar_deposito": "on", "monto_retiro": "100.00",
                "entidad_financiera": "Acredicom R.L.",
            })
            self.assertEqual(cambio.status_code, 200)
            self.assertContains(cambio, "otra selección de retiro")
        self.assertEqual(CorteCaja.objects.count(), 1)
        self.assertEqual(MovimientoCaja.objects.count(), 0)
        self.assertEqual(CorteCaja.objects.get().efectivo_esperado, Decimal("2500.00"))

    def test_corte_integrado_retiro_bancario_es_unico_y_posterior(self):
        jornada = self.abrir("2500.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_corte", args=[jornada.pk])
        instante = datetime.combine(jornada.fecha_operativa, time(16), tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=instante):
            consulta = self.client.get(url)
            datos = {
                "token_operacion": consulta.context["form"]["token_operacion"].value(),
                **cantidades_para_arqueo_pruebas("2500.00"), "confirmado": "on",
                "retirar_deposito": "on", "monto_retiro": "2000.00",
                "entidad_financiera": "Acredicom R.L.", "observaciones_retiro": "Traslado de prueba",
            }
            respuesta = self.client.post(url, datos)
            self.assertEqual(respuesta.status_code, 302, respuesta.context["form"].errors if respuesta.context else "")
            self.assertRedirects(respuesta, reverse("pagos:caja_estado"))
            pendiente = self.client.get(reverse("pagos:caja_estado"))
            self.assertContains(pendiente, "Mis depósitos pendientes")
            self.assertContains(pendiente, "Registrar evidencia bancaria")
            self.assertEqual(self.client.post(url, datos).status_code, 302)
            cambio = self.client.post(url, {**datos, "monto_retiro": "1900.00"})
            self.assertEqual(cambio.status_code, 200)
            self.assertContains(cambio, "datos diferentes")
        corte = CorteCaja.objects.get()
        retiro = MovimientoCaja.objects.get()
        self.assertEqual((corte.efectivo_esperado, corte.total_contado, corte.retiros_periodo),
                         (Decimal("2500.00"), Decimal("2500.00"), Decimal("0.00")))
        self.assertEqual((retiro.tipo_retiro, retiro.monto, retiro.recibido_por_id),
                         ("DEPOSITO", Decimal("2000.00"), self.cajero.pk))
        self.assertEqual(corte.registrado_por_id, retiro.recibido_por_id)
        self.assertIn(str(corte.identificador), retiro.motivo_retiro)
        self.assertEqual(datos_corte(jornada)["saldo_actual"], Decimal("500.00"))
        self.assertEqual(EvidenciaDepositoCaja.objects.count(), 0)
        resumen = resumen_jornada(actor=self.direccion, jornada=jornada)
        self.assertEqual((resumen["retiros_total"], resumen["efectivo_esperado"]),
                         (Decimal("2000.00"), Decimal("500.00")))
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, "Depósito pendiente de comprobante")
        self.assertContains(reporte, "Saldo actual Q2500.00")

    def test_retiro_sugerido_respeta_contado_esperado_y_banco_permitido(self):
        jornada = self.abrir("2500.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_corte", args=[jornada.pk])
        instante = datetime.combine(jornada.fecha_operativa, time(16), tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=instante):
            consulta = self.client.get(url)
            self.assertContains(consulta, "data-caja-retiro-maximo")
            self.assertContains(consulta, "Acredicom R.L.")
            datos = {
                "token_operacion": consulta.context["form"]["token_operacion"].value(),
                **cantidades_para_arqueo_pruebas("2400.00"),
                "observaciones": "Faltante ficticio de Q100", "confirmado": "on",
                "retirar_deposito": "on", "monto_retiro": "1900.00",
                "entidad_financiera": "Acredicom R.L.",
            }
            self.assertEqual(self.client.post(url, {**datos, "entidad_financiera": "Banco no autorizado"}).status_code, 200)
            self.assertEqual(CorteCaja.objects.count(), 0)
            with self.assertRaisesMessage(ValidationError, "entidad financiera permitida"):
                registrar_corte_con_retiro(
                    actor=self.cajero, jornada=jornada, token_operacion=uuid.uuid4(),
                    observaciones=datos["observaciones"], confirmado=True,
                    desglose=cantidades_para_arqueo_pruebas("2400.00"),
                    retirar_deposito=True, monto_retiro="1900.00",
                    entidad_financiera="Banco no autorizado",
                )
            self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(MovimientoCaja.objects.get().monto, Decimal("1900.00"))

    def test_corte_con_fondo_minimo_se_registra_sin_retiro(self):
        jornada = self.abrir("500.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_corte", args=[jornada.pk])
        instante = datetime.combine(jornada.fecha_operativa, time(16), tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=instante):
            consulta = self.client.get(url)
            datos = {
                "token_operacion": consulta.context["form"]["token_operacion"].value(),
                **cantidades_para_arqueo_pruebas("500.00"), "confirmado": "on",
            }
            self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(CorteCaja.objects.count(), 1)
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_evidencia_pendiente_continua_visible_tras_cierre(self):
        jornada = self.abrir("2500.00")
        retiro, _ = registrar_retiro(
            actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="2000.00",
            destinatario="Acredicom R.L.", referencia="", motivo="Depósito ficticio",
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        self.cerrar(jornada, "500.00")
        url_estado = reverse("pagos:caja_estado")
        url_evidencia = reverse("pagos:caja_deposito_evidencia", args=[retiro.identificador])
        self.client.force_login(self.cajero)
        dia_siguiente = timezone.now() + timedelta(days=1)
        with patch("django.utils.timezone.now", return_value=dia_siguiente):
            estado = self.client.get(url_estado)
            self.assertContains(estado, url_evidencia)
            self.client.force_login(self.direccion)
            self.assertNotContains(self.client.get(url_estado), url_evidencia)
            self.client.force_login(self.coordinacion)
            self.assertEqual(self.client.get(url_estado).status_code, 403)
            self.client.force_login(self.cajero)
            formulario = self.client.get(url_evidencia)
            self.assertEqual(formulario.status_code, 200)
            respuesta = self.client.post(url_evidencia, {
                "token_operacion": formulario.context["form"]["token_operacion"].value(),
                "numero_boleta": "ACREDICOM-PRUEBA", "fecha_deposito": timezone.localtime(dia_siguiente).date().isoformat(),
                "monto_depositado": "2000.00", "confirmado": "on",
            })
            self.assertRedirects(respuesta, url_estado)
            self.assertNotContains(self.client.get(url_estado), "Mis depósitos pendientes")

    def test_retiro_independiente_no_admite_consulta_ni_post(self):
        jornada = self.abrir("2500.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_retiro", args=[jornada.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"monto": "1500.00"}).status_code, 404)
        estado = self.client.get(reverse("pagos:caja_estado"))
        self.assertNotContains(estado, "Registrar retiro")
        self.assertContains(estado, "Corte diario")
        self.assertContains(estado, "Mis cobros de hoy")
        self.assertContains(estado, "Efectivo esperado en Caja General (caja compartida)")
        self.assertContains(estado, "Ver detalle de caja")
        self.client.force_login(self.direccion)
        direccion = self.client.get(reverse("pagos:caja_estado"))
        self.assertContains(direccion, "Ingresos de la jornada")
        self.assertNotContains(direccion, "Ver detalle de caja")
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_corte_integrado_revierte_si_retiro_vulnera_fondo(self):
        jornada = self.abrir("2500.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_corte", args=[jornada.pk])
        instante = datetime.combine(jornada.fecha_operativa, time(16), tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=instante):
            consulta = self.client.get(url)
            datos = {
                "token_operacion": consulta.context["form"]["token_operacion"].value(),
                **cantidades_para_arqueo_pruebas("2400.00"), "confirmado": "on",
                "observaciones": "Faltante ficticio de Q100", "retirar_deposito": "on",
                "monto_retiro": "2000.00", "entidad_financiera": "Acredicom R.L.",
            }
            respuesta = self.client.post(url, datos)
            self.assertEqual(respuesta.status_code, 200)
            self.assertContains(respuesta, "efectivo contado")
            self.assertEqual(CorteCaja.objects.count(), 0)
            self.assertEqual(MovimientoCaja.objects.count(), 0)
            excedido = self.client.post(url, {
                **datos, **cantidades_para_arqueo_pruebas("2600.00"),
                "observaciones": "Sobrante ficticio de Q100", "monto_retiro": "2100.00",
            })
            self.assertEqual(excedido.status_code, 200)
            self.assertContains(excedido, "retiro máximo")
            self.assertEqual(CorteCaja.objects.count(), 0)
            self.assertEqual(MovimientoCaja.objects.count(), 0)

    def test_corte_diario_con_ingreso_y_operaciones_posteriores(self):
        jornada = self.abrir("500.00")
        antes = datetime.combine(jornada.fecha_operativa, time(15, 59),
                                 tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=antes):
            with self.assertRaisesMessage(ValidationError, "desde las 16:00"):
                registrar_corte(actor=self.cajero, jornada=jornada,
                    token_operacion=uuid.uuid4(), confirmado=True,
                    desglose=cantidades_para_arqueo_pruebas("500.00"))
        self.client.force_login(self.cajero)
        hora_corte = datetime.combine(jornada.fecha_operativa, time(16, 0),
                                     tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=hora_corte):
            formulario = self.client.get(reverse("inscripciones:nueva"))
            datos = self.datos(nombres="Estudiante de corte ficticio",
                               encargado_nombre_completo="Encargada de corte ficticia")
            datos.update(token_registro=formulario.context["form"]["token_registro"].value(),
                         revision_cobro=formulario.context["firma_revision"],
                         accion_registro="PAGO", modalidad_pago="TOTAL", confirmar_cobro="on")
            self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 200)
            pago = PagoInscripcion.objects.get()
            self.assertEqual(MovimientoCaja.objects.filter(jornada=jornada).count(), 1)
            previo = resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"]
            corte, creado = self.cortar(jornada, token=uuid.uuid4())
            self.assertTrue(creado)
            self.assertEqual((corte.saldo_anterior, corte.ingresos_periodo, corte.retiros_periodo,
                              corte.efectivo_esperado),
                             (Decimal("500.00"), pago.monto, Decimal("0.00"), previo))
            self.assertEqual(corte.registrado_por_id, self.cajero.pk)
            self.assertEqual(timezone.localtime(corte.fecha).hour, 16)
            self.assertEqual(len(corte.huella_movimientos), 64)
            self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["efectivo_esperado"], previo)
            with self.assertRaisesMessage(ValidationError, "No hay movimientos nuevos"):
                self.cortar(jornada, token=uuid.uuid4())
            self.assertFalse(self.cortar(jornada, token=corte.token_operacion)[1])
            retiro, _ = registrar_retiro(actor=self.cajero, jornada=jornada,
                tipo="DEPOSITO", monto="100.00", destinatario="Banco ficticio",
                referencia="", motivo="Depósito posterior al corte", token_operacion=uuid.uuid4(),
                confirmado=True)
            self.assertEqual(retiro.monto, Decimal("100.00"))
            self.assertEqual(CorteCaja.objects.count(), 1)
            posterior, _ = self.cortar(jornada, minuto=30)
            self.assertEqual((posterior.saldo_anterior, posterior.ingresos_periodo,
                              posterior.retiros_periodo, posterior.efectivo_esperado),
                             (previo, Decimal("0.00"), Decimal("100.00"), previo - Decimal("100.00")))
            self.assertEqual(MovimientoCaja.objects.filter(jornada=jornada).count(), 2)
            self.assertEqual(jornada.estado, "ABIERTA")
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, "Saldo anterior")
        self.assertContains(reporte, "Depósito pendiente de comprobante")

    def test_corte_sin_ingresos_es_opcional_y_no_duplicable(self):
        jornada = self.abrir("750.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_corte", args=[jornada.pk])
        consulta = self.client.get(url)
        self.assertContains(consulta, "No hubo ingresos")
        self.assertEqual(CorteCaja.objects.count(), 0)
        corte, creado = self.cortar(jornada)
        self.assertTrue(creado)
        self.assertEqual((corte.saldo_anterior, corte.ingresos_periodo, corte.retiros_periodo,
                          corte.efectivo_esperado),
                         (Decimal("750.00"), Decimal("0.00"), Decimal("0.00"), Decimal("750.00")))
        self.assertFalse(self.cortar(jornada, token=corte.token_operacion)[1])
        with self.assertRaisesMessage(ValidationError, "No hay movimientos nuevos"):
            self.cortar(jornada)
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"confirmado": "on"}).status_code, 403)
        self.assertEqual(CorteCaja.objects.count(), 1)

    def test_documentos_impresos_con_conteo_diferencia_y_cierre_supervisado(self):
        jornada = self.abrir("2500.00")
        corte, _ = self.cortar(jornada, contado="2499.75", observaciones="Faltante físico verificado")
        self.assertEqual(corte.total_contado, Decimal("2499.75"))
        self.assertEqual(corte.diferencia, Decimal("-0.25"))
        self.assertEqual(sum(len(grupo["filas"]) for grupo in corte.grupos_denominaciones), 9)
        self.client.force_login(self.cajero)
        corte_url = reverse("pagos:caja_imprimir_corte", args=[jornada.pk, corte.identificador])
        respuesta = self.client.get(corte_url)
        self.assertContains(respuesta, "Corte de Caja General")
        self.assertContains(respuesta, "2499.75")
        self.assertContains(respuesta, "Faltante físico verificado")
        self.assertContains(respuesta, "Firma de supervisión")
        self.assertNotContains(respuesta, "Aprobado electrónicamente")
        self.assertEqual(respuesta["Cache-Control"].split(",")[0], "max-age=0")
        self.assertEqual(self.client.post(corte_url).status_code, 405)
        self.assertEqual(CorteCaja.objects.count(), 1)
        self.client.force_login(self.docente)
        self.assertEqual(self.client.get(corte_url).status_code, 403)
        self.client.force_login(self.cajero)
        self.cerrar(jornada, "2500.00")
        jornada.refresh_from_db()
        self.client.force_login(self.direccion)
        cierre_url = reverse("pagos:caja_imprimir_cierre", args=[jornada.pk])
        cierre = self.client.get(cierre_url)
        self.assertContains(cierre, "Cierre de Caja General")
        self.assertContains(cierre, self.direccion.username)
        self.assertContains(cierre, "2500.00")
        self.assertContains(cierre, "Inscripciones")
        self.assertContains(cierre, "Mensualidades")
        self.assertContains(cierre, "Cuotas extraordinarias")
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, "Jornada y responsables")
        self.assertContains(reporte, "Arqueo físico")
        self.assertContains(reporte, "Historial de arqueos")
        self.assertContains(reporte, 'class="caja-report-audit"')
        self.assertEqual(jornada.arqueo_cierre.contado_por_id, self.cajero.pk)

    def test_corte_historico_sin_conteo_no_toma_arqueo_posterior(self):
        jornada = self.abrir("500.00")
        historico = models.QuerySet(model=CorteCaja).bulk_create([CorteCaja(
            jornada=jornada, registrado_por=self.cajero, token_operacion=uuid.uuid4(),
            ingresos_periodo=Decimal("0.00"), retiros_periodo=Decimal("0.00"),
            efectivo_esperado=Decimal("500.00"), huella_movimientos="0" * 64,
        )])[0]
        self.cerrar(jornada, "500.00")
        self.client.force_login(self.cajero)
        pagina = self.client.get(reverse("pagos:caja_imprimir_corte", args=[jornada.pk, historico.identificador]))
        self.assertContains(pagina, "Sin desglose físico registrado")
        self.assertNotContains(pagina, "Cantidad")
        self.assertEqual(CorteCaja.objects.get(pk=historico.pk).desglose, None)

    def test_formulario_de_corte_guarda_nueve_denominaciones_y_rechaza_diferencia_sin_motivo(self):
        jornada = self.abrir("500.00")
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_corte", args=[jornada.pk])
        hora = datetime.combine(jornada.fecha_operativa, time(16, 0), tzinfo=ZoneInfo("America/Guatemala"))
        with patch("django.utils.timezone.now", return_value=hora):
            formulario = self.client.get(url).context["form"]
            self.assertEqual(len([campo for campo in formulario.fields if campo.startswith(("billete_", "moneda_"))]), 9)
            datos = {"token_operacion": str(formulario["token_operacion"].value()),
                     "billete_200": "2", "billete_100": "1", "confirmado": "on"}
            error = self.client.post(url, {**datos, "moneda_025": "1"})
            self.assertContains(error, "Justifica la diferencia")
            self.assertFalse(CorteCaja.objects.exists())
            respuesta = self.client.post(url, datos)
            self.assertEqual(respuesta.status_code, 302)
        corte = CorteCaja.objects.get()
        self.assertEqual((corte.total_contado, corte.diferencia), (Decimal("500.00"), Decimal("0.00")))
        self.assertEqual(len(corte.desglose), 9)

    def test_solo_deposito_nuevo_y_proveedor_historico_consultable(self):
        jornada = self.abrir()
        with self.assertRaises(ValidationError):
            registrar_retiro(actor=self.cajero, jornada=jornada, tipo="PROVEEDOR", monto="100.00",
                destinatario="Proveedor ficticio", referencia="", motivo="Pago anterior ficticio",
                token_operacion=uuid.uuid4(), confirmado=True)
        self.client.force_login(self.cajero)
        url = reverse("pagos:caja_retiro", args=[jornada.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        respuesta = self.client.post(url, {
            "tipo": "PROVEEDOR", "monto": "100.00", "destinatario": "Proveedor ficticio",
            "motivo": "Intento manipulado", "confirmado": "on",
        })
        self.assertEqual(respuesta.status_code, 404)
        self.assertFalse(MovimientoCaja.objects.exists())
        models.QuerySet(model=MovimientoCaja).bulk_create([MovimientoCaja(
            jornada=jornada, tipo_retiro="PROVEEDOR", token_retiro=uuid.uuid4(),
            destinatario_retiro="Proveedor histórico ficticio", motivo_retiro="Pago histórico ficticio",
            monto=Decimal("100.00"), fecha=timezone.now(), recibido_por=self.cajero,
        )])
        deposito, _ = registrar_retiro(actor=self.cajero, jornada=jornada, tipo="DEPOSITO",
            monto="50.00", destinatario="Banco ficticio", referencia="",
            motivo="Depósito histórico ficticio", token_operacion=uuid.uuid4(), confirmado=True)
        models.QuerySet(model=EvidenciaDepositoCaja).bulk_create([EvidenciaDepositoCaja(
            token_operacion=uuid.uuid4(), movimiento=deposito, referencia_bancaria="REF-ANTERIOR",
            fecha_deposito=jornada.fecha_operativa, registrado_por=self.cajero,
        )])
        self.assertEqual(resumen_jornada(actor=self.direccion, jornada=jornada)["retiros_proveedor"], Decimal("100.00"))
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, "Pago a proveedor")
        self.assertContains(reporte, "Referencia histórica REF-ANTERIOR")

    def test_boleta_monto_duplicados_y_permiso_de_evidencia(self):
        jornada = self.abrir()
        primero, _ = registrar_retiro(actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="1000.00",
            destinatario="Banco ficticio", referencia="", motivo="Depósito ficticio",
            token_operacion=uuid.uuid4(), confirmado=True)
        segundo, _ = registrar_retiro(actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="500.00",
            destinatario="Banco ficticio", referencia="", motivo="Otro depósito ficticio",
            token_operacion=uuid.uuid4(), confirmado=True)
        url = reverse("pagos:caja_deposito_evidencia", args=[primero.identificador])
        self.client.force_login(self.coordinacion)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.cajero)
        formulario = self.client.get(url).context["form"]
        datos = {"token_operacion": formulario["token_operacion"].value(),
                 "numero_boleta": "boleta-123", "fecha_deposito": jornada.fecha_operativa.isoformat(),
                 "monto_depositado": "999.00", "confirmado": "on"}
        error = self.client.post(url, datos)
        self.assertEqual(error.status_code, 200)
        self.assertContains(error, "debe coincidir exactamente")
        self.assertFalse(EvidenciaDepositoCaja.objects.exists())
        datos["monto_depositado"] = "1000.00"
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        evidencia = EvidenciaDepositoCaja.objects.get(movimiento=primero)
        self.assertEqual((evidencia.numero_boleta, evidencia.monto_depositado),
                         ("BOLETA-123", Decimal("1000.00")))
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertContains(reporte, "BOLETA-123")
        self.assertContains(reporte, "Depósito pendiente de comprobante")
        self.assertContains(reporte, reverse("pagos:caja_deposito_evidencia", args=[segundo.identificador]))

        otro_url = reverse("pagos:caja_deposito_evidencia", args=[segundo.identificador])
        otro_formulario = self.client.get(otro_url).context["form"]
        otros = {**datos, "token_operacion": otro_formulario["token_operacion"].value(),
                 "monto_depositado": "500.00", "numero_boleta": "Boleta-123"}
        duplicada = self.client.post(otro_url, otros)
        self.assertEqual(duplicada.status_code, 200)
        self.assertContains(duplicada, "boleta bancaria ya está vinculada")
        self.assertEqual(EvidenciaDepositoCaja.objects.count(), 1)
        otros["numero_boleta"] = "Boleta-456"
        self.assertEqual(self.client.post(otro_url, otros).status_code, 302)
        self.assertEqual(EvidenciaDepositoCaja.objects.count(), 2)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.cajero.pk,
                                habilitada=False, tipo_cobro="INSCRIPCION")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_evidencia_solo_del_responsable_e_historial_supervisado(self):
        jornada = self.abrir()
        retiro, _ = registrar_retiro(
            actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="1000.00",
            destinatario="Acredicom R.L.", referencia="", motivo="Retiro ficticio",
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        otro = get_user_model().objects.create_user(username="pre04_ficticio_otro_cajero")
        otro.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=otro.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION")
        url = reverse("pagos:caja_deposito_evidencia", args=[retiro.identificador])
        historial = reverse("pagos:caja_historial_depositos")
        self.client.force_login(otro)
        self.assertNotContains(self.client.get(reverse("pagos:caja_estado")), "Mis depósitos pendientes")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"confirmado": "on"}).status_code, 403)
        self.assertEqual(self.client.get(historial).status_code, 403)
        self.assertNotContains(self.client.get(reverse("pagos:caja_estado")), historial)
        with self.assertRaises(PermissionDenied):
            registrar_evidencia_deposito(
                actor=otro, movimiento=retiro.identificador, numero_boleta="AJENA-1",
                fecha_deposito=jornada.fecha_operativa, monto_depositado="1000.00",
                token_operacion=uuid.uuid4(), confirmado=True,
            )

        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"confirmado": "on"}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("pagos:caja_estado")), "Mis depósitos pendientes")
        self.assertContains(self.client.get(reverse("pagos:caja_estado")), historial)
        consulta = self.client.get(historial)
        self.assertContains(consulta, "Acredicom R.L.")
        self.assertContains(consulta, "Pendiente")
        self.assertNotContains(consulta, url)
        self.assertEqual(consulta.context["page_obj"].paginator.per_page, 25)

        self.coordinacion.user_permissions.add(Permission.objects.get(codename="aprobar_cierre_caja"))
        self.client.force_login(self.coordinacion)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"confirmado": "on"}).status_code, 403)
        self.assertContains(self.client.get(historial), "Acredicom R.L.")
        self.assertContains(self.client.get(reverse("pagos:caja_estado")), historial)

        self.client.force_login(self.cajero)
        self.assertContains(self.client.get(reverse("pagos:caja_estado")), "Mis depósitos pendientes")
        formulario = self.client.get(url).context["form"]
        datos = {
            "token_operacion": formulario["token_operacion"].value(),
            "numero_boleta": "PROPIA-1", "fecha_deposito": jornada.fecha_operativa.isoformat(),
            "monto_depositado": "1000.00", "confirmado": "on",
        }
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        cambio = self.client.post(url, {**datos, "numero_boleta": "ALTERADA-1"})
        self.assertContains(cambio, "ya tiene evidencia registrada")
        self.assertEqual(EvidenciaDepositoCaja.objects.filter(movimiento=retiro).count(), 1)
        self.assertEqual(EvidenciaDepositoCaja.objects.get(movimiento=retiro).numero_boleta, "PROPIA-1")
        self.assertNotContains(self.client.get(reverse("pagos:caja_estado")), "Mis depósitos pendientes")
        self.client.force_login(self.direccion)
        comprobados = self.client.get(historial, {"estado": "COMPROBADO", "responsable": str(self.cajero.pk)})
        self.assertContains(comprobados, "PROPIA-1")
        self.assertEqual(self.client.get(historial, {"estado": "PENDIENTE"}).context["page_obj"].paginator.count, 0)
        self.assertEqual(self.client.get(historial, {"desde": (jornada.fecha_operativa + timedelta(days=1)).isoformat()}).context["page_obj"].paginator.count, 0)

    def test_cierre_supervisado_separado_y_bloqueo(self):
        jornada = self.abrir("500.00")
        arqueo = self.contar(jornada, "500.00")
        solicitud, _ = solicitar_cierre_caja(actor=self.cajero, jornada=jornada,
            confirmado=True, arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4())
        with self.assertRaises(PermissionDenied):
            cerrar_caja(actor=self.cajero, jornada=jornada, confirmado=True,
                        solicitud=solicitud.identificador, arqueo_revisado=arqueo.identificador)
        with self.assertRaises(ValidationError):
            registrar_retiro(actor=self.cajero, jornada=jornada, tipo="DEPOSITO", monto="1.00",
                destinatario="Banco", referencia="X", motivo="Prueba", token_operacion=uuid.uuid4(), confirmado=True)
        self.assertEqual(jornada.solicitudes_cierre.get().estado, "PENDIENTE")
        self.cajero.groups.clear()
        self.cajero.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))
        self.cajero.user_permissions.add(Permission.objects.get(codename="aprobar_cierre_caja"))
        self.assertTrue(puede_aprobar_cierre(self.cajero))
        self.client.force_login(self.cajero)
        self.assertEqual(self.client.post(reverse("pagos:caja_resolver_cierre", args=[jornada.pk]),
            {"decision": "APROBAR", "confirmado": "on"}).status_code, 403)
        cerrada = cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            solicitud=solicitud.identificador, arqueo_revisado=arqueo.identificador)
        self.assertEqual(cerrada.estado, "CERRADA")
        self.assertEqual(cerrada.resumen_cierre["modalidad_cierre"], "SUPERVISADO")
        self.assertEqual(cerrada.cerrada_por_id, self.direccion.pk)
        self.assertEqual(SolicitudCierreCaja.objects.get(pk=solicitud.pk).estado, "APROBADA")

    def test_supervisor_explicito_y_cancelacion_controlada(self):
        permiso = Permission.objects.get(codename="aprobar_cierre_caja")
        jornada = self.abrir("500.00")
        arqueo = self.contar(jornada, "500.00")
        solicitud, _ = solicitar_cierre_caja(actor=self.cajero, jornada=jornada,
            confirmado=True, arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4())
        with self.assertRaises(PermissionDenied):
            cerrar_caja(actor=self.coordinacion, jornada=jornada, confirmado=True,
                        solicitud=solicitud.identificador, arqueo_revisado=arqueo.identificador)
        self.coordinacion.user_permissions.add(permiso)
        with self.assertRaises(PermissionDenied):
            cerrar_caja(actor=self.docente, jornada=jornada, confirmado=True,
                        solicitud=solicitud.identificador, arqueo_revisado=arqueo.identificador)
        self.docente.user_permissions.add(permiso)
        cancelar_procedimiento_cierre(actor=self.cajero, jornada=jornada,
            motivo="Se requiere continuar operaciones ficticias", confirmado=True)
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "ABIERTA")
        self.assertEqual(SolicitudCierreCaja.objects.get(pk=solicitud.pk).estado, "CANCELADA")
        otro_cajero = get_user_model().objects.create_user(username="pre04_ficticio_cajero_alterno")
        otro_cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=otro_cajero.pk,
                                habilitada=True, tipo_cobro="INSCRIPCION", permitir_anulaciones=False)
        nuevo_arqueo = self.contar(jornada, "500.00")
        otra_solicitud, _ = solicitar_cierre_caja(actor=otro_cajero, jornada=jornada,
            confirmado=True, arqueo_revisado=nuevo_arqueo.identificador, token_operacion=uuid.uuid4())
        self.cajero.groups.clear()
        self.cajero.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))
        self.cajero.user_permissions.add(permiso)
        self.assertTrue(puede_aprobar_cierre(self.cajero))
        self.client.force_login(self.cajero)
        self.assertEqual(self.client.post(reverse("pagos:caja_resolver_cierre", args=[jornada.pk]),
            {"decision": "APROBAR", "confirmado": "on"}).status_code, 403)
        with self.assertRaises(PermissionDenied):
            cerrar_caja(actor=self.cajero, jornada=jornada, confirmado=True,
                solicitud=otra_solicitud.identificador, arqueo_revisado=nuevo_arqueo.identificador)

    def test_reversion_posterior_invalida_revision_de_cierre(self):
        from .anulacion_services import crear_solicitud_anulacion, aprobar_anulacion, ejecutar_anulacion
        jornada = self.abrir("500.00")
        self.client.force_login(self.cajero)
        formulario = self.client.get(reverse("inscripciones:nueva"))
        self.assertEqual(formulario.status_code, 200)
        datos = self.datos(nombres="Estudiante de reversión ficticia",
                           encargado_nombre_completo="Encargada ficticia de reversión")
        datos.update(token_registro=formulario.context["form"]["token_registro"].value(),
                     revision_cobro=formulario.context["firma_revision"],
                     accion_registro="PAGO", modalidad_pago="TOTAL", confirmar_cobro="on")
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 200)
        pago = PagoInscripcion.objects.get()
        arqueo = self.contar(jornada, str(Decimal("500.00") + pago.monto))
        peticion, _ = solicitar_cierre_caja(actor=self.cajero, jornada=jornada,
            confirmado=True, arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4())
        antes = resumen_jornada(actor=self.direccion, jornada=jornada)
        anulacion, _ = crear_solicitud_anulacion(actor=self.cajero, pago=pago,
            motivo="Reversión administrativa ficticia", token_operacion=uuid.uuid4())
        aprobar_anulacion(actor=self.direccion, solicitud=anulacion,
            observaciones="Aprobación ficticia de la reversión")
        ejecutar_anulacion(actor=self.cajero, solicitud=anulacion,
            token_operacion=uuid.uuid4(), confirmado=True)
        despues = resumen_jornada(actor=self.direccion, jornada=jornada)
        self.assertEqual(antes["importe_reversiones"], Decimal("0.00"))
        self.assertEqual(despues["importe_reversiones"], pago.monto)
        self.assertEqual(despues["efectivo_esperado"], antes["efectivo_esperado"])
        with self.assertRaises(ValidationError):
            cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
                solicitud=peticion.identificador, arqueo_revisado=arqueo.identificador)
        self.assertEqual(JornadaCaja.objects.get(pk=jornada.pk).estado, "EN_ARQUEO")
        self.assertEqual(MovimientoCaja.objects.filter(jornada=jornada).count(), 1)

    def test_vista_revision_ofrece_arqueo_directo(self):
        jornada = self.abrir("500.00")
        self.client.force_login(self.cajero)
        respuesta = self.client.get(reverse("pagos:caja_revision", args=[jornada.pk]))
        self.assertContains(respuesta, "Realizar arqueo de cierre")
        self.assertContains(respuesta, reverse("pagos:caja_arqueo", args=[jornada.pk]))
        retiro_url = reverse("pagos:caja_retiro", args=[jornada.pk])
        self.assertEqual(self.client.get(retiro_url).status_code, 404)
        corte_url = reverse("pagos:caja_corte", args=[jornada.pk])
        self.assertContains(self.client.get(corte_url), "Corte diario de caja")
        self.client.force_login(self.coordinacion)
        self.assertEqual(self.client.get(retiro_url).status_code, 404)

    def test_reporte_periodo_ordinario_con_ingreso_y_retiro(self):
        primera = self.abrir("2500.00")
        self.client.force_login(self.cajero)
        self.post_integrado(self.obtener_datos(nombres="Estudiante de período ficticio"))
        pago = PagoInscripcion.objects.get()
        registrar_retiro(actor=self.cajero, jornada=primera, tipo="DEPOSITO", monto="100.00",
            destinatario="Banco ficticio", referencia="", motivo="Depósito de prueba",
            token_operacion=uuid.uuid4(), confirmado=True)
        esperado_primera = Decimal("2400.00") + pago.monto
        self.cerrar(primera, str(esperado_primera))
        segunda = self.abrir(str(esperado_primera), confirmar_excepcional=True,
                            motivo_excepcional="Segunda apertura de prueba")
        registrar_retiro(actor=self.cajero, jornada=segunda, tipo="DEPOSITO", monto="200.00",
            destinatario="Banco ficticio", referencia="", motivo="Segundo depósito de prueba",
            token_operacion=uuid.uuid4(), confirmado=True)
        resultado = reportes_rango(actor=self.direccion, desde=primera.fecha_operativa,
                                  hasta=segunda.fecha_operativa)
        totales = resultado["totales"]
        self.assertEqual(totales["fondo_inicial"], Decimal("2500.00"))
        self.assertEqual(totales["ingresos_brutos"], pago.monto)
        self.assertEqual(totales["retiros_total"], Decimal("300.00"))
        self.assertEqual(totales["efectivo_esperado"], Decimal("2200.00") + pago.monto)
        self.assertEqual(totales["diferencias_trasladadas"], Decimal("0.00"))
        self.assertEqual(totales["ajustes_fondo_autorizados"], Decimal("0.00"))
        self.assertEqual(totales["cantidad_diferencias_trasladadas"], 0)
        self.assertEqual(totales["cantidad_ajustes_fondo_autorizados"], 0)
        self.assertTrue(totales["conciliacion_completa"])
        self.client.force_login(self.direccion)
        pagina = self.client.get(reverse("pagos:caja_reporte_intervalo"))
        self.assertContains(pagina, "Fondo inicial del período")
        self.assertContains(pagina, "Total de retiros")
        self.assertNotContains(pagina, "Diferencias de arqueo trasladadas")
        self.assertNotContains(pagina, "Ajustes autorizados al fondo")

    def test_reporte_periodo_separa_diferencia_y_ajuste_autorizado(self):
        primera = self.abrir("2500.00")
        arqueo = registrar_arqueo(actor=self.cajero, jornada=primera,
            desglose=cantidades_para_arqueo_pruebas("2400.00"),
            observaciones="Faltante ficticio", token_operacion=uuid.uuid4(), confirmado=True)[0]
        solicitud, _ = solicitar_cierre_caja(actor=self.cajero, jornada=primera,
            confirmado=True, arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4(),
            confirmar_incidencias=True, observaciones="Faltante ficticio revisado")
        cerrar_caja(actor=self.direccion, jornada=primera, confirmado=True,
            solicitud=solicitud.identificador, arqueo_revisado=arqueo.identificador,
            confirmar_incidencias=True, observaciones="Faltante ficticio revisado")
        autorizacion, _ = autorizar_fondo_excepcional(actor=self.direccion, fondo="2300.00",
            motivo="Ajuste ficticio autorizado", token_operacion=uuid.uuid4(), confirmado=True)
        segunda = self.abrir("2300.00", autorizacion_fondo=autorizacion.identificador,
                            confirmar_excepcional=True, motivo_excepcional="Segunda apertura de prueba")
        resultado = reportes_rango(actor=self.direccion, desde=primera.fecha_operativa,
                                  hasta=segunda.fecha_operativa)
        totales = resultado["totales"]
        self.assertEqual(totales["fondo_inicial"], Decimal("2500.00"))
        self.assertEqual(totales["diferencias_trasladadas"], Decimal("-100.00"))
        self.assertEqual(totales["ajustes_fondo_autorizados"], Decimal("-100.00"))
        self.assertEqual(totales["cantidad_diferencias_trasladadas"], 1)
        self.assertEqual(totales["cantidad_ajustes_fondo_autorizados"], 1)
        self.assertEqual(totales["efectivo_esperado"], Decimal("2300.00"))
        self.assertTrue(totales["conciliacion_completa"])
        self.assertEqual(totales["traslados_sin_evidencia"], 0)
        self.client.force_login(self.direccion)
        pagina = self.client.get(reverse("pagos:caja_reporte_intervalo"))
        self.assertContains(pagina, "Diferencias de arqueo trasladadas")
        self.assertContains(pagina, "Ajustes autorizados al fondo")
