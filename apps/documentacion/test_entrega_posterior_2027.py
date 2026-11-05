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
from apps.pagos.services import resumen_inscripcion
from apps.pagos.testing_historico import pago_inscripcion_historico as confirmar_pago
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .catalogo_2027 import DOCUMENTOS_INICIALES_2027 as DOCUMENTOS_2027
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
            registro=Inscripcion(oferta=oferta,ciclo_escolar=oferta.ciclo_escolar,estudia_en_colegio=False,tipo_ingreso="NUEVO_ESTUDIOS")
            codigos={r.tipo_documento.codigo for r in _requisitos_aplicables(registro)}
            self.assertNotIn(DIPLOMA,codigos)
            self.assertEqual("diploma-sexto-primaria" in codigos,oferta.nivel.codigo in ("basico","diversificado"))
            self.assertEqual("diploma-tercero-basico" in codigos,oferta.nivel.codigo=="diversificado")
        oferta=next(o for o in self.ofertas() if o.nivel.codigo=="basico")
        registro=self.registrar(oferta,estudia_en_colegio="",establecimiento_origen="Centro ficticio",tipo_establecimiento="PRIVADO")
        diploma=DocumentoInscripcion.objects.get(lista__inscripcion=registro,tipo_documento__codigo="diploma-sexto-primaria")
        datos={"documento":diploma,"estado":"NO_APLICA","version_revisada":diploma.version,"confirmado":True}
        with self.assertRaises(PermissionDenied):
            registrar_estado_documento(actor=self.secretaria,token_operacion=uuid.uuid4(),motivo="Corrección ficticia",**datos)
        with self.assertRaises(ValidationError):
            registrar_estado_documento(actor=self.direccion,token_operacion=uuid.uuid4(),**datos)
        historial,creado=registrar_estado_documento(actor=self.direccion,token_operacion=uuid.uuid4(),motivo="Corrección administrativa sintética explícita",**datos)
        diploma.refresh_from_db()
        self.assertTrue(creado)
        self.assertEqual(diploma.estado,"NO_APLICA")
        self.assertIsNone(diploma.fecha_recepcion)
        self.assertEqual(diploma.verificado_por_id,self.direccion.pk)
        self.assertEqual((historial.estado_anterior,historial.estado_posterior),("PENDIENTE","NO_APLICA"))
        self.assertFalse(DocumentoInscripcion.objects.filter(estado="RECIBIDO").exists())

    def test_continuidad_excluye_diploma_en_las_23_ofertas_sin_deducirlo_del_grado(self):
        self.configurar()
        for oferta in self.ofertas():
            registro=Inscripcion(oferta=oferta,ciclo_escolar=oferta.ciclo_escolar,estudia_en_colegio=True,tipo_ingreso="REINGRESO")
            requisitos=_requisitos_aplicables(registro)
            self.assertNotIn(DIPLOMA,{r.tipo_documento.codigo for r in requisitos})
            self.assertEqual(len(requisitos),1 if oferta.grado.codigo=="prekinder" else 3 if oferta.nivel.codigo in ("primaria","preprimaria") else 4 if oferta.nivel.codigo=="basico" else 5)
        registro=self.registrar(self.primaria,estudia_en_colegio="on")
        self.assertEqual(ListaDocumental.objects.get(inscripcion=registro).finalidad,"ARCHIVO")
        self.assertEqual(DocumentoInscripcion.objects.filter(lista__inscripcion=registro).count(),3)
        self.assertFalse(DocumentoInscripcion.objects.exclude(estado="PENDIENTE").exists())
        self.client.force_login(self.secretaria)
        panel=self.client.get(reverse("documentacion:panel",args=[registro.pk]))
        self.assertContains(panel,"Confirma los documentos que están físicamente en poder del colegio")
        self.assertNotContains(panel,"Diploma del Nivel Anterior")

    def test_preinscripcion_formalizacion_y_recepcion_posterior_conservan_obligaciones_y_caja(self):
        self.configurar()
        registro = self.registrar(estudia_en_colegio="", establecimiento_origen="", tipo_establecimiento="")
        self.assertEqual(registro.estado, "PREINSCRITO")
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(JornadaCaja.objects.exists())
        self.assertEqual(DocumentoInscripcion.objects.filter(lista__inscripcion=registro, estado="PENDIENTE").count(), 1)
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.secretaria.pk, habilitada=True)
        asegurar_jornada_pruebas(actor=self.secretaria)
        pago, creado = confirmar_pago(
            actor=self.secretaria, inscripcion=registro, monto=registro.costo_inscripcion,
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        registro.refresh_from_db()
        self.assertTrue(creado)
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(DocumentoInscripcion.objects.filter(lista__inscripcion=registro, estado="PENDIENTE").count(), 1)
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
        self.assertContains(self.client.get(reverse("documentacion:panel", args=[registro.pk])), "Documentación completa")
        self.assertEqual(self.client.get(reverse("documentacion:historial", args=[documento.identificador])).status_code, 200)

    def test_actualizacion_legada_idempotente_atomica_conflictos_y_conserva_listas_historicas(self):
        self.sembrar_legado()
        registro=self.registrar(self.primaria,nombres="Lista histórica documental ficticia")
        diploma=DocumentoInscripcion.objects.get(lista__inscripcion=registro,tipo_documento__codigo=DIPLOMA)
        registrar_estado_documento(actor=self.secretaria,documento=diploma,estado="RECIBIDO",version_revisada=diploma.version,token_operacion=uuid.uuid4())
        antes=self.snapshot()
        preservados=self.snapshot((ListaDocumental,DocumentoInscripcion,HistorialDocumento))
        anteriores=list(RequisitoDocumental.objects.order_by("pk").values())
        for simulacion in (True,False):
            with self.assertRaises(CommandError):
                self.configurar(dry_run=simulacion)
        opciones={"actualizar_matriz":True,"motivo":"Actualización institucional sintética CSA-DOC-02"}
        with CaptureQueriesContext(connection) as consultas:
            self.configurar(**opciones,dry_run=True)
        prohibidos={"INSERT","UPDATE","DELETE","REPLACE","BEGIN","SAVEPOINT","COMMIT","ROLLBACK","CREATE","ALTER","DROP"}
        self.assertFalse([q for q in consultas if q["sql"].lstrip().split()[0].upper() in prohibidos])
        self.assertEqual(self.snapshot(),antes)
        from .management.commands import configurar_documentos_2027 as comando
        original=comando.configurar_requisito
        llamadas=0
        def fallo(**datos):
            nonlocal llamadas
            llamadas+=1
            if llamadas==2:
                raise ValidationError("Fallo ficticio")
            return original(**datos)
        with patch.object(comando,"configurar_requisito",side_effect=fallo),self.assertRaises(CommandError):
            self.configurar(**opciones)
        self.assertEqual(llamadas,2);self.assertEqual(self.snapshot(),antes)
        self.configurar(**opciones)
        self.assertEqual(TipoDocumento.objects.count(),8)
        self.assertEqual(TipoDocumento.objects.filter(activo=True).count(),5)
        self.assertEqual(RequisitoDocumental.objects.count(),48)
        self.assertEqual(RequisitoDocumental.objects.filter(vigente=True).count(),24)
        for anterior in anteriores:
            actual=RequisitoDocumental.objects.get(pk=anterior["id"])
            sucesora=RequisitoDocumental.objects.get(anterior=actual)
            self.assertFalse(actual.vigente);self.assertFalse(sucesora.vigente)
            self.assertIsNotNone(actual.fecha_sustitucion);self.assertEqual(actual.sustituido_por_id,self.direccion.pk)
            self.assertEqual(actual.configuracion,anterior["configuracion"])
            inmutables={k:v for k,v in anterior.items() if k not in {"vigente","fecha_sustitucion","sustituido_por_id"}}
            self.assertEqual({k:v for k,v in RequisitoDocumental.objects.filter(pk=actual.pk).values().get().items() if k in inmutables},inmutables)
            self.assertEqual((sucesora.version,sucesora.clave),(2,actual.clave));self.assertTrue(sucesora.motivo)
        self.assertEqual(self.snapshot((ListaDocumental,DocumentoInscripcion,HistorialDocumento)),preservados)
        cargado=self.snapshot()
        self.configurar(**opciones);self.configurar(**opciones,dry_run=True);self.configurar()
        self.assertEqual(self.snapshot(),cargado);self.assertEqual(Inscripcion.objects.count(),1)
        self.assertFalse(PagoInscripcion.objects.exists())
        requisito=RequisitoDocumental.objects.get(tipo_documento__codigo="certificado-nacimiento-estudiante",vigente=True)
        configurar_requisito(actor=self.direccion,requisito=requisito,datos={"obligatorio":False},motivo="Cambio manual preservado como conflicto",token_operacion=uuid.uuid4())
        conflicto=self.snapshot()
        for simulacion in (True,False):
            with self.assertRaises(CommandError):
                self.configurar(**opciones,dry_run=simulacion)
        self.assertEqual(self.snapshot(),conflicto)
