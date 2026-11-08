"""Seis escenarios de experiencia de registro sobre bases y medios aislados."""
import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado
from apps.pagos.caja_models import JornadaCaja, MovimientoCaja
from apps.pagos.caja_services import abrir_caja, iniciar_arqueo_cierre
from apps.pagos.models import PagoInscripcion
from apps.usuarios.personal_services import habilitar_caja_personal
from .models import Inscripcion
from apps.pagos.testing_historico import preinscripcion_historica as registrar_preinscripcion
from .test_http import RegistroHTTPBase, imagen_ficticia


class MejorasInscripcionTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for atributo, rol in (("direccion", DIRECTION), ("caja", SECRETARIAT)):
            actor = get_user_model().objects.create_user(username="ux_ficticio_" + atributo)
            actor.groups.add(Group.objects.get(name=rol)); setattr(cls, atributo, actor)
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.caja.pk, habilitada=True)

    def abrir(self):
        return abrir_caja(actor=self.caja, fondo_inicial="0.00", confirmado=True, token_operacion=uuid.uuid4())[0]

    def buscar(self, datos, q="Persona", **extra):
        return self.client.get(reverse("inscripciones:buscar_encargados"), {"q": q, "token_registro": datos["token_registro"], **extra})

    def test_advertencia_inicial_distingue_estados_y_apertura_autorizada(self):
        url = reverse("inscripciones:nueva")
        self.client.force_login(self.caja)
        r = self.client.get(url)
        self.assertContains(r, "Caja General cerrada")
        self.assertContains(r, 'target="_blank"')
        self.assertContains(r, reverse("pagos:caja_abrir"))
        self.client.force_login(self.direccion)
        r = self.client.get(url)
        self.assertContains(r, "Caja General cerrada")
        self.assertNotContains(r, reverse("pagos:caja_abrir"))
        jornada = self.abrir()
        self.client.force_login(self.caja)
        self.assertNotContains(self.client.get(url), "Caja General cerrada")
        iniciar_arqueo_cierre(actor=self.caja, jornada=jornada, confirmado=True)
        self.assertContains(self.client.get(url), "Caja General en arqueo")
        self.assertNotContains(self.client.get(url), reverse("pagos:caja_abrir"))

    def test_preinscripcion_sin_caja_y_documentacion_pendiente(self):
        self.client.force_login(self.caja)
        registro = self.registrar(nombres="Sin efectivo ficticio")
        self.assertEqual(registro.estado, "PREINSCRITO")
        self.assertFalse(registro.estudiante.fotografia)
        self.assertTrue(hasattr(registro, "lista_documental"))
        self.assertFalse(JornadaCaja.objects.exists())
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_caja_cambia_durante_formulario_y_abono_sin_efectos_parciales(self):
        self.client.force_login(self.caja)
        previo = self.registrar(nombres="Previa ficticia")
        jornada = self.abrir()
        datos = self.obtener_datos(nombres="Conservada ficticia", accion_registro="PAGO", modalidad_pago="TOTAL", confirmar_cobro="on")
        abono = reverse("pagos:registrar_abono", args=[previo.pk])
        respuesta = self.client.get(abono)
        post = {"token_operacion": respuesta.context["form"]["token_operacion"].value(), "monto": "20.00", "confirmar_cobro": "on", "observaciones": "Conservar comentario"}
        iniciar_arqueo_cierre(actor=self.caja, jornada=jornada, confirmado=True)
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Conservada ficticia")
        self.assertContains(respuesta, "Caja General en arqueo")
        self.assertTrue(respuesta.context["form"].non_field_errors())
        self.assertEqual(self.client.post(abono, post).status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 1)
        self.assertEqual(Estudiante.objects.count(), 1)
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())
        datos["accion_registro"] = "PREINSCRIPCION"
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_encargado_reutilizado_sin_editar_y_reenvio_idempotente(self):
        self.abrir()
        self.client.force_login(self.caja)
        anterior = self.registrar(nombres="Hermana ficticia")
        contacto = Encargado.objects.values().get()
        datos = self.obtener_datos(nombres="Hermano ficticio", parentesco="OTRO", especificacion_parentesco="Tutor")
        with CaptureQueriesContext(connection) as queries:
            response = self.buscar(datos)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(any(q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for q in queries))
        seleccion = response.json()["resultados"][0]
        datos["encargado_seleccion"] = seleccion["seleccion"]
        for name in ("nombres", "apellidos", "telefono", "telefono_alternativo"):
            datos["encargado_"+name] = seleccion[name]
        self.assertEqual(self.post_integrado(datos).status_code, 200)
        self.assertEqual(self.post_integrado(datos).status_code, 302)
        self.assertEqual(Encargado.objects.count(), 1)
        self.assertEqual(Encargado.objects.values().get(), contacto)
        self.assertEqual(EstudianteEncargado.objects.count(), 2)
        self.assertEqual(set(EstudianteEncargado.objects.values_list("parentesco", flat=True)), {"MADRE", "OTRO"})
        self.assertEqual(Inscripcion.objects.last().registrado_por_id, self.caja.pk)
        anterior.refresh_from_db(); self.assertEqual(anterior.estado, "PREINSCRITO")

    def test_busqueda_y_asociacion_protegidas_limitadas_y_sin_sobrescritura(self):
        self.client.force_login(self.caja)
        self.registrar()
        datos = self.obtener_datos(nombres="Intento ficticio")
        seleccionado = self.buscar(datos).json()["resultados"][0]["seleccion"]
        url = reverse("inscripciones:buscar_encargados")
        self.assertEqual(Client().get(url).status_code, 302)
        for actor in (self.ordinario, self.lector, self.escritor, self.tecnico):
            cliente = Client(); cliente.force_login(actor)
            self.assertEqual(cliente.get(url).status_code, 403)
        self.assertEqual(self.buscar(datos, q="Pe").status_code, 400)
        self.assertEqual(self.buscar(datos, page="bad").status_code, 400)
        self.assertEqual(self.client.post(url, datos).status_code, 405)
        self.assertEqual(self.buscar(datos, campo="telefono").status_code, 400)
        for firma in ("1", seleccionado + "manipulado"):
            datos["encargado_seleccion"] = firma
            self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 200)
        datos["encargado_seleccion"] = seleccionado
        datos["encargado_telefono"] = "55559999"
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertContains(respuesta, "datos del encargado seleccionado son compartidos")
        with self.assertRaises(ValidationError):
            registrar_preinscripcion(actor=self.caja, datos={**datos, "oferta": self.oferta}, token_registro=datos["token_registro"])
        datos["encargado_telefono"] = "55551234"
        from .encargados import seleccion_encargado
        with patch("django.core.signing.TimestampSigner.timestamp", return_value="1"):
            datos["encargado_seleccion"] = seleccion_encargado(self.caja, Encargado.objects.get(), datos["token_registro"])
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 200)
        otro = self.obtener_datos(nombres="Otra solicitud ficticia", encargado_seleccion=seleccionado)
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), otro).status_code, 200)
        self.assertEqual(Estudiante.objects.count(), 1)
        self.assertEqual(Encargado.objects.get().telefono, "55551234")
        # Los resultados están limitados; no envían expedientes ni direcciones.
        for n in range(11):
            contacto = Encargado.objects.create(nombres="Persona paginada", apellidos=str(n), telefono="55551234")
            EstudianteEncargado.objects.create(estudiante=Estudiante.objects.get(), encargado=contacto, parentesco="PADRE")
        respuesta = self.buscar(datos)
        self.assertEqual(len(respuesta.json()["resultados"]), 10)
        self.assertTrue(respuesta.json()["siguiente"])
        self.assertEqual(len(self.buscar(datos, page=2).json()["resultados"]), 2)
        self.assertNotContains(respuesta, "direccion")
        self.assertNotContains(respuesta, "numero_expediente")

    def test_fotografia_capturada_valida_privada_y_pago_con_caja_abierta(self):
        self.client.force_login(self.caja)
        self.abrir()
        datos = self.obtener_datos(nombres="Foto ficticia", accion_registro="PAGO", modalidad_pago="TOTAL", confirmar_cobro="on")
        datos["fotografia"] = SimpleUploadedFile("captura.jpg", b"no-es-imagen", content_type="image/jpeg")
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Estudiante.objects.exists())
        self.assertEqual(self.archivos_media(), [])
        datos["fotografia"] = imagen_ficticia("captura.jpg")
        respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 200)
        registro = Inscripcion.objects.get()
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(PagoInscripcion.objects.count(), 1)
        self.assertEqual(MovimientoCaja.objects.count(), 1)
        self.assertNotIn("captura", registro.estudiante.fotografia.name)
        self.assertEqual(len(self.archivos_media()), 1)
        url = reverse("estudiantes:foto", args=[registro.estudiante.numero_expediente])
        self.assertEqual(Client().get(url).status_code, 302)
        foto = self.client.get(url)
        self.assertEqual(foto.status_code, 200)
        foto.close()
        datos["fotografia"] = imagen_ficticia("captura.jpg")
        self.assertEqual(self.post_integrado(datos).status_code, 302)
        self.assertEqual(PagoInscripcion.objects.count(), 1)
        self.assertEqual(len(self.archivos_media()), 1)
