"""Ocho escenarios documentales con expedientes exclusivamente de pruebas."""

from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory
from django.urls import reverse

from apps.academico.models import CicloEscolar, OfertaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.estudiantes.models import Estudiante
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.pagos.models import PagoInscripcion
from apps.pagos.services import resumen_inscripcion
from apps.pagos.testing_historico import pago_inscripcion_historico as confirmar_pago
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .models import DocumentoInscripcion, HistorialDocumento, ListaDocumental, RequisitoDocumental, TipoDocumento
from .policy import puede_configurar_requisitos, puede_consultar_documentacion
from .services import (
    actualizar_tipo_documento, configurar_requisito, crear_tipo_documento,
    preparar_documentacion, registrar_estado_documento, resumen_documentacion,
)


class DocumentacionTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (
            ("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION),
            ("secretaria", SECRETARIAT), ("docente", TEACHER),
        ):
            cuenta = get_user_model().objects.create_user(username=f"documental_ficticio_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)

    def tipo(self, *, actor=None, **cambios):
        codigo = f"documento_ficticio_{uuid.uuid4().hex[:12]}"
        datos = {
            "codigo": codigo, "nombre": f"Documento ficticio {codigo}",
            "descripcion": "Requisito exclusivo de la base de pruebas.",
            "ambito": "ACADEMICO", "activo": True, "orden": 10,
        }
        datos.update(cambios)
        return crear_tipo_documento(
            actor=actor or self.direccion, datos=datos, token_operacion=uuid.uuid4(),
        )[0]

    def regla(self, tipo=None, *, actor=None, **cambios):
        datos = {
            "tipo_documento": (tipo or self.tipo()).pk,
            "ciclo_escolar": self.oferta.ciclo_escolar_id,
            "nivel": None, "carrera": None, "grado": None,
            "condicion": "TODOS", "obligatorio": True, "vigente": True,
        }
        datos.update(cambios)
        return configurar_requisito(
            actor=actor or self.direccion, datos=datos, token_operacion=uuid.uuid4(),
        )[0]

    def documento(self, registro):
        return DocumentoInscripcion.objects.get(lista__inscripcion=registro)

    def cambiar(self, documento, estado="RECIBIDO", *, actor=None, **extra):
        return registrar_estado_documento(
            actor=actor or self.secretaria, documento=documento, estado=estado,
            token_operacion=extra.pop("token_operacion", uuid.uuid4()),
            version_revisada=extra.pop("version_revisada", documento.version), **extra,
        )

    def test_configuracion_auditada_y_coordinacion_limitada_al_ambito_academico(self):
        academico = self.tipo(actor=self.coordinacion)
        administrativo = self.tipo(ambito="ADMINISTRATIVO")
        self.regla(academico, actor=self.coordinacion)
        self.assertTrue(puede_configurar_requisitos(self.coordinacion, "ACADEMICO"))
        self.assertFalse(puede_configurar_requisitos(self.coordinacion, "ADMINISTRATIVO"))
        cantidad = TipoDocumento.objects.count()
        with self.assertRaises(PermissionDenied):
            self.tipo(actor=self.coordinacion, ambito="ADMINISTRATIVO")
        with self.assertRaises(PermissionDenied):
            self.regla(administrativo, actor=self.coordinacion)
        with self.assertRaises(PermissionDenied):
            self.tipo(actor=self.secretaria)
        self.assertEqual(TipoDocumento.objects.count(), cantidad)
        self.client.force_login(self.coordinacion)
        response = self.client.post(reverse("documentacion:tipo_nuevo"), {
            "codigo": "tipo_admin_manipulado_ficticio", "nombre": "Tipo ficticio rechazado",
            "descripcion": "", "ambito": "ADMINISTRATIVO", "activo": "on", "orden": "1",
            "token_operacion": str(uuid.uuid4()),
        })
        self.assertIn(response.status_code, (200, 403))
        self.assertEqual(TipoDocumento.objects.count(), cantidad)

    def test_reglas_por_ciclo_nivel_carrera_grado_y_continuidad_sin_duplicar_catalogos(self):
        general = self.regla()
        continuante = self.regla(condicion="CONTINUA")
        nuevo = self.regla(condicion="NUEVO")
        prekinder = self.regla(nivel=self.oferta.nivel_id, grado=self.oferta.grado_id)
        primaria = self.regla(nivel=self.primaria.nivel_id)
        otro_ciclo = CicloEscolar.objects.create(anio=2028)
        futura = self.regla(ciclo_escolar=otro_ciclo.pk)
        oferta_carrera = OfertaAcademica.objects.filter(carrera__isnull=False).first()
        carrera = self.regla(nivel=oferta_carrera.nivel_id, carrera=oferta_carrera.carrera_id, grado=oferta_carrera.grado_id)
        existente = self.registrar()
        entrante = self.registrar(nombres="Nuevo ficticio", estudia_en_colegio="", establecimiento_origen="", tipo_establecimiento="")
        diversificado = self.registrar(oferta_carrera, nombres="Carrera ficticia")
        asignados = lambda registro: set(DocumentoInscripcion.objects.filter(lista__inscripcion=registro).values_list("requisito_id", flat=True))
        self.assertEqual(asignados(existente), {general.pk, continuante.pk, prekinder.pk})
        self.assertEqual(asignados(entrante), {general.pk, nuevo.pk, prekinder.pk})
        self.assertEqual(asignados(diversificado), {general.pk, continuante.pk, carrera.pk})
        self.assertNotIn(primaria.pk, asignados(existente))
        self.assertNotIn(futura.pk, asignados(existente))

    def test_generacion_dentro_del_registro_idempotente_y_fallo_revierte_expediente(self):
        self.regla()
        registro = self.registrar()
        lista = ListaDocumental.objects.get(inscripcion=registro)
        self.assertTrue(lista.configurada)
        self.assertEqual(DocumentoInscripcion.objects.filter(lista=lista).count(), 1)
        for _ in range(2):
            repetida, creada = preparar_documentacion(actor=self.secretaria, inscripcion=registro, token_operacion=uuid.uuid4())
            self.assertEqual(repetida.pk, lista.pk)
            self.assertFalse(creada)
        self.assertEqual(ListaDocumental.objects.count(), 1)
        self.assertEqual(HistorialDocumento.objects.count(), 0)
        antes = (Estudiante.objects.count(), Inscripcion.objects.count(), ListaDocumental.objects.count())
        datos = self.obtener_datos(nombres="Expediente documental fallido ficticio")
        with patch("apps.documentacion.services.generar_documentacion_inscripcion", side_effect=ValidationError("Fallo documental ficticio")):
            response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertEqual((Estudiante.objects.count(), Inscripcion.objects.count(), ListaDocumental.objects.count()), antes)

    def test_recepcion_y_correcciones_conservan_historial_y_exigen_motivo_y_confirmacion(self):
        self.regla()
        registro = self.registrar()
        documento = self.documento(registro)
        token = uuid.uuid4()
        version = documento.version
        historial, creado = self.cambiar(documento, token_operacion=token)
        self.assertTrue(creado)
        documento.refresh_from_db()
        self.assertEqual(documento.estado, "RECIBIDO")
        self.assertIsNotNone(documento.fecha_recepcion)
        self.assertEqual(historial.actor_id, self.secretaria.pk)
        self.assertEqual((historial.estado_anterior, historial.estado_posterior), ("PENDIENTE", "RECIBIDO"))
        repetido, nuevo = self.cambiar(documento, token_operacion=token, version_revisada=version)
        self.assertFalse(nuevo)
        self.assertEqual(repetido.pk, historial.pk)
        recepcion_original = documento.fecha_recepcion
        self.cambiar(documento, observaciones="Observación adicional sin alterar la recepción")
        documento.refresh_from_db()
        self.assertEqual(documento.fecha_recepcion, recepcion_original)
        self.assertEqual(documento.verificado_por_id, self.secretaria.pk)
        with self.assertRaises(PermissionDenied):
            self.cambiar(documento, "OBSERVADO", observaciones="Revisión ficticia")
        with self.assertRaises(ValidationError):
            self.cambiar(documento, "OBSERVADO", actor=self.coordinacion, observaciones="Revisión ficticia")
        self.cambiar(documento, "OBSERVADO", actor=self.coordinacion, observaciones="Documento ficticio ilegible", motivo="Corregir recepción ficticia", confirmado=True)
        documento.refresh_from_db()
        self.assertEqual(documento.estado, "OBSERVADO")
        self.assertEqual(documento.verificado_por_id, self.coordinacion.pk)
        self.assertIsNone(documento.fecha_recepcion)
        self.cambiar(documento, "NO_APLICA", actor=self.direccion, motivo="Excepción documental de pruebas", confirmado=True)
        documento.refresh_from_db()
        self.assertEqual(documento.estado, "NO_APLICA")
        self.assertEqual(HistorialDocumento.objects.filter(documento=documento).count(), 4)

    def test_acceso_institucional_csrf_campos_cerrados_sin_archivos_y_admin_de_consulta(self):
        self.regla()
        registro = self.registrar()
        documento = self.documento(registro)
        panel = reverse("documentacion:panel", args=[registro.pk])
        self.assertEqual(Client().get(panel).status_code, 302)
        for actor in (self.docente, self.lector, self.tecnico):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(panel).status_code, 403)
        self.assertFalse(puede_consultar_documentacion(self.docente))
        self.client.force_login(self.secretaria)
        self.assertContains(self.client.get(panel), documento.nombre_snapshot)
        url = reverse("documentacion:registrar_documento", args=[documento.identificador])
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.secretaria)
        self.assertEqual(csrf.post(url, {"estado": "RECIBIDO"}).status_code, 403)
        form = self.client.get(url).context["form"]
        datos = {"estado": "RECIBIDO", "version_revisada": str(documento.version), "token_operacion": str(form["token_operacion"].value())}
        for campo, valor in (("inscripcion", registro.pk), ("archivo", SimpleUploadedFile("documento-ficticio.pdf", b"archivo ficticio"))):
            response = self.client.post(url, {**datos, campo: valor})
            self.assertEqual(response.status_code, 200)
            documento.refresh_from_db()
            self.assertEqual(documento.estado, "PENDIENTE")
        self.assertEqual(self.archivos_media(), [])
        get_user_model().objects.filter(pk=self.secretaria.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            self.cambiar(documento)
        request = RequestFactory().get("/admin/")
        request.user = self.tecnico
        for modelo in (TipoDocumento, RequisitoDocumental, ListaDocumental, DocumentoInscripcion, HistorialDocumento):
            controller = admin.site._registry[modelo]
            self.assertFalse(controller.has_add_permission(request))
            self.assertFalse(controller.has_change_permission(request))
            self.assertFalse(controller.has_delete_permission(request))

    def test_consultas_no_escriben_lista_vacia_no_completa_e_historia_preserva_versiones(self):
        registro = self.registrar()
        lista = ListaDocumental.objects.get(inscripcion=registro)
        self.assertFalse(lista.configurada)
        self.assertFalse(resumen_documentacion(actor=self.secretaria, inscripcion=registro)["completa"])
        self.client.force_login(self.secretaria)
        with patch("apps.documentacion.services.generar_documentacion_inscripcion", return_value=None):
            historico = self.registrar(nombres="Registro anterior a documentación ficticio")
        self.assertFalse(ListaDocumental.objects.filter(inscripcion=historico).exists())
        antes = list(ListaDocumental.objects.values())
        self.assertEqual(self.client.get(reverse("documentacion:panel", args=[registro.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("documentacion:panel", args=[historico.pk])).status_code, 200)
        self.assertEqual(list(ListaDocumental.objects.values()), antes)
        self.assertFalse(ListaDocumental.objects.filter(inscripcion=historico).exists())
        tipo = self.tipo(nombre="Nombre documental ficticio inicial")
        regla = self.regla(tipo)
        lista, _ = preparar_documentacion(actor=self.secretaria, inscripcion=registro, token_operacion=uuid.uuid4())
        lista_historica, creada = preparar_documentacion(actor=self.secretaria, inscripcion=historico, token_operacion=uuid.uuid4())
        self.assertTrue(creada)
        self.assertTrue(lista_historica.configurada)
        documento = self.documento(registro)
        self.assertTrue(lista.configurada)
        token = uuid.uuid4()
        actualizar_tipo_documento(actor=self.direccion, tipo=tipo, datos={"nombre": "Nombre documental ficticio actualizado"}, token_operacion=token, motivo="Actualizar catálogo ficticio")
        datos_regla = {"tipo_documento": tipo.pk, "ciclo_escolar": registro.ciclo_escolar_id, "nivel": None, "carrera": None, "grado": None, "condicion": "TODOS", "obligatorio": False, "vigente": True}
        segunda, _ = configurar_requisito(actor=self.direccion, requisito=regla, datos=datos_regla, token_operacion=uuid.uuid4(), motivo="Nueva versión ficticia opcional")
        self.assertNotEqual(segunda.pk, regla.pk)
        documento.refresh_from_db()
        self.assertEqual(documento.nombre_snapshot, "Nombre documental ficticio inicial")
        self.assertTrue(documento.obligatorio)
        preparar_documentacion(actor=self.secretaria, inscripcion=registro, token_operacion=uuid.uuid4())
        documento.refresh_from_db()
        self.assertEqual(documento.requisito_id, regla.pk)
        self.assertEqual(DocumentoInscripcion.objects.filter(lista=lista).count(), 1)

    def test_documentacion_no_mueve_dinero_ni_bloquea_formalizacion_y_auditoria_es_atomica(self):
        self.regla()
        registro = self.registrar()
        documento = self.documento(registro)
        self.assertEqual(registro.estado, "PREINSCRITO")
        self.assertFalse(PagoInscripcion.objects.exists())
        with patch("apps.documentacion.services.HistorialDocumento.objects.create", side_effect=ValidationError("Fallo ficticio de auditoría")):
            with self.assertRaises(ValidationError):
                self.cambiar(documento)
        documento.refresh_from_db()
        self.assertEqual(documento.estado, "PENDIENTE")
        self.assertFalse(HistorialDocumento.objects.exists())
        solo_documentos = self.registrar(nombres="Preinscrito documental completo ficticio")
        self.cambiar(self.documento(solo_documentos))
        solo_documentos.refresh_from_db()
        self.assertEqual(solo_documentos.estado, "PREINSCRITO")
        self.assertTrue(resumen_documentacion(actor=self.secretaria, inscripcion=solo_documentos)["completa"])
        self.assertFalse(PagoInscripcion.objects.exists())
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=self.secretaria.pk, habilitada=True)
        asegurar_jornada_pruebas(actor=self.secretaria)
        confirmar_pago(actor=self.secretaria, inscripcion=registro, monto="250.00", confirmado=True, token_operacion=uuid.uuid4())
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(resumen_inscripcion(registro)["saldo"], Decimal("0.00"))
        self.assertFalse(resumen_documentacion(actor=self.secretaria, inscripcion=registro)["completa"])
        self.cambiar(documento)
        self.assertEqual(PagoInscripcion.objects.count(), 1)
        self.assertEqual(registro.costo_inscripcion, Decimal("250.00"))

    def test_version_obsoleta_token_de_otro_documento_y_relaciones_invalidas_se_rechazan(self):
        self.regla()
        primero = self.documento(self.registrar())
        segundo = self.documento(self.registrar(nombres="Otro expediente documental ficticio"))
        version = primero.version
        token = uuid.uuid4()
        self.cambiar(primero, "OBSERVADO", observaciones="Observación ficticia", token_operacion=token)
        primero.refresh_from_db()
        with self.assertRaises(ValidationError):
            self.cambiar(primero, version_revisada=version)
        with self.assertRaises(ValidationError):
            self.cambiar(segundo, "OBSERVADO", observaciones="Observación ficticia", token_operacion=token)
        segundo.refresh_from_db()
        self.assertEqual(segundo.estado, "PENDIENTE")
        self.assertEqual(HistorialDocumento.objects.count(), 1)
        with self.assertRaises(ValidationError):
            self.regla(nivel=self.oferta.nivel_id, grado=self.primaria.grado_id)
        with self.assertRaises(ValidationError):
            self.cambiar(segundo, estado="ESTADO_ARBITRARIO")
        tipo = self.tipo()
        actualizar_tipo_documento(actor=self.direccion, tipo=tipo, datos={"activo": False}, motivo="Retiro ficticio", token_operacion=uuid.uuid4(), version_revisada=tipo.version)
        with self.assertRaises(ValidationError):
            actualizar_tipo_documento(actor=self.direccion, tipo=tipo, datos={"activo": True}, motivo="Formulario anterior ficticio", token_operacion=uuid.uuid4(), version_revisada=tipo.version)
