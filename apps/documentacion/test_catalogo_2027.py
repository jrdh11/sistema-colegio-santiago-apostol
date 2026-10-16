"""Cuatro verificaciones del catálogo autorizado, sin datos persistentes reales."""

from io import StringIO
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.academico.models import OfertaAcademica
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.pagos.anulacion_models import ReversionPago
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.mensual_models import PagoMensualidad
from apps.pagos.models import PagoInscripcion

from .models import DocumentoInscripcion, HistorialDocumento, ListaDocumental, RequisitoDocumental, TipoDocumento
from .services import _requisitos_aplicables, configurar_requisito, crear_tipo_documento, registrar_estado_documento


CODIGOS_OFICIALES = frozenset({
    "certificado-nacimiento-estudiante", "dpi-encargado", "codigo-personal",
    "certificacion-estudios-anteriores", "diploma-nivel-anterior", "contrato-firmado",
})
UNIVERSALES = CODIGOS_OFICIALES - {"certificacion-estudios-anteriores", "diploma-nivel-anterior"}
MODELOS_DOCUMENTALES = (TipoDocumento, RequisitoDocumental, ListaDocumental, DocumentoInscripcion, HistorialDocumento)


class CatalogoDocumental2027Tests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("secretaria", SECRETARIAT)):
            cuenta = get_user_model().objects.create_user(username=f"catalogo_documental_ficticio_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)

    @staticmethod
    def configurar(**opciones):
        salida = StringIO()
        call_command("configurar_documentos_2027", stdout=salida, **opciones)
        return salida.getvalue()

    @staticmethod
    def snapshot_documental():
        return {modelo._meta.label: list(modelo.objects.order_by("pk").values()) for modelo in MODELOS_DOCUMENTALES}

    def test_carga_seis_tipos_doce_reglas_idempotente_y_simulacion_sin_escrituras(self):
        antes = self.snapshot_documental()
        with CaptureQueriesContext(connection) as consultas:
            self.configurar(dry_run=True)
        escrituras = {"INSERT", "UPDATE", "DELETE", "REPLACE", "BEGIN", "SAVEPOINT", "COMMIT", "ROLLBACK", "CREATE", "ALTER", "DROP"}
        self.assertTrue(consultas.captured_queries)
        self.assertFalse([
            consulta["sql"] for consulta in consultas.captured_queries
            if consulta["sql"].lstrip().split(None, 1)[0].upper() in escrituras
        ])
        self.assertEqual(self.snapshot_documental(), antes)
        self.configurar()
        self.assertSetEqual(set(TipoDocumento.objects.values_list("codigo", flat=True)), set(CODIGOS_OFICIALES))
        self.assertEqual(RequisitoDocumental.objects.count(), 10)
        self.assertFalse(RequisitoDocumental.objects.exclude(ciclo_escolar__anio=2027, obligatorio=True, vigente=True).exists())
        self.assertEqual(RequisitoDocumental.objects.filter(condicion="TODOS").count(), 9)
        self.assertEqual(RequisitoDocumental.objects.filter(tipo_documento__codigo="diploma-nivel-anterior", condicion="NUEVO", nivel__isnull=True, carrera__isnull=True, grado__isnull=True).count(), 1)
        administrativos = set(TipoDocumento.objects.filter(ambito="ADMINISTRATIVO").values_list("codigo", flat=True))
        self.assertSetEqual(administrativos, {"certificado-nacimiento-estudiante", "dpi-encargado", "contrato-firmado"})
        from .catalogo_2027 import DOCUMENTOS_2027
        for datos in DOCUMENTOS_2027:
            self.assertEqual(TipoDocumento.objects.get(codigo=datos["codigo"]).nombre, datos["nombre"])
        cargado = self.snapshot_documental()
        self.configurar()
        self.configurar(dry_run=True)
        self.assertEqual(self.snapshot_documental(), cargado)
        self.assertFalse(ListaDocumental.objects.exists())

    def test_aplicabilidad_exacta_de_las_23_ofertas_para_nuevos_y_continuantes(self):
        self.configurar()
        ofertas = list(OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027).select_related("nivel", "grado", "ciclo_escolar", "carrera"))
        self.assertEqual(len(ofertas), 23)
        for continua in (False, True):
            total = 0
            for oferta in ofertas:
                with self.subTest(oferta=oferta.pk, continua=continua):
                    inscripcion = Inscripcion(oferta=oferta, ciclo_escolar=oferta.ciclo_escolar, estudia_en_colegio=continua)
                    esperado = set(UNIVERSALES)
                    if oferta.grado.codigo != "prekinder":
                        esperado.add("certificacion-estudios-anteriores")
                    diploma = not continua
                    if diploma:
                        esperado.add("diploma-nivel-anterior")
                    requisitos = _requisitos_aplicables(inscripcion)
                    self.assertSetEqual({requisito.tipo_documento.codigo for requisito in requisitos}, esperado)
                    self.assertEqual(len(requisitos), len(esperado))
                    total += len(requisitos)
            self.assertEqual(total, 114 if continua else 137)

    def test_conflicto_o_fallo_intermedio_revierte_toda_la_carga_sin_sobrescribir(self):
        from .management.commands import configurar_documentos_2027 as comando
        original = comando.configurar_requisito
        contador = 0

        def fallo_intermedio(**datos):
            nonlocal contador
            contador += 1
            if contador == 2:
                raise ValidationError("Fallo intermedio ficticio de configuración.")
            return original(**datos)

        antes = self.snapshot_documental()
        with patch.object(comando, "configurar_requisito", side_effect=fallo_intermedio):
            with self.assertRaises(CommandError):
                self.configurar()
        self.assertEqual(contador, 2)
        self.assertEqual(self.snapshot_documental(), antes)
        crear_tipo_documento(actor=self.direccion, datos={
            "codigo": "certificado-nacimiento-estudiante", "nombre": "Nombre local ficticio distinto",
            "descripcion": "Configuración previa que debe conservarse.",
            "ambito": "ADMINISTRATIVO", "activo": True, "orden": 1,
        }, token_operacion=uuid.uuid4())
        conflicto = self.snapshot_documental()
        for simulacion in (True, False):
            with self.subTest(dry_run=simulacion), self.assertRaises(CommandError):
                self.configurar(dry_run=simulacion)
        self.assertEqual(self.snapshot_documental(), conflicto)

    def test_carga_conserva_requisitos_y_estados_historicos_y_recepcion_no_mueve_dinero(self):
        tipo, _ = crear_tipo_documento(actor=self.direccion, datos={
            "codigo": "requisito-local-ficticio", "nombre": "Documento local previo ficticio",
            "descripcion": "Requisito conservado de una configuración anterior de pruebas.",
            "ambito": "ACADEMICO", "activo": True, "orden": 20,
        }, token_operacion=uuid.uuid4())
        requisito, _ = configurar_requisito(actor=self.direccion, datos={
            "tipo_documento": tipo.pk, "ciclo_escolar": self.oferta.ciclo_escolar_id,
            "nivel": None, "carrera": None, "grado": None,
            "condicion": "TODOS", "obligatorio": True, "vigente": True,
        }, token_operacion=uuid.uuid4())
        documentos = []
        for nombre, estado in (("Pendiente", "PENDIENTE"), ("Recibido", "RECIBIDO"), ("Observado", "OBSERVADO")):
            registro = self.registrar(nombres=f"Expediente documental ficticio {nombre}")
            documento = DocumentoInscripcion.objects.get(lista__inscripcion=registro)
            if estado != "PENDIENTE":
                registrar_estado_documento(
                    actor=self.secretaria, documento=documento, estado=estado,
                    observaciones="Observación documental ficticia" if estado == "OBSERVADO" else "",
                    token_operacion=uuid.uuid4(), version_revisada=documento.version,
                )
                documento.refresh_from_db()
            documentos.append(documento)
        configurar_requisito(actor=self.direccion, requisito=requisito, datos={
            "tipo_documento": tipo.pk, "ciclo_escolar": self.oferta.ciclo_escolar_id,
            "nivel": None, "carrera": None, "grado": None,
            "condicion": "TODOS", "obligatorio": False, "vigente": False,
        }, motivo="Retiro autorizado del requisito local de prueba.", token_operacion=uuid.uuid4())
        tipos_previos = list(TipoDocumento.objects.values())
        requisitos_previos = list(RequisitoDocumental.objects.values())
        historico = {modelo._meta.label: list(modelo.objects.order_by("pk").values()) for modelo in (ListaDocumental, DocumentoInscripcion, HistorialDocumento)}
        matriculas = list(Inscripcion.objects.order_by("pk").values())
        financiero = {modelo._meta.label: modelo.objects.count() for modelo in (PagoInscripcion, PagoMensualidad, ReversionPago, MovimientoCaja)}
        self.configurar()
        self.assertEqual(list(TipoDocumento.objects.filter(pk=tipo.pk).values()), tipos_previos)
        self.assertEqual(list(RequisitoDocumental.objects.filter(tipo_documento=tipo).values()), requisitos_previos)
        for modelo in (ListaDocumental, DocumentoInscripcion, HistorialDocumento):
            self.assertEqual(list(modelo.objects.order_by("pk").values()), historico[modelo._meta.label])
        self.assertEqual(list(Inscripcion.objects.order_by("pk").values()), matriculas)
        self.client.force_login(self.secretaria)
        documento = documentos[2]
        panel = self.client.get(reverse("documentacion:panel", args=[documento.lista.inscripcion_id]))
        self.assertContains(panel, "Catálogo 2027 sujeto a confirmación institucional y posibles ampliaciones.")
        self.assertContains(panel, "Documentación pendiente")
        url = reverse("documentacion:registrar_documento", args=[documento.identificador])
        formulario = self.client.get(url).context["form"]
        datos = {
            "estado": "RECIBIDO", "observaciones": "", "version_revisada": documento.version,
            "token_operacion": str(formulario["token_operacion"].value()),
        }
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        documento.refresh_from_db()
        self.assertEqual(documento.estado, "RECIBIDO")
        self.assertEqual(HistorialDocumento.objects.filter(documento=documento).count(), 2)
        self.assertEqual({modelo._meta.label: modelo.objects.count() for modelo in (PagoInscripcion, PagoMensualidad, ReversionPago, MovimientoCaja)}, financiero)
        self.assertEqual(list(Inscripcion.objects.order_by("pk").values()), matriculas)
