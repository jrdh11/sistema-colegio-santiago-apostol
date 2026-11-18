"""Pruebas HTTP del login institucional con usuarios ficticios y SQLite aislada."""

from datetime import timedelta

from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from axes.models import AccessAttempt, AccessAttemptExpiration, AccessFailureLog

from .login_security import client_ip_from_trusted_proxy


class LoginInstitucionalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = "solo-pruebas-CSA-02.1"
        cls.usuario = get_user_model().objects.create_user(
            username="login_ficticio", password=cls.password, first_name="Usuario ficticio"
        )
        cls.superusuario = get_user_model().objects.create_user(
            username="admin_ficticio",
            password=cls.password,
            is_staff=True,
            is_superuser=True,
        )

    def login(self, *, REMOTE_ADDR=None, **extra):
        return self.client.post(reverse("usuarios:login"), {
            "username": self.usuario.username,
            "password": self.password,
            **extra,
        }, **({"REMOTE_ADDR": REMOTE_ADDR} if REMOTE_ADDR else {}))

    def test_login_disponible_con_formulario_y_csrf(self):
        response = self.client.get(reverse("usuarios:login"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "usuarios/login.html")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, 'autocomplete="current-password"')
        self.assertContains(response, "Colegio Santiago Apóstol")

    def test_login_correcto_redirige_al_dashboard(self):
        response = self.login()
        self.assertRedirects(response, reverse("core:dashboard"))
        self.assertEqual(self.client.session[SESSION_KEY], str(self.usuario.pk))

    def test_rechaza_clave_incorrecta_sin_reexponerla(self):
        response = self.login(password="incorrecta-ficticia-CSA-02.1")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "El usuario o la contraseña no son correctos.")
        self.assertNotContains(response, "incorrecta-ficticia-CSA-02.1")
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_bloqueo_temporal_por_usuario_e_ip_sin_exponer_claves(self):
        ip = "198.51.100.10"
        for intento in range(5):
            respuesta = self.login(password="clave-ficticia-incorrecta", REMOTE_ADDR=ip)
            self.assertEqual(respuesta.status_code, 429 if intento == 4 else 200)
        self.assertNotIn(self.usuario.username, respuesta.content.decode())
        self.assertNotIn("clave-ficticia-incorrecta", respuesta.content.decode())
        intento = AccessAttempt.objects.get(username=self.usuario.username)
        self.assertEqual(intento.failures_since_start, 5)
        self.assertNotIn("clave-ficticia-incorrecta", intento.post_data)
        self.assertEqual(AccessFailureLog.objects.filter(username=self.usuario.username).count(), 5)
        self.assertEqual(self.login(REMOTE_ADDR=ip).status_code, 429)

        # El mismo domicilio puede autenticar otra cuenta y la cuenta afectada
        # puede acceder desde otra IP: no se bloquea toda la red compartida.
        otra = get_user_model().objects.create_user(username="otra_persona_ficticia", password=self.password)
        self.assertEqual(self.client.post(reverse("usuarios:login"), {
            "username": otra.username, "password": self.password,
        }, REMOTE_ADDR=ip).status_code, 302)
        self.client.logout()
        self.assertEqual(self.login(REMOTE_ADDR="198.51.100.11").status_code, 302)

    def test_expiracion_y_exito_reinician_el_contador(self):
        ip = "198.51.100.12"
        for _ in range(5):
            self.login(password="clave-ficticia-incorrecta", REMOTE_ADDR=ip)
        AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=16))
        AccessAttemptExpiration.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.login(REMOTE_ADDR=ip).status_code, 302)
        self.assertFalse(AccessAttempt.objects.filter(username=self.usuario.username, ip_address=ip).exists())
        self.client.logout()
        for _ in range(2):
            self.login(password="clave-ficticia-incorrecta", REMOTE_ADDR=ip)
        self.assertEqual(self.login(REMOTE_ADDR=ip).status_code, 302)
        self.assertFalse(AccessAttempt.objects.filter(username=self.usuario.username, ip_address=ip).exists())

    def test_usuario_inexistente_recibe_mensaje_generico_y_limite(self):
        for intento in range(5):
            respuesta = self.login(username="nadie_ficticio", password="clave-ficticia-incorrecta")
            self.assertEqual(respuesta.status_code, 429 if intento == 4 else 200)
        self.assertNotIn("nadie_ficticio", respuesta.content.decode())

    def test_login_administrativo_tambien_respeta_el_limite(self):
        for intento in range(5):
            respuesta = self.client.post(reverse("admin:login"), {
                "username": self.superusuario.username, "password": "clave-ficticia-incorrecta",
            }, REMOTE_ADDR="198.51.100.13")
            self.assertEqual(respuesta.status_code, 429 if intento == 4 else 200)
        self.assertNotIn(self.superusuario.username, respuesta.content.decode())

    def test_ip_reenviada_solo_desde_proxy_local_con_valor_unico(self):
        from django.test import RequestFactory

        fabrica = RequestFactory()
        self.assertEqual(client_ip_from_trusted_proxy(fabrica.get("/login/", REMOTE_ADDR="127.0.0.1",
            HTTP_X_FORWARDED_FOR="198.51.100.20")), "198.51.100.20")
        self.assertEqual(client_ip_from_trusted_proxy(fabrica.get("/login/", REMOTE_ADDR="198.51.100.30",
            HTTP_X_FORWARDED_FOR="198.51.100.20")), "198.51.100.30")
        self.assertEqual(client_ip_from_trusted_proxy(fabrica.get("/login/", REMOTE_ADDR="127.0.0.1",
            HTTP_X_FORWARDED_FOR="198.51.100.20, 203.0.113.1")), "127.0.0.1")

    def test_rechaza_usuario_inactivo(self):
        self.usuario.is_active = False
        self.usuario.save(update_fields=["is_active"])
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_dashboard_anonimo_redirige_al_login(self):
        response = self.client.get(reverse("core:dashboard"))
        self.assertRedirects(response, "/login/?next=/dashboard/")

    def test_raiz_dirige_al_panel_protegido(self):
        self.assertRedirects(
            self.client.get(reverse("core:inicio")),
            reverse("core:dashboard"),
            fetch_redirect_response=False,
        )

    def test_usuario_autenticado_no_repite_login(self):
        self.client.force_login(self.usuario)
        self.assertRedirects(
            self.client.get(reverse("usuarios:login")), reverse("core:dashboard")
        )

    def test_next_local_se_conserva(self):
        self.assertRedirects(self.login(next="/dashboard/?vista=principal"), "/dashboard/?vista=principal")

    def test_next_externo_no_produce_redireccion_abierta(self):
        for next_url in ("https://externo.example/", "//externo.example/"):
            with self.subTest(next_url=next_url):
                self.client.logout()
                self.assertRedirects(self.login(next=next_url), reverse("core:dashboard"))

    def test_logout_mediante_get_no_cierra_la_sesion(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse("usuarios:logout"))
        self.assertEqual(response.status_code, 405)
        self.assertIn(SESSION_KEY, self.client.session)

    def test_logout_post_redirige_y_elimina_la_sesion(self):
        self.client.force_login(self.usuario)
        self.assertRedirects(
            self.client.post(reverse("usuarios:logout")), reverse("usuarios:login")
        )
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertRedirects(self.client.get(reverse("core:dashboard")), "/login/?next=/dashboard/")

    def test_login_sin_csrf_se_rechaza(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("usuarios:login"), {
            "username": self.usuario.username, "password": self.password,
        })
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(SESSION_KEY, client.session)

    def test_logout_sin_csrf_se_rechaza(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.usuario)
        self.assertEqual(client.post(reverse("usuarios:logout")).status_code, 403)
        self.assertIn(SESSION_KEY, client.session)

    def test_flujo_completo_con_csrf_real(self):
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("usuarios:login"))
        response = client.post(reverse("usuarios:login"), {
            "username": self.usuario.username,
            "password": self.password,
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        })
        self.assertRedirects(response, reverse("core:dashboard"))
        response = client.post(reverse("usuarios:logout"), {
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        })
        self.assertRedirects(response, reverse("usuarios:login"))
        self.assertNotIn(SESSION_KEY, client.session)

    def test_superusuario_ingresa_al_dashboard(self):
        response = self.client.post(reverse("usuarios:login"), {
            "username": self.superusuario.username, "password": self.password,
        })
        self.assertRedirects(response, reverse("core:dashboard"))
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/admin/"')

    def test_usuario_comun_ve_los_ocho_modulos_sin_enlaces_inexistentes(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Usuario ficticio")
        self.assertContains(response, "2027")
        self.assertContains(response, "Disponible — Inscripciones 2027")
        self.assertContains(response, "Próximamente", count=7)
        self.assertNotContains(response, 'href="/admin/"')
        self.assertEqual(len(response.context["modules"]), 8)
        for module in response.context["modules"]:
            self.assertFalse(module["accessible"])
            self.assertIsNone(module["url"])

    def test_dashboard_privado_no_se_almacena_en_cache(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse("core:dashboard"))
        self.assertIn("no-store", response["Cache-Control"])

    def test_admin_se_conserva_y_exige_autenticacion(self):
        self.assertEqual(self.client.get(reverse("admin:login")).status_code, 200)
        self.assertRedirects(self.client.get(reverse("admin:index")), "/admin/login/?next=/admin/")
        self.client.force_login(self.superusuario)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
