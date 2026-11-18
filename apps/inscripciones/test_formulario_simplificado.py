"""Cuatro escenarios de captura unificada sin alterar identidades compartidas."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.estudiantes.models import Encargado, EstudianteEncargado, FamiliaEncargado, FamiliaEstudiante
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.models import PagoInscripcion
from apps.pagos.recepcion import firmar_tarifas_mostradas
from apps.pagos.recepcion_models import RecepcionInscripcion
from apps.correcciones.services import crear_solicitud, aprobar_solicitud
from apps.usuarios.models import CuentaEncargado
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

    def test_autocompletado_encargado_tiene_campo_oculto_y_familia(self):
        inscripcion = self.guardar(self.nuevo())
        encargado = inscripcion.estudiante.encargado_principal.encargado
        familia = FamiliaEstudiante.objects.get(estudiante=inscripcion.estudiante).familia

        formulario = self.client.get(reverse("inscripciones:nueva"))
        html = formulario.content.decode()
        campos = re.findall(r'<input\b[^>]*\bname="encargado_nombre_completo"[^>]*>', html)
        self.assertEqual(len(campos), 1)
        self.assertIn('type="hidden"', campos[0])
        self.assertContains(formulario, 'data-guardian-results')
        self.assertContains(formulario, 'data-guardian-status')
        self.assertIsNone(formulario.context["form"]["parentesco"].value())

        datos = self.nuevo(nombres="Estudiante distinto")
        contacto = self.buscar(datos).json()["resultados"][0]
        self.assertEqual(contacto["nombre_completo"], encargado.nombre_completo)
        self.assertEqual(contacto["primer_apellido"], encargado.primer_apellido)
        self.assertEqual(contacto["segundo_apellido"], encargado.segundo_apellido)
        self.assertEqual(contacto["telefono"], encargado.telefono)
        self.assertEqual(contacto["telefono_alternativo"], encargado.telefono_alternativo)
        self.assertEqual(contacto["familias"][0]["id"], familia.pk)
        self.assertIn(inscripcion.estudiante.nombre_completo, contacto["familias"][0]["nombre"])

    def test_un_envio_entrega_credenciales_y_doble_clic_no_duplica_cobro(self):
        datos = self.nuevo(nombres="Inscripción de un solo envío")
        datos.update(accion_registro="PAGO", confirmar_cobro="on",
                     revision_cobro=firmar_tarifas_mostradas(
                         actor=self.registrador, token=datos["token_registro"]))

        primera = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(primera.status_code, 200)
        self.assertContains(primera, "data-initial-delivery")
        self.assertIn("no-store", primera["Cache-Control"])
        self.assertEqual((Inscripcion.objects.count(), PagoInscripcion.objects.count(),
                          MovimientoCaja.objects.count(), RecepcionInscripcion.objects.count()),
                         (1, 1, 1, 1))
        segundo_clic = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(segundo_clic.status_code, 302)
        self.assertNotIn(b"data-initial-delivery", segundo_clic.content)
        self.assertEqual((Inscripcion.objects.count(), PagoInscripcion.objects.count(),
                          MovimientoCaja.objects.count(), RecepcionInscripcion.objects.count()),
                         (1, 1, 1, 1))

    def test_cui_estudiante_es_opcional_y_no_se_duplica_al_cobrar(self):
        primero = self.guardar(self.nuevo(cui="1234567890123"))
        self.assertEqual(primero.estudiante.cui, "1234567890123")
        pagos = PagoInscripcion.objects.count()
        respuesta = self.client.post(reverse("inscripciones:nueva"),
            self.nuevo(nombres="Otro estudiante", cui="1234567890123"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("cui", respuesta.context["form"].errors)
        self.assertEqual((Inscripcion.objects.count(), PagoInscripcion.objects.count()), (1, pagos))
        invalido = self.client.post(reverse("inscripciones:nueva"),
            self.nuevo(nombres="CUI incompleto", cui="123456789012"))
        self.assertIn("cui", invalido.context["form"].errors)
        self.assertEqual((Inscripcion.objects.count(), PagoInscripcion.objects.count()), (1, pagos))
        sin_cui = self.guardar(self.nuevo(nombres="Tercer estudiante"))
        self.assertIsNone(sin_cui.estudiante.cui)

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
        perfil = CuentaEncargado.objects.get(encargado=encargado)
        cuenta = perfil.usuario
        credenciales = (cuenta.username, cuenta.password, cuenta.email)
        direccion = get_user_model().objects.create_user(username="direccion_simplificacion")
        direccion.groups.add(Group.objects.get(name=DIRECTION))
        nueva_identidad = self.nombre + " López"
        solicitud = crear_solicitud(actor=self.registrador, inscripcion=registro,
                                   propuestas={"encargado.nombre_completo": nueva_identidad}, motivo="Corrección nominal de prueba")
        aprobar_solicitud(actor=direccion, solicitud=solicitud)
        encargado.refresh_from_db()
        cuenta.refresh_from_db()
        self.assertEqual(encargado.nombre_completo, nueva_identidad)
        self.assertEqual(cuenta.get_full_name(), nueva_identidad)
        self.assertEqual((cuenta.username, cuenta.password, cuenta.email), credenciales)
        self.assertEqual(CuentaEncargado.objects.get(pk=perfil.pk).encargado_id, encargado.pk)
        from .convenios import _datos as datos_convenio
        self.assertEqual(datos_convenio(registro)["encargado_nombre"], nueva_identidad)
        self.assertEqual(solicitud.valores_anteriores["encargado.nombre_completo"], self.nombre)
        with self.assertRaises(ValidationError):
            encargado.nombre_completo = "Cambio directo"; encargado.save()
        datos = self.nuevo(nombres="Nombre ausente", encargado_nombres="")
        respuesta = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertIn("encargado_nombres", respuesta.context["form"].errors)

    def test_cui_de_encargado_en_inscripcion_formal_se_rectifica_sin_cambiar_cuenta(self):
        registro = self.guardar(self.nuevo(nombres="Inscripción ficticia con CUI incorrecto"))
        encargado = registro.estudiante.encargado_principal.encargado
        cuenta = CuentaEncargado.objects.get(encargado=encargado)
        usuario_original = cuenta.usuario.username
        nombre_original = cuenta.usuario.get_full_name()
        direccion = get_user_model().objects.create_user(username="direccion_rectificacion_formal_ficticia")
        direccion.groups.add(Group.objects.get(name=DIRECTION))
        solicitud = crear_solicitud(actor=self.registrador, inscripcion=registro,
            propuestas={"encargado.cui": "0000000000003"}, motivo="CUI capturado erróneamente; cotejar identidad")
        aprobada = aprobar_solicitud(actor=direccion, solicitud=solicitud,
            observaciones="Documento de identidad cotejado presencialmente", identidad_verificada=True)
        encargado.refresh_from_db()
        cuenta.refresh_from_db()
        self.assertEqual((aprobada.estado, encargado.cui), ("APROBADA", "0000000000003"))
        self.assertEqual(cuenta.encargado_id, encargado.pk)
        self.assertEqual(cuenta.usuario.username, usuario_original)
        self.assertEqual(cuenta.usuario.get_full_name(), nombre_original)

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
        solicitud = crear_solicitud(actor=self.registrador, inscripcion=primero,
                                   propuestas={"encargado.nombre_completo": "Rectificación compartida ficticia"},
                                   motivo="Prueba de contacto compartido")
        self.assertEqual(solicitud.estado, "PENDIENTE")
        self.assertEqual(originales, list(Encargado.objects.order_by("pk").values()))
        html = self.client.get(reverse("inscripciones:nueva"))
        self.assertContains(html, "Nombres del encargado")
        self.assertNotContains(html, 'id="guardian-query"')
        self.assertContains(html, 'name="encargado_nombres"')
        self.assertContains(html, 'aria-label="Ir arriba"')

    def test_cui_y_familias_de_encargado_compartido_sin_cobros_duplicados(self):
        cui = "1234567890123"
        sin_cui = self.nuevo(nombres="Solicitud incompleta ficticia", encargado_cui="")
        rechazada = self.client.post(reverse("inscripciones:nueva"), sin_cui)
        self.assertIn("encargado_cui", rechazada.context["form"].errors)
        self.assertEqual(rechazada.context["form"].fields["encargado_cui"].label, "CUI del encargado")
        self.assertTrue(rechazada.context["form"].fields["encargado_cui"].required)
        self.assertFalse(Inscripcion.objects.exists())
        primera = self.guardar(self.nuevo(nombres="Primera alumna ficticia", encargado_cui=cui))
        encargado = primera.estudiante.encargado_principal.encargado
        familia = FamiliaEstudiante.objects.get(estudiante=primera.estudiante).familia

        datos = self.nuevo(nombres="Segundo alumno ficticio", encargado_cui="", parentesco="HERMANO")
        encontrado = self.buscar(datos).json()["resultados"][0]
        self.assertTrue(encontrado["cui_registrado"])
        self.assertNotIn("cui", encontrado)
        self.assertNotIn(cui, str(encontrado))
        self.assertEqual(encontrado["familias"][0]["id"], familia.pk)
        self.assertIn(primera.estudiante.nombre_completo, encontrado["familias"][0]["nombre"])
        self.seleccionar(datos, encontrado)
        datos["familia"] = str(familia.pk)
        respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 2)
        segunda = Inscripcion.objects.latest("pk")
        self.assertEqual(FamiliaEstudiante.objects.get(estudiante=segunda.estudiante).familia_id, familia.pk)

        datos_otra = self.nuevo(nombres="Tercera alumna ficticia", encargado_cui="", parentesco="PRIMO")
        self.seleccionar(datos_otra, self.buscar(datos_otra).json()["resultados"][0])
        respuesta = self.post_integrado(datos_otra)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 3)
        tercera = Inscripcion.objects.latest("pk")
        self.assertNotEqual(FamiliaEstudiante.objects.get(estudiante=tercera.estudiante).familia_id, familia.pk)
        self.assertEqual(FamiliaEncargado.objects.filter(encargado=encargado).count(), 2)
        self.assertEqual(Encargado.objects.count(), 1)
        self.assertEqual(Encargado.objects.get(pk=encargado.pk).cui, cui)
        self.assertEqual(MovimientoCaja.objects.count(), 3)
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), datos_otra).status_code, 302)
        self.assertEqual((Inscripcion.objects.count(), MovimientoCaja.objects.count()), (3, 3))

        duplicado = self.nuevo(nombres="Cuarto alumno ficticio", encargado_cui=cui)
        error = self.client.post(reverse("inscripciones:nueva"), duplicado)
        self.assertIn("encargado_cui", error.context["form"].errors)
        self.assertEqual((Encargado.objects.count(), MovimientoCaja.objects.count()), (1, 3))

        # Simula únicamente en la base aislada un contacto histórico sin CUI.
        Encargado.objects.filter(pk=encargado.pk).update(cui=None)
        historico = self.nuevo(nombres="Quinto alumno ficticio", encargado_cui="")
        encontrado = self.buscar(historico).json()["resultados"][0]
        self.assertFalse(encontrado["cui_registrado"])
        self.seleccionar(historico, encontrado)
        rechazada = self.client.post(reverse("inscripciones:nueva"), historico)
        self.assertIn("procedimiento autorizado", str(rechazada.context["form"].errors))
        self.assertEqual((Inscripcion.objects.count(), MovimientoCaja.objects.count()), (3, 3))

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
