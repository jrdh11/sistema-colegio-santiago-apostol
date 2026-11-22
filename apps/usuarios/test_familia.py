"""Cuentas familiares y acceso aislado, con expedientes y efectivo ficticios."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.test import Client
from django.urls import reverse

from apps.core.role_catalog import DIRECTION, SECRETARIAT, TEACHER
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.inscripciones.models import Inscripcion
from apps.estudiantes.models import EstudianteEncargado
from apps.pagos.caja_models import MovimientoCaja
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal

from .familia_services import base_usuario, vincular_docente_encargado
from .models import CuentaEncargado, CuentaEstudiante, ReasignacionCuentaEncargado


class CuentasFamiliaresTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.direccion = get_user_model().objects.create_user(username="direccion_pre02")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.registrador.groups.add(Group.objects.get(name=SECRETARIAT))
        cls.registrador.user_permissions.clear()
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.registrador.pk, habilitada=True)

    def setUp(self):
        super().setUp()
        asegurar_jornada_pruebas(actor=self.registrador)

    def _inscribir(self, **cambios):
        datos = self.obtener_datos(**cambios)
        respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(Inscripcion.objects.exists(), respuesta.content[:180])
        return datos, respuesta, Inscripcion.objects.latest("pk")

    def test_usuario_normalizado_colisiones_y_entrega_unica(self):
        self.assertEqual(base_usuario("José Ricardo", "De León"), "jdeleon")
        get_user_model().objects.create_user(username="epruebahttp")
        datos, respuesta, registro = self._inscribir()
        estudiante = CuentaEstudiante.objects.get(estudiante=registro.estudiante)
        encargado = CuentaEncargado.objects.get(encargado=registro.estudiante.encargado_principal.encargado)
        self.assertEqual(estudiante.usuario.username, "epruebahttp1")
        self.assertEqual(encargado.usuario.username, "pencargadahttp")
        self.assertTrue(estudiante.usuario.debe_cambiar_password)
        self.assertTrue(encargado.usuario.debe_cambiar_password)
        clave = respuesta.context["credenciales"]["estudiante"]["clave"]
        clave_encargado = respuesta.context["credenciales"]["encargado"]["clave"]
        self.assertEqual(len(clave), 8)
        self.assertEqual(len(clave_encargado), 8)
        self.assertNotEqual(clave, clave_encargado)
        self.assertTrue(estudiante.usuario.check_password(clave))
        self.assertTrue(encargado.usuario.check_password(clave_encargado))
        html = respuesta.content.decode()
        self.assertEqual(html.count(clave), 1)
        self.assertIn(clave, html.split('aria-label="Copia Colegio"')[0])
        self.assertIn(clave_encargado, html.split('aria-label="Copia Colegio"')[0])
        self.assertNotIn(clave, html.split('aria-label="Copia Colegio"')[1])
        self.assertNotIn(clave_encargado, html.split('aria-label="Copia Colegio"')[1])
        self.assertNotIn(clave.encode(), self.client.get(reverse("pagos:recepcion_integrada", args=[registro.pagos_inscripcion.first().identificador])).content)
        segundo = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(segundo.status_code, 302)
        self.assertNotIn(clave.encode(), segundo.content)
        self.assertEqual(MovimientoCaja.objects.count(), 1)

    def test_estudiante_y_encargado_solo_ven_identidades_vinculadas(self):
        _, respuesta, registro = self._inscribir()
        perfiles = (CuentaEstudiante.objects.get(estudiante=registro.estudiante).usuario,
                   CuentaEncargado.objects.get(encargado=registro.estudiante.encargado_principal.encargado).usuario)
        for usuario in perfiles:
            cliente = Client()
            cliente.force_login(usuario)
            self.assertEqual(cliente.get(reverse("core:dashboard")).status_code, 302)
            usuario.debe_cambiar_password = False
            usuario.save(update_fields=["debe_cambiar_password"])
            self.assertEqual(cliente.get(reverse("core:dashboard")).status_code, 200)
            self.assertEqual(cliente.get(reverse("usuarios:detalle_familiar", args=[registro.estudiante.numero_expediente])).status_code, 200)
            self.assertEqual(cliente.get(reverse("inscripciones:ficha", args=[registro.pk])).status_code, 403)
        import uuid
        self.assertEqual(cliente.get(reverse("usuarios:detalle_familiar", args=[uuid.uuid4()])).status_code, 403)

    def test_portal_familiar_y_estudiante_directo_con_matricula_vigente(self):
        _, _, primera = self._inscribir(nombres="Primera alumna ficticia")
        _, _, segunda = self._inscribir(nombres="Segundo alumno ficticio",
                                      encargado_nombres="Otro responsable", encargado_telefono="55556677")
        _, _, ajeno = self._inscribir(nombres="Alumno ajeno ficticio",
                                    encargado_nombres="Tercer responsable", encargado_telefono="55558899")
        encargado = primera.estudiante.encargado_principal.encargado
        EstudianteEncargado.objects.create(estudiante=segunda.estudiante, encargado=encargado, parentesco="TIO")
        padre = CuentaEncargado.objects.get(encargado=encargado).usuario
        alumno = CuentaEstudiante.objects.get(estudiante=primera.estudiante).usuario
        for usuario in (padre, alumno):
            usuario.debe_cambiar_password = False
            usuario.save(update_fields=["debe_cambiar_password"])
        self.client.force_login(padre)
        panel = self.client.get(reverse("core:dashboard"))
        self.assertTemplateUsed(panel, "usuarios/panel_familiar.html")
        self.assertContains(panel, primera.estudiante.nombre_completo)
        self.assertContains(panel, segunda.estudiante.nombre_completo)
        self.assertNotContains(panel, ajeno.estudiante.nombre_completo)
        self.assertContains(panel, "Ver información", count=2)
        self.assertContains(panel, primera.oferta.grado.nombre)
        self.assertContains(panel, "2027")
        detalle = self.client.get(reverse("usuarios:detalle_familiar", args=[segunda.estudiante.numero_expediente]))
        self.assertContains(detalle, segunda.estudiante.nombre_completo)
        self.assertContains(detalle, "Volver a mis estudiantes")
        self.assertEqual(self.client.get(reverse("usuarios:detalle_familiar", args=[ajeno.estudiante.numero_expediente])).status_code, 403)
        self.client.force_login(alumno)
        inicio = self.client.get(reverse("core:dashboard"))
        self.assertTemplateUsed(inicio, "usuarios/expediente_familiar.html")
        self.assertContains(inicio, primera.estudiante.nombre_completo)
        self.assertContains(inicio, primera.oferta.nivel.nombre)
        self.assertContains(inicio, primera.oferta.jornada.nombre)
        self.assertContains(inicio, "Estado de inscripción")
        self.assertNotContains(inicio, "Ver expediente")
        self.assertNotContains(inicio, "Expedientes vinculados")
        self.assertNotContains(inicio, segunda.estudiante.nombre_completo)
        self.assertEqual(self.client.get(reverse("usuarios:detalle_familiar", args=[segunda.estudiante.numero_expediente])).status_code, 403)

    def test_portal_no_presenta_matriculas_sin_vigencia(self):
        _, _, registro = self._inscribir(nombres="Alumna sin vigencia ficticia")
        historico = self.registrar(nombres="Estudiante histórico ficticio",
                                  encargado_nombres="Responsable histórico")
        encargado = registro.estudiante.encargado_principal.encargado
        EstudianteEncargado.objects.create(estudiante=historico.estudiante, encargado=encargado, parentesco="TIO")
        padre = CuentaEncargado.objects.get(encargado=encargado).usuario
        padre.debe_cambiar_password = False
        padre.save(update_fields=["debe_cambiar_password"])
        self.client.force_login(padre)
        panel = self.client.get(reverse("core:dashboard"))
        self.assertContains(panel, historico.estudiante.nombre_completo)
        self.assertContains(panel, "No se encontró una inscripción activa para este ciclo escolar")
        alumno = CuentaEstudiante.objects.get(estudiante=registro.estudiante).usuario
        alumno.debe_cambiar_password = False
        alumno.save(update_fields=["debe_cambiar_password"])
        self.client.force_login(alumno)
        for estado in (Inscripcion.Estado.ANULADO, Inscripcion.Estado.RETIRADO):
            models.QuerySet(model=Inscripcion).filter(pk=registro.pk).update(estado=estado)
            respuesta = self.client.get(reverse("core:dashboard"))
            self.assertContains(respuesta, "No se encontró una inscripción activa para este ciclo escolar")
            self.assertNotContains(respuesta, "Estado de inscripción")
            self.assertNotContains(respuesta, registro.oferta.grado.nombre)

    def test_docente_vinculado_cambia_contexto_sin_privilegios_nuevos(self):
        _, _, registro = self._inscribir()
        docente = get_user_model().objects.create_user(username="docente_encargado_pre02")
        docente.groups.add(Group.objects.get(name=TEACHER))
        with self.assertRaises(PermissionDenied):
            vincular_docente_encargado(actor=self.registrador,
                encargado=registro.estudiante.encargado_principal.encargado, docente=docente)
        encargado = registro.estudiante.encargado_principal.encargado
        anterior = CuentaEncargado.objects.get(encargado=encargado).usuario
        vincular_docente_encargado(actor=self.direccion, encargado=encargado, docente=docente)
        anterior.refresh_from_db()
        self.assertFalse(anterior.is_active)
        self.assertFalse(anterior.has_usable_password())
        self.assertEqual(ReasignacionCuentaEncargado.objects.count(), 1)
        cliente = Client(enforce_csrf_checks=True); cliente.force_login(docente)
        self.assertEqual(cliente.get(reverse("core:dashboard")).status_code, 200)
        self.assertEqual(cliente.get(reverse("usuarios:detalle_familiar", args=[registro.estudiante.numero_expediente])).status_code, 403)
        self.assertEqual(cliente.post(reverse("usuarios:cambiar_contexto"), {"contexto": "FAMILIA"}).status_code, 403)
        csrf = cliente.cookies["csrftoken"].value
        self.assertEqual(cliente.post(reverse("usuarios:cambiar_contexto"), {"contexto": "FAMILIA", "csrfmiddlewaretoken": csrf}).status_code, 302)
        self.assertEqual(cliente.get(reverse("usuarios:detalle_familiar", args=[registro.estudiante.numero_expediente])).status_code, 200)
        self.assertEqual(cliente.get(reverse("inscripciones:ficha", args=[registro.pk])).status_code, 403)
        self.assertEqual(cliente.post(reverse("usuarios:cambiar_contexto"), {"contexto": "DOCENTE", "csrfmiddlewaretoken": csrf}).status_code, 302)

    def test_sire_no_crea_usuarios_y_fallo_no_deja_cuentas(self):
        datos = self.obtener_datos(encargado_primer_apellido="")
        respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Inscripcion.objects.exists())
        self.assertFalse(CuentaEstudiante.objects.exists())
        self.assertFalse(CuentaEncargado.objects.exists())

    def test_fallo_al_crear_segunda_cuenta_revierte_el_cobro(self):
        from unittest.mock import patch
        from apps.pagos.models import PagoInscripcion
        datos = self.obtener_datos()
        with patch("apps.usuarios.familia_services.CuentaEncargado.objects.create",
                   side_effect=ValidationError("Fallo de prueba")):
            respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Inscripcion.objects.exists())
        self.assertFalse(PagoInscripcion.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())
        self.assertFalse(CuentaEstudiante.objects.exists())

    def test_nombre_historico_requiere_confirmacion_autorizada(self):
        from .familia_services import confirmar_nombre_historico
        from apps.estudiantes.models import Encargado
        encargado = Encargado.objects.create(nombre_completo="María de la Cruz Pérez", telefono="55556666")
        with self.assertRaises(PermissionDenied):
            confirmar_nombre_historico(actor=self.registrador, encargado=encargado,
                nombres="María", primer_apellido="de la Cruz", segundo_apellido="Pérez")
        confirmar_nombre_historico(actor=self.direccion, encargado=encargado,
            nombres="María", primer_apellido="de la Cruz", segundo_apellido="Pérez")
        encargado.refresh_from_db()
        self.assertEqual(encargado.nombre_completo, "María de la Cruz Pérez")
        self.assertEqual(encargado.primer_apellido, "de la Cruz")
        self.assertEqual(encargado.confirmaciones_nombre.count(), 1)

    def test_encargado_compartido_reutiliza_cuenta_y_no_reentrega_clave(self):
        _, primera, registro = self._inscribir()
        datos = self.obtener_datos(nombres="Segundo estudiante ficticio")
        consulta = self.client.get(reverse("inscripciones:buscar_encargados"), {
            "q": "Persona", "token_registro": datos["token_registro"]})
        contacto = consulta.json()["resultados"][0]
        datos.update(encargado_seleccion=contacto["seleccion"],
            encargado_nombres=contacto["nombres"], encargado_primer_apellido=contacto["primer_apellido"],
            encargado_segundo_apellido=contacto["segundo_apellido"],
            encargado_nombre_completo=contacto["nombre_completo"],
            encargado_telefono=contacto["telefono"],
            encargado_telefono_alternativo=contacto["telefono_alternativo"])
        segunda = self.post_integrado(datos)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(CuentaEncargado.objects.count(), 1)
        self.assertEqual(CuentaEstudiante.objects.count(), 2)
        self.assertEqual(segunda.context["credenciales"]["encargado"]["clave"], None)
        self.assertEqual(registro.estudiante.encargado_principal.encargado_id,
                         Inscripcion.objects.latest("pk").estudiante.encargado_principal.encargado_id)

    def test_restauracion_autorizada_no_revela_clave_anterior(self):
        _, respuesta, registro = self._inscribir()
        cuenta = CuentaEstudiante.objects.get(estudiante=registro.estudiante).usuario
        anterior = respuesta.context["credenciales"]["estudiante"]["clave"]
        url = reverse("usuarios:restablecer_familiar", args=[cuenta.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        autoridad = Client(); autoridad.force_login(self.direccion)
        self.assertEqual(autoridad.get(url).status_code, 200)
        nueva = autoridad.post(url, {"confirmar": "on"})
        self.assertEqual(nueva.status_code, 200)
        self.assertIn("no-store", nueva["Cache-Control"])
        cuenta.refresh_from_db()
        self.assertFalse(cuenta.check_password(anterior))
        self.assertTrue(cuenta.check_password(nueva.context["clave"]))
        self.assertEqual(len(nueva.context["clave"]), 8)
        self.assertNotIn(anterior.encode(), nueva.content)
        self.assertNotContains(autoridad.get(url), nueva.context["clave"])
