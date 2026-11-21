"""Caducidad por inactividad en sesiones ficticias y base aislada."""

import time

from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .middleware import ULTIMA_ACTIVIDAD


class InactividadSesionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(
            username="inactividad_ficticia", password="ClaveSoloParaPrueba2026!",
        )
        cls.administrador = get_user_model().objects.create_superuser(
            username="admin_inactividad_ficticio", password="OtraClaveSoloParaPrueba2026!",
        )

    def iniciar(self, usuario=None, cliente=None):
        cliente = cliente or self.client
        cliente.force_login(usuario or self.usuario)
        respuesta = cliente.get(reverse("core:dashboard"), HTTP_SEC_FETCH_MODE="navigate")
        self.assertEqual(respuesta.status_code, 200)
        return cliente

    def retrasar(self, cliente, segundos):
        sesion = cliente.session
        sesion[ULTIMA_ACTIVIDAD] = time.time() - segundos
        sesion.save()

    def test_vencimiento_impide_get_y_post_antes_de_csrf(self):
        cliente = self.iniciar()
        self.retrasar(cliente, 600)
        respuesta = cliente.post(reverse("usuarios:mi_password"), {}, HTTP_SEC_FETCH_MODE="navigate")
        self.assertRedirects(respuesta, "/login/?sesion=expirada")
        self.assertNotIn(SESSION_KEY, cliente.session)
        self.assertContains(cliente.get("/login/?sesion=expirada"),
            "Tu sesión se cerró por inactividad. Inicia sesión nuevamente para continuar")

        con_csrf = Client(enforce_csrf_checks=True)
        self.iniciar(cliente=con_csrf)
        self.retrasar(con_csrf, 601)
        self.assertEqual(con_csrf.post(reverse("usuarios:actividad"), {}).status_code, 302)
        self.assertNotIn(SESSION_KEY, con_csrf.session)

    def test_actividad_real_renueva_y_peticion_automatica_no(self):
        cliente = self.iniciar()
        self.retrasar(cliente, 590)
        antes = cliente.session[ULTIMA_ACTIVIDAD]
        respuesta = cliente.get(reverse("core:dashboard"), HTTP_SEC_FETCH_MODE="cors")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(cliente.session[ULTIMA_ACTIVIDAD], antes)
        respuesta = cliente.post(reverse("usuarios:actividad"), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(respuesta.status_code, 204)
        self.assertGreater(cliente.session[ULTIMA_ACTIVIDAD], antes)
        self.assertEqual(cliente.get(reverse("core:dashboard"), HTTP_SEC_FETCH_MODE="navigate").status_code, 200)

        con_csrf = Client(enforce_csrf_checks=True)
        self.iniciar(cliente=con_csrf)
        self.assertEqual(con_csrf.post(reverse("usuarios:actividad")).status_code, 403)
        self.assertEqual(con_csrf.post(reverse("usuarios:actividad"),
            HTTP_X_CSRFTOKEN=con_csrf.cookies["csrftoken"].value).status_code, 204)

    def test_sesion_vencida_rechaza_ajax_y_administrador(self):
        cliente = self.iniciar(self.administrador)
        self.assertEqual(cliente.get(reverse("admin:index"), HTTP_SEC_FETCH_MODE="navigate").status_code, 200)
        self.retrasar(cliente, 601)
        respuesta = cliente.post(reverse("usuarios:actividad"), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(respuesta.json(), {"sesion_expirada": True})
        self.assertNotIn(SESSION_KEY, cliente.session)

    def test_sesion_anterior_sin_marca_de_actividad_se_invalida(self):
        cliente = self.iniciar()
        sesion = cliente.session
        sesion.pop(ULTIMA_ACTIVIDAD)
        sesion.save()
        respuesta = cliente.get(reverse("core:dashboard"), HTTP_SEC_FETCH_MODE="navigate")
        self.assertRedirects(respuesta, "/login/?sesion=expirada")
        self.assertNotIn(SESSION_KEY, cliente.session)

    def test_paginas_privadas_no_se_guardan_en_cache(self):
        respuesta = self.iniciar().get(reverse("core:dashboard"), HTTP_SEC_FETCH_MODE="navigate")
        self.assertIn("no-store", respuesta["Cache-Control"])
        self.assertContains(respuesta, "usuarios/js/inactividad.js")
        self.client.force_login(self.administrador)
        respuesta = self.client.get(reverse("admin:index"), HTTP_SEC_FETCH_MODE="navigate")
        self.assertContains(respuesta, "usuarios/js/inactividad.js")
