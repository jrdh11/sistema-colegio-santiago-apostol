"""Cuatro escenarios de captura unificada sin alterar identidades compartidas."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.estudiantes.models import Encargado, EstudianteEncargado
from apps.correcciones.services import crear_solicitud, aprobar_solicitud
from .models import Inscripcion
from .test_http import RegistroHTTPBase


class FormularioSimplificadoTests(RegistroHTTPBase):
    nombre = "María del Carmen de la Cruz García de León"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.registrador.groups.add(Group.objects.get(name=SECRETARIAT))

    def setUp(self):
        super().setUp()
        from apps.usuarios.personal_services import habilitar_caja_personal
        from apps.pagos.testing import asegurar_jornada_pruebas
        autoridad=get_user_model().objects.create_user(username='simplificado_direccion_caja')
        autoridad.groups.add(Group.objects.get(name=DIRECTION))
        self.registrador.user_permissions.clear()
        habilitar_caja_personal(actor=autoridad,objetivo_pk=self.registrador.pk,habilitada=True)
        asegurar_jornada_pruebas(actor=self.registrador)

    def nuevo(self, **cambios):
        datos = self.obtener_datos(**cambios)
        datos.update(encargado_nombres="María del Carmen", encargado_primer_apellido="de la Cruz",
                     encargado_segundo_apellido="García de León")
        datos.update(cambios)
        return datos

    def guardar(self, datos):
        respuesta = self.post_integrado(datos)
        self.assertIn(respuesta.status_code, (200, 302))
        self.assertTrue(Inscripcion.objects.exists(), respuesta.content[:200])
        return Inscripcion.objects.latest("pk")

    def buscar(self, datos, nombre=None):
        return self.client.get(reverse("inscripciones:buscar_encargados"), {
            "q": nombre or self.nombre, "token_registro": datos["token_registro"],
        })

    def seleccionar(self, datos, contacto):
        datos.update(encargado_seleccion=contacto["seleccion"],
                     encargado_nombre_completo=contacto["nombre_completo"],
                     encargado_nombres=contacto["nombres"] or contacto["nombre_completo"],
                     encargado_primer_apellido=contacto["primer_apellido"],
                     encargado_segundo_apellido=contacto["segundo_apellido"],
                     encargado_telefono=contacto["telefono"],
                     encargado_telefono_alternativo=contacto["telefono_alternativo"])

    def test_telefono_visible_opcional_persistente_y_validado(self):
        respuesta = self.client.get(reverse("inscripciones:nueva"))
        self.assertContains(respuesta, 'name="telefono_propio"')
        self.assertNotContains(respuesta, 'name="posee_telefono_propio"')
        self.assertNotContains(respuesta, "data-phone-field")
        self.assertFalse(respuesta.context["form"].fields["telefono_propio"].required)
        primero = self.guardar(self.nuevo())
        self.assertEqual(primero.estudiante.telefono_propio, "")
        self.assertFalse(primero.estudiante.posee_telefono_propio)
        datos = self.nuevo(nombres="Otro estudiante", telefono_propio="51234567", sexo="")
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertContains(respuesta, 'value="51234567"')
        datos["sexo"] = "MUJER"
        segundo = self.guardar(datos)
        self.assertEqual(segundo.estudiante.telefono_propio, "51234567")
        self.assertTrue(segundo.estudiante.posee_telefono_propio)
        datos = self.nuevo(nombres="Número inválido", telefono_propio="123")
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertIn("telefono_propio", respuesta.context["form"].errors)
        self.assertEqual(Inscripcion.objects.count(), 2)

    def test_nombre_compuesto_manual_sin_divisiones_y_correccion_auditada(self):
        datos = self.nuevo()
        registro = self.guardar(datos)  # POST manual; no requiere JavaScript.
        encargado = registro.estudiante.encargado_principal.encargado
        self.assertEqual(encargado.nombre_completo, self.nombre)
        self.assertEqual((encargado.nombres, encargado.primer_apellido), ("María del Carmen", "de la Cruz"))
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertFalse(registro.estudiante.fotografia)
        self.assertContains(self.client.get(reverse("inscripciones:ficha", args=[registro.pk])), self.nombre)
        direccion = get_user_model().objects.create_user(username="direccion_simplificacion")
        direccion.groups.add(Group.objects.get(name=DIRECTION))
        nueva_identidad = self.nombre + " López"
        solicitud = crear_solicitud(actor=self.registrador, inscripcion=registro,
                                   propuestas={"encargado.nombre_completo": nueva_identidad}, motivo="Corrección nominal de prueba")
        aprobar_solicitud(actor=direccion, solicitud=solicitud)
        encargado.refresh_from_db()
        self.assertEqual(encargado.nombre_completo, nueva_identidad)
        self.assertEqual(solicitud.valores_anteriores["encargado.nombre_completo"], self.nombre)
        with self.assertRaises(ValidationError):
            encargado.nombre_completo = "Cambio directo"; encargado.save()
        datos = self.nuevo(nombres="Nombre ausente", encargado_nombres="")
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertIn("encargado_nombres", respuesta.context["form"].errors)

    def test_busqueda_integrada_homonimos_y_encargado_compartido(self):
        primero = self.guardar(self.nuevo())
        self.guardar(self.nuevo(nombres="Otro expediente", encargado_telefono="55556666"))
        originales = list(Encargado.objects.order_by("pk").values())
        datos = self.nuevo(nombres="Hermano", parentesco="PADRE")
        respuesta = self.buscar(datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("no-store", respuesta["Cache-Control"])
        resultados = respuesta.json()["resultados"]
        self.assertEqual(len(resultados), 2)
        self.assertEqual(len({x["referencia"] for x in resultados}), 2)
        self.seleccionar(datos, next(x for x in resultados if x["telefono"] == "55551234"))
        segundo = self.guardar(datos)
        self.assertEqual(primero.estudiante.encargado_principal.encargado_id,
                         segundo.estudiante.encargado_principal.encargado_id)
        self.assertEqual(originales, list(Encargado.objects.order_by("pk").values()))
        self.assertEqual(EstudianteEncargado.objects.count(), 3)
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 302)
        with self.assertRaises(ValidationError):
            crear_solicitud(actor=self.registrador, inscripcion=primero,
                           propuestas={"encargado.nombre_completo": "No sobrescribir compartido"}, motivo="Prueba de contacto compartido")
        html = self.client.get(reverse("inscripciones:nueva"))
        self.assertContains(html, "Nombres del encargado")
        self.assertNotContains(html, 'id="guardian-query"')
        self.assertContains(html, 'name="encargado_nombres"')
        self.assertContains(html, 'aria-label="Ir arriba"')

    def test_identidad_seleccion_invalida_y_relaciones_conservadas(self):
        previo = self.registrar()  # Entrada anterior: conserva nombres y apellidos originales.
        encargado = previo.estudiante.encargado_principal.encargado
        self.assertEqual(encargado.nombre_completo, f"{encargado.nombres} {encargado.apellidos}")
        originales = list(Encargado.objects.values())
        relaciones = list(EstudianteEncargado.objects.values())
        datos = self.nuevo(nombres="Intento de asociación")
        self.seleccionar(datos, self.buscar(datos, "Persona").json()["resultados"][0])
        datos["encargado_nombres"] = "Identidad distinta"
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertIn("encargado_seleccion", respuesta.context["form"].errors)
        self.assertEqual(originales, list(Encargado.objects.values()))
        self.assertEqual(relaciones, list(EstudianteEncargado.objects.values()))
        datos["encargado_seleccion"] = str(encargado.pk)
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos).status_code, 200)
        cliente = Client(); cliente.force_login(self.lector)
        self.assertEqual(cliente.get(reverse("inscripciones:buscar_encargados")).status_code, 403)
        # Al invalidar explícitamente la selección puede registrar otra identidad.
        datos["encargado_seleccion"] = ""
        nuevo = self.guardar(datos)
        self.assertNotEqual(nuevo.estudiante.encargado_principal.encargado_id, encargado.pk)
        self.assertEqual(Encargado.objects.values().get(pk=encargado.pk), originales[0])
