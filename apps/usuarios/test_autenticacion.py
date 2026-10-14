"""Pruebas HTTP del login institucional con usuarios ficticios y SQLite aislada."""

from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import Client, TestCase
from django.urls import reverse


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

    def login(self, **extra):
        return self.client.post(reverse("usuarios:login"), {
            "username": self.usuario.username,
            "password": self.password,
            **extra,
        })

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
        self.assertContains(response, "En desarrollo — Inscripciones 2027")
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
