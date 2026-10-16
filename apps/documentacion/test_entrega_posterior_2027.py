"""Cuatro escenarios del diploma por procedencia y su entrega física posterior."""

from decimal import Decimal
from io import StringIO
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.academico.models import OfertaAcademica
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.pagos.caja_models import JornadaCaja, MovimientoCaja
from apps.pagos.mensual_models import Mensualidad, PagoMensualidad
from apps.pagos.models import PagoInscripcion
from apps.pagos.services import confirmar_pago, resumen_inscripcion
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .catalogo_2027 import DOCUMENTOS_2027
from .models import DocumentoInscripcion, HistorialDocumento, ListaDocumental, RequisitoDocumental, TipoDocumento
from .services import _requisitos_aplicables, configurar_requisito, crear_tipo_documento, registrar_estado_documento


DIPLOMA = "diploma-nivel-anterior"
MODELOS_DOCUMENTALES = (TipoDocumento, RequisitoDocumental, ListaDocumental, DocumentoInscripcion, HistorialDocumento)


class EntregaPosteriorDocumental2027Tests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("secretaria", SECRETARIAT)):
            cuenta = get_user_model().objects.create_user(username=f"entrega_posterior_ficticia_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)

    @staticmethod
    def configurar(**opciones):
        salida = StringIO()
        call_command("configurar_documentos_2027", stdout=salida, **opciones)
        return salida.getvalue()

    @staticmethod
    def snapshot(modelos=MODELOS_DOCUMENTALES):
        return {modelo._meta.label: list(modelo.objects.order_by("pk").values()) for modelo in modelos}

    def ofertas(self):
        ofertas = list(OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027).select_related("ciclo_escolar", "grado", "nivel"))
        self.assertEqual(len(ofertas), 23)
        return ofertas

    def sembrar_legado(self):
        tipos = {}
        for datos in DOCUMENTOS_2027:
            tipo, _ = crear_tipo_documento(actor=self.direccion, datos=datos, token_operacion=uuid.uuid4())
            tipos[tipo.codigo] = tipo
        ofertas = self.ofertas()
        niveles = {oferta.nivel.codigo: oferta.nivel_id for oferta in ofertas}
        grados = {(oferta.nivel.codigo, oferta.grado.codigo): oferta.grado_id for oferta in ofertas}
        definiciones = [(codigo, None, None) for codigo in tipos if codigo not in {DIPLOMA, "certificacion-estudios-anteriores"}]
        definiciones.extend(("certificacion-estudios-anteriores", "preprimaria", grado) for grado in ("kinder", "preparatoria"))
        definiciones.extend(("certificacion-estudios-anteriores", nivel, None) for nivel in ("primaria", "basico", "diversificado"))
        definiciones.extend((DIPLOMA, nivel, grado) for nivel, grado in (("primaria", "primero"), ("basico", "primero"), ("diversificado", "cuarto")))
        for codigo, nivel, grado in definiciones:
            configurar_requisito(actor=self.direccion, datos={
                "tipo_documento": tipos[codigo].pk, "ciclo_escolar": self.oferta.ciclo_escolar_id,
                "nivel": niveles[nivel] if nivel else None, "grado": grados[nivel, grado] if grado else None,
                "carrera": None, "condicion": "TODOS", "obligatorio": True, "vigente": True,
            }, token_operacion=uuid.uuid4())
        self.assertEqual(RequisitoDocumental.objects.count(), 12)

    def test_diploma_nuevo_aplica_en_23_ofertas_y_no_aplica_exige_autoridad_y_motivo(self):
        self.configurar()
        for oferta in self.ofertas():
            with self.subTest(oferta=oferta.pk):
                registro = Inscripcion(oferta=oferta, ciclo_escolar=oferta.ciclo_escolar, estudia_en_colegio=False)
                requisitos = _requisitos_aplicables(registro)
                self.assertEqual(sum(requisito.tipo_documento.codigo == DIPLOMA for requisito in requisitos), 1)
                self.assertEqual(len(requisitos), 5 if oferta.grado.codigo == "prekinder" else 6)
        registro = self.registrar(estudia_en_colegio="", establecimiento_origen="", tipo_establecimiento="")
        diploma = DocumentoInscripcion.objects.get(lista__inscripcion=registro, tipo_documento__codigo=DIPLOMA)
        datos = {"documento": diploma, "estado": "NO_APLICA", "version_revisada": diploma.version, "confirmado": True}
        with self.assertRaises(PermissionDenied):
            registrar_estado_documento(actor=self.secretaria, token_operacion=uuid.uuid4(), motivo="Sin nivel anterior", **datos)
        with self.assertRaises(ValidationError):
            registrar_estado_documento(actor=self.direccion, token_operacion=uuid.uuid4(), **datos)
        historial, creado = registrar_estado_documento(
            actor=self.direccion, token_operacion=uuid.uuid4(),
            motivo="No tiene un nivel académico previo que permita presentar diploma.", **datos,
        )
        diploma.refresh_from_db()
        self.assertTrue(creado)
        self.assertEqual(diploma.estado, "NO_APLICA")
        self.assertIsNone(diploma.fecha_recepcion)
        self.assertEqual(diploma.verificado_por_id, self.direccion.pk)
        self.assertEqual((historial.estado_anterior, historial.estado_posterior), ("PENDIENTE", "NO_APLICA"))
        self.assertTrue(historial.motivo)
        self.assertFalse(DocumentoInscripcion.objects.filter(estado="RECIBIDO").exists())

    def test_continuidad_excluye_diploma_en_las_23_ofertas_sin_deducirlo_del_grado(self):
        self.configurar()
        for oferta in self.ofertas():
            with self.subTest(oferta=oferta.pk):
                registro = Inscripcion(oferta=oferta, ciclo_escolar=oferta.ciclo_escolar, estudia_en_colegio=True)
                requisitos = _requisitos_aplicables(registro)
                self.assertNotIn(DIPLOMA, {requisito.tipo_documento.codigo for requisito in requisitos})
                self.assertEqual(len(requisitos), 4 if oferta.grado.codigo == "prekinder" else 5)
        registro = self.registrar(self.primaria, estudia_en_colegio="on")
        self.assertFalse(DocumentoInscripcion.objects.filter(lista__inscripcion=registro, tipo_documento__codigo=DIPLOMA).exists())
        self.assertEqual(DocumentoInscripcion.objects.filter(lista__inscripcion=registro).count(), 5)
        self.client.force_login(self.secretaria)
        panel = self.client.get(reverse("documentacion:panel", args=[registro.pk]))
        self.assertEqual(panel.status_code, 200)
        self.assertNotContains(panel, "Diploma del Nivel Anterior")

    def test_preinscripcion_formalizacion_y_recepcion_posterior_conservan_obligaciones_y_caja(self):
        self.configurar()
        registro = self.registrar(estudia_en_colegio="", establecimiento_origen="", tipo_establecimiento="")
        self.assertEqual(registro.estado, "PREINSCRITO")
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(JornadaCaja.objects.exists())
        self.assertEqual(DocumentoInscripcion.objects.filter(lista__inscripcion=registro, estado="PENDIENTE").count(), 5)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.secretaria.pk, habilitada=True)
        asegurar_jornada_pruebas(actor=self.secretaria)
        pago, creado = confirmar_pago(
            actor=self.secretaria, inscripcion=registro, monto=registro.costo_inscripcion,
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        registro.refresh_from_db()
        self.assertTrue(creado)
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(DocumentoInscripcion.objects.filter(lista__inscripcion=registro, estado="PENDIENTE").count(), 5)
        self.assertEqual(resumen_inscripcion(registro)["saldo"], Decimal("0.00"))
        self.assertEqual(pago.inscripcion_id, registro.pk)
        financiero = self.snapshot((Inscripcion, PagoInscripcion, Mensualidad, PagoMensualidad, MovimientoCaja, JornadaCaja))
        documento = DocumentoInscripcion.objects.get(lista__inscripcion=registro, tipo_documento__codigo="certificado-nacimiento-estudiante")
        historial, _ = registrar_estado_documento(
            actor=self.secretaria, documento=documento, estado="RECIBIDO", token_operacion=uuid.uuid4(),
            version_revisada=documento.version,
        )
        documento.refresh_from_db()
        self.assertEqual(documento.estado, "RECIBIDO")
        self.assertIsNotNone(documento.fecha_recepcion)
        self.assertEqual(documento.verificado_por_id, self.secretaria.pk)
        self.assertEqual(historial.fecha_recepcion_posterior, documento.fecha_recepcion)
        self.assertEqual(historial.actor_id, self.secretaria.pk)
        self.assertEqual(self.snapshot((Inscripcion, PagoInscripcion, Mensualidad, PagoMensualidad, MovimientoCaja, JornadaCaja)), financiero)
        self.client.force_login(self.secretaria)
        self.assertContains(self.client.get(reverse("documentacion:panel", args=[registro.pk])), "Documentación pendiente")
        self.assertEqual(self.client.get(reverse("documentacion:historial", args=[documento.identificador])).status_code, 200)

    def test_actualizacion_legada_idempotente_atomica_conflictos_y_conserva_listas_historicas(self):
        self.sembrar_legado()
        registro = self.registrar(self.primaria, nombres="Lista histórica documental ficticia")
        diploma = DocumentoInscripcion.objects.get(lista__inscripcion=registro, tipo_documento__codigo=DIPLOMA)
        registrar_estado_documento(actor=self.secretaria, documento=diploma, estado="RECIBIDO", version_revisada=diploma.version, token_operacion=uuid.uuid4())
        antes = self.snapshot()
        preservados = self.snapshot((ListaDocumental, DocumentoInscripcion, HistorialDocumento))
        otros_requisitos = list(RequisitoDocumental.objects.exclude(tipo_documento__codigo=DIPLOMA).order_by("pk").values())
        diplomas_anteriores = list(RequisitoDocumental.objects.filter(tipo_documento__codigo=DIPLOMA).order_by("pk").values())
        for simulacion in (True, False):
            with self.subTest(dry_run=simulacion), self.assertRaises(CommandError):
                self.configurar(dry_run=simulacion)
        with CaptureQueriesContext(connection) as consultas:
            self.configurar(actualizar_diploma=True, dry_run=True)
        prohibidos = {"INSERT", "UPDATE", "DELETE", "REPLACE", "BEGIN", "SAVEPOINT", "COMMIT", "ROLLBACK", "CREATE", "ALTER", "DROP"}
        self.assertFalse([consulta["sql"] for consulta in consultas.captured_queries if consulta["sql"].lstrip().split(None, 1)[0].upper() in prohibidos])
        self.assertEqual(self.snapshot(), antes)
        from .management.commands import configurar_documentos_2027 as comando
        original = comando.configurar_requisito
        llamadas = 0

        def fallar_segunda_version(**datos):
            nonlocal llamadas
            llamadas += 1
            if llamadas == 2:
                raise ValidationError("Fallo ficticio antes de completar las versiones.")
            return original(**datos)

        with patch.object(comando, "configurar_requisito", side_effect=fallar_segunda_version), self.assertRaises(CommandError):
            self.configurar(actualizar_diploma=True)
        self.assertEqual(llamadas, 2)
        self.assertEqual(self.snapshot(), antes)
        self.configurar(actualizar_diploma=True)
        self.assertEqual(TipoDocumento.objects.count(), 6)
        self.assertEqual(RequisitoDocumental.objects.count(), 15)
        self.assertEqual(RequisitoDocumental.objects.filter(vigente=True).count(), 10)
        self.assertEqual(list(TipoDocumento.objects.order_by("pk").values()), antes[TipoDocumento._meta.label])
        self.assertEqual(list(RequisitoDocumental.objects.exclude(tipo_documento__codigo=DIPLOMA).order_by("pk").values()), otros_requisitos)
        for anterior in diplomas_anteriores:
            actual = RequisitoDocumental.objects.get(pk=anterior["id"])
            sucesora = RequisitoDocumental.objects.get(anterior=actual)
            self.assertFalse(actual.vigente)
            self.assertIsNotNone(actual.fecha_sustitucion)
            self.assertEqual(actual.sustituido_por_id, self.direccion.pk)
            self.assertEqual(actual.configuracion, anterior["configuracion"])
            anteriores_inmutables = {campo: valor for campo, valor in anterior.items() if campo not in {"vigente", "fecha_sustitucion", "sustituido_por_id"}}
            actuales_inmutables = {campo: valor for campo, valor in RequisitoDocumental.objects.filter(pk=actual.pk).values().get().items() if campo not in {"vigente", "fecha_sustitucion", "sustituido_por_id"}}
            self.assertEqual(actuales_inmutables, anteriores_inmutables)
            self.assertEqual((sucesora.version, sucesora.clave), (2, actual.clave))
            self.assertTrue(sucesora.motivo)
        diploma_vigente = RequisitoDocumental.objects.get(tipo_documento__codigo=DIPLOMA, vigente=True)
        self.assertEqual(diploma_vigente.condicion, "NUEVO")
        self.assertIsNone(diploma_vigente.nivel_id)
        self.assertIsNone(diploma_vigente.grado_id)
        self.assertEqual(self.snapshot((ListaDocumental, DocumentoInscripcion, HistorialDocumento)), preservados)
        cargado = self.snapshot()
        self.configurar(actualizar_diploma=True)
        self.configurar(actualizar_diploma=True, dry_run=True)
        self.configurar()
        self.assertEqual(self.snapshot(), cargado)
        self.assertEqual(Inscripcion.objects.count(), 1)
        self.assertFalse(PagoInscripcion.objects.exists())
        requisito = RequisitoDocumental.objects.get(tipo_documento__codigo="contrato-firmado", vigente=True)
        configurar_requisito(
            actor=self.direccion, requisito=requisito, datos={"obligatorio": False},
            motivo="Cambio local autorizado que el comando debe conservar como conflicto.", token_operacion=uuid.uuid4(),
        )
        conflicto = self.snapshot()
        for simulacion in (True, False):
            with self.subTest(conflicto=True, dry_run=simulacion), self.assertRaises(CommandError):
                self.configurar(actualizar_diploma=True, dry_run=simulacion)
        self.assertEqual(self.snapshot(), conflicto)
