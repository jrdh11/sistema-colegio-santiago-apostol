"""Cinco escenarios de identidad con archivos y registros exclusivamente aislados."""

from io import BytesIO
from unittest.mock import patch
import uuid

from PIL import Image, PngImagePlugin

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, models, transaction
from django.test import Client, RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.pagos.anulacion_models import ReversionPago
from apps.pagos.anulacion_services import aprobar_anulacion, crear_solicitud_anulacion, ejecutar_anulacion
from apps.pagos.caja_models import ArqueoCaja, JornadaCaja, MovimientoCaja
from apps.pagos.caja_services import abrir_caja
from apps.pagos.mensual_models import Mensualidad, PagoMensualidad
from apps.pagos.mensual_services import confirmar_pago_mensualidad
from apps.pagos.models import PagoInscripcion
from apps.pagos.testing_historico import pago_inscripcion_historico as confirmar_pago
from apps.usuarios.personal_services import habilitar_caja_personal

from .identidad_services import actualizar_identidad, obtener_identidad
from .models import ConfiguracionInstitucional
from .role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER


def logo_prueba(*, formato="PNG", nombre=None, dimensiones=(96, 64), metadatos=False):
    contenido = BytesIO()
    opciones = {}
    if metadatos and formato == "PNG":
        etiquetas = PngImagePlugin.PngInfo()
        etiquetas.add_text("Comment", "Metadato privado de prueba")
        opciones["pnginfo"] = etiquetas
    Image.new("RGB", dimensiones, color=(16, 30, 59)).save(contenido, formato, **opciones)
    extension = "png" if formato == "PNG" else "jpg"
    return SimpleUploadedFile(
        nombre or f"marca-ficticia.{extension}", contenido.getvalue(),
        content_type="image/png" if formato == "PNG" else "image/jpeg",
    )


class IdentidadInstitucionalTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (
            ("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION),
            ("secretaria", SECRETARIAT), ("docente", TEACHER),
        ):
            cuenta = get_user_model().objects.create_user(username=f"identidad_ficticia_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)

    def subir(self, archivo=None, **cambios):
        valores = {
            "actor": self.direccion,
            "logotipo": archivo or logo_prueba(),
            "revision_revisada": ConfiguracionInstitucional.objects.get(pk=1).revision,
            "confirmar": True,
        }
        valores.update(cambios)
        return actualizar_identidad(**valores)

    def test_configuracion_unica_y_ausencia_segura_sin_escrituras_get(self):
        self.assertEqual(ConfiguracionInstitucional.objects.count(), 1)
        actual = ConfiguracionInstitucional.objects.get(pk=1)
        self.assertEqual(actual.nombre, "Colegio Santiago Apóstol")
        with self.assertRaises(ValidationError):
            ConfiguracionInstitucional(pk=2).save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO core_configuracioninstitucional "
                    "(id,nombre,logotipo,logotipo_mime,revision,fecha_actualizacion,actualizado_por_id) "
                    "VALUES (2,%s,'','',%s,NULL,NULL)",
                    [actual.nombre, uuid.uuid4().hex],
                )
        with self.assertRaises(ValidationError):
            actual.delete()
        # La ausencia también debe funcionar antes de instalar la configuración.
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM core_configuracioninstitucional")
        anonimo = Client()
        with CaptureQueriesContext(connection) as consultas:
            identidad = obtener_identidad()
            respuesta = anonimo.get(reverse("usuarios:login"))
        self.assertEqual(identidad.nombre, "Colegio Santiago Apóstol")
        self.assertFalse(identidad.logo_url)
        self.assertContains(respuesta, identidad.nombre)
        self.assertNotContains(respuesta, "/identidad/logotipo/")
        self.assertEqual(ConfiguracionInstitucional.objects.count(), 0)
        self.assertTrue(all(consulta["sql"].lstrip().upper().startswith("SELECT") for consulta in consultas))

    def test_png_jpeg_normalizados_ruta_publica_y_sustitucion_de_cache(self):
        primero = self.subir(logo_prueba(nombre="nombre-original-secreto.png", metadatos=True))
        primera_url = obtener_identidad().logo_url
        self.assertEqual(primero.actualizado_por_id, self.direccion.pk)
        self.assertIsNotNone(primero.fecha_actualizacion)
        self.assertNotIn("nombre-original-secreto", primero.logotipo.name)
        with primero.logotipo.open("rb") as archivo:
            imagen = Image.open(archivo)
            self.assertEqual(imagen.format, "PNG")
            self.assertNotIn("Comment", imagen.info)
        publico = Client().get(primera_url)
        self.assertEqual(publico.status_code, 200)
        self.assertEqual(publico["Content-Type"], "image/png")
        self.assertEqual(publico["X-Content-Type-Options"], "nosniff")
        publico.close()
        revision_anterior = primero.revision
        segundo = self.subir(logo_prueba(formato="JPEG"))
        self.assertNotEqual(segundo.revision, revision_anterior)
        self.assertNotEqual(obtener_identidad().logo_url, primera_url)
        self.assertEqual(Client().get(primera_url).status_code, 404)
        self.assertEqual(Client().get("/media/fotografias/privada.jpg").status_code, 404)
        self.assertEqual(Client().get("/identidad/logotipo/../../.env").status_code, 404)
        with self.assertRaises(ValidationError):
            self.subir(revision_revisada=revision_anterior)
        with segundo.logotipo.open("rb") as archivo:
            self.assertEqual(Image.open(archivo).format, "JPEG")
        self.secretaria.debe_cambiar_password = True
        self.secretaria.save(update_fields=["debe_cambiar_password"])
        self.client.force_login(self.secretaria)
        imagen_publica = self.client.get(obtener_identidad().logo_url)
        self.assertEqual(imagen_publica.status_code, 200)
        imagen_publica.close()
        self.assertRedirects(
            self.client.get(reverse("core:dashboard")), reverse("usuarios:cambiar_password"),
            fetch_redirect_response=False,
        )

    def test_rechazo_de_archivos_y_limites_conserva_identidad_anterior(self):
        self.subir()
        anterior = ConfiguracionInstitucional.objects.values().get(pk=1)
        archivos = set(str(archivo.relative_to(self.media.name)) for archivo in self.archivos_media())
        valido = logo_prueba().read()
        casos = (
            SimpleUploadedFile("script.svg", b"<svg onload='alert(1)'/>", content_type="image/svg+xml"),
            SimpleUploadedFile("falsa.png", b"<html>archivo ajeno</html>", content_type="image/png"),
            SimpleUploadedFile("programa.exe", valido, content_type="image/png"),
            SimpleUploadedFile("falsa.jpg", valido, content_type="image/jpeg"),
            SimpleUploadedFile("excesiva.png", valido + b"x" * (2 * 1024 * 1024), content_type="image/png"),
            logo_prueba(dimensiones=(4097, 1)),
            logo_prueba(dimensiones=(3000, 3000)),
        )
        for archivo in casos:
            with self.subTest(archivo=archivo.name), self.assertRaises(ValidationError):
                self.subir(archivo)
            self.assertEqual(ConfiguracionInstitucional.objects.values().get(pk=1), anterior)
            self.assertEqual(
                set(str(archivo.relative_to(self.media.name)) for archivo in self.archivos_media()), archivos,
            )
        with self.assertRaises(ValidationError):
            self.subir(confirmar=False)
        actualizar_query = models.QuerySet.update

        def fallar_despues_de_guardar_archivo(query, **cambios):
            if query.model is ConfiguracionInstitucional and "revision" in cambios:
                self.assertEqual(len(self.archivos_media()), len(archivos) + 1)
                raise RuntimeError("Fallo ficticio posterior a la escritura del archivo")
            return actualizar_query(query, **cambios)

        with patch.object(models.QuerySet, "update", new=fallar_despues_de_guardar_archivo):
            with self.assertRaises(RuntimeError):
                self.subir()
        self.assertEqual(ConfiguracionInstitucional.objects.values().get(pk=1), anterior)
        self.assertEqual(
            set(str(archivo.relative_to(self.media.name)) for archivo in self.archivos_media()), archivos,
        )

    def test_autorizacion_real_csrf_admin_y_permiso_minimo(self):
        url = reverse("core:configuracion_institucional")
        permiso = Permission.objects.get(codename="configurar_identidad_institucional")
        for actor in (self.coordinacion, self.secretaria, self.docente, self.staff, self.tecnico):
            with self.subTest(actor=actor.pk):
                actor.user_permissions.add(permiso)
                self.client.force_login(actor)
                self.assertEqual(self.client.get(url).status_code, 403)
                with self.assertRaises(PermissionDenied):
                    self.subir(actor=actor)
        self.client.force_login(self.direccion)
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        estricto = Client(enforce_csrf_checks=True)
        estricto.force_login(self.direccion)
        self.assertEqual(estricto.post(url, {
            "logotipo": logo_prueba(), "confirmar": "on",
            "revision_revisada": str(ConfiguracionInstitucional.objects.get(pk=1).revision),
        }).status_code, 403)
        respuesta = self.client.post(url, {
            "logotipo": logo_prueba(), "confirmar": "on",
            "revision_revisada": str(ConfiguracionInstitucional.objects.get(pk=1).revision),
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.direccion.user_permissions.count(), 0)
        self.assertFalse(self.direccion.is_staff)
        self.assertFalse(self.direccion.has_perm("usuarios.registrar_cobro_inscripcion"))
        administrador = admin.site._registry[ConfiguracionInstitucional]
        request = RequestFactory().get("/admin/")
        request.user = self.direccion
        self.assertFalse(administrador.has_change_permission(request))
        request.user = self.tecnico
        self.assertTrue(administrador.has_change_permission(request))
        self.assertFalse(administrador.has_add_permission(request))
        self.assertFalse(administrador.has_delete_permission(request))
        self.client.force_login(self.tecnico)
        url_tecnica = reverse("admin:core_configuracioninstitucional_change", args=[1])
        self.assertEqual(self.client.get(url_tecnica).status_code, 200)
        self.assertEqual(self.client.post(url_tecnica, {
            "logotipo": logo_prueba(), "confirmar": "on",
            "revision_revisada": str(ConfiguracionInstitucional.objects.get(pk=1).revision),
        }).status_code, 302)
        self.assertEqual(ConfiguracionInstitucional.objects.get(pk=1).actualizado_por_id, self.tecnico.pk)
        self.direccion.groups.get().permissions.remove(permiso)
        with self.assertRaises(PermissionDenied):
            self.subir()

    def test_identidad_global_y_encabezados_no_alteran_evidencia_financiera(self):
        for tipo in ("INSCRIPCION", "MENSUALIDAD"):
            habilitar_caja_personal(
                actor=self.direccion, objetivo_pk=self.secretaria.pk,
                habilitada=True, tipo_cobro=tipo, permitir_anulaciones=True,
            )
        jornada, _ = abrir_caja(
            actor=self.secretaria, fondo_inicial="0.00", token_operacion=uuid.uuid4(), confirmado=True,
        )
        registro = self.registrar()
        pago, _ = confirmar_pago(
            actor=self.secretaria, inscripcion=registro, monto="250.00",
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        cuenta = Mensualidad.objects.get(inscripcion=registro, mes=1)
        mensual, _ = confirmar_pago_mensualidad(
            actor=self.secretaria, mensualidad=cuenta, monto="140.00",
            token_operacion=uuid.uuid4(), confirmado=True,
        )
        solicitud, _ = crear_solicitud_anulacion(
            actor=self.secretaria, pago=mensual, motivo="Error ficticio auditado", token_operacion=uuid.uuid4(),
        )
        aprobar_anulacion(actor=self.direccion, solicitud=solicitud, observaciones="Revisado")
        reversion, _ = ejecutar_anulacion(
            actor=self.secretaria, solicitud=solicitud, token_operacion=uuid.uuid4(), confirmado=True,
        )
        modelos = (Inscripcion, PagoInscripcion, PagoMensualidad, ReversionPago, MovimientoCaja, JornadaCaja, ArqueoCaja)
        antes = {modelo._meta.label: list(modelo.objects.order_by("pk").values()) for modelo in modelos}
        rutas = (
            (reverse("pagos:comprobante", args=[pago.identificador]), pago.referencia, "Q250.00"),
            (reverse("pagos:mensualidad_comprobante", args=[mensual.identificador]), mensual.referencia, "Q140.00"),
            (reverse("pagos:anulacion_constancia", args=[reversion.identificador]), reversion.referencia, "Q140.00"),
            (reverse("pagos:caja_reporte", args=[jornada.pk]), "Caja", "250.00"),
        )
        self.client.force_login(self.direccion)
        for tiene_logo in (False, True):
            if tiene_logo:
                self.subir()
            identidad = obtener_identidad()
            for ruta, referencia, importe in rutas:
                with self.subTest(logo=tiene_logo, ruta=ruta):
                    respuesta = self.client.get(ruta)
                    self.assertEqual(respuesta.status_code, 200)
                    self.assertContains(respuesta, referencia)
                    self.assertContains(respuesta, importe)
                    self.assertContains(respuesta, identidad.nombre)
                    self.assertTemplateUsed(respuesta, "includes/encabezado_institucional.html")
                    if "comprobante" in ruta:
                        self.assertNotContains(respuesta, "factura fiscal")
                    else:
                        self.assertContains(respuesta, "factura fiscal")
                    if tiene_logo:
                        self.assertContains(respuesta, identidad.logo_url)
                    else:
                        self.assertNotContains(respuesta, "/identidad/logotipo/")
            publico = Client().get(reverse("usuarios:login"))
            menu = self.client.get(reverse("core:dashboard"))
            for respuesta in (publico, menu):
                self.assertContains(respuesta, identidad.nombre)
                if tiene_logo:
                    self.assertContains(respuesta, identidad.logo_url)
                else:
                    self.assertNotContains(respuesta, "/identidad/logotipo/")
        self.assertEqual(
            {modelo._meta.label: list(modelo.objects.order_by("pk").values()) for modelo in modelos}, antes,
        )
