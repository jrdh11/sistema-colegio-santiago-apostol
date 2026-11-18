from django.contrib import admin
from django.contrib.auth import SESSION_KEY, authenticate, get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import AbstractUser
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from .models import Usuario


class ConfiguracionUsuarioTests(SimpleTestCase):
    """Comprueba la integración del modelo personalizado con Django."""

    def test_django_reconoce_el_modelo_personalizado(self):
        self.assertIs(get_user_model(), Usuario)
        self.assertTrue(issubclass(Usuario, AbstractUser))
        self.assertEqual(Usuario._meta.label, "usuarios.Usuario")

    def test_usuario_esta_registrado_con_user_admin(self):
        self.assertTrue(admin.site.is_registered(Usuario))
        self.assertIsInstance(admin.site.get_model_admin(Usuario), UserAdmin)

    def test_admin_expone_las_rutas_del_modelo_personalizado(self):
        self.assertEqual(
            reverse("admin:usuarios_usuario_add"), "/admin/usuarios/usuario/add/"
        )
        self.assertEqual(
            reverse("admin:usuarios_usuario_changelist"), "/admin/usuarios/usuario/"
        )


class AutenticacionUsuarioTests(TestCase):
    """Usa únicamente usuarios ficticios en la base aislada de pruebas."""

    @classmethod
    def setUpTestData(cls):
        # Credencial ficticia, exclusiva de las pruebas; nunca usar en producción.
        cls.clave_prueba = "solo-pruebas-CSA-01.6"
        cls.usuario = Usuario.objects.create_user(
            username="usuario_prueba_csa",
            password=cls.clave_prueba,
        )

    def test_creacion_guarda_la_clave_como_hash(self):
        self.assertIsNotNone(self.usuario.pk)
        self.assertNotEqual(self.usuario.password, self.clave_prueba)
        self.assertTrue(self.usuario.check_password(self.clave_prueba))
        self.assertTrue(self.usuario.is_active)
        self.assertFalse(self.usuario.is_staff)
        self.assertFalse(self.usuario.is_superuser)

    def test_autentica_usuario_con_credenciales_correctas(self):
        usuario = authenticate(
            request=RequestFactory().post("/login/"),
            username=self.usuario.username, password=self.clave_prueba
        )
        self.assertEqual(usuario, self.usuario)

    def test_rechaza_una_clave_incorrecta(self):
        self.assertIsNone(
            authenticate(
                request=RequestFactory().post("/login/"),
                username=self.usuario.username,
                password="clave-incorrecta-solo-pruebas",
            )
        )

    def test_rechaza_un_usuario_inactivo(self):
        self.usuario.is_active = False
        self.usuario.save(update_fields=["is_active"])
        self.assertIsNone(
            authenticate(request=RequestFactory().post("/login/"),
                         username=self.usuario.username, password=self.clave_prueba)
        )

    def test_inicio_de_sesion_del_usuario(self):
        self.assertEqual(self.client.post(reverse("usuarios:login"), {
            "username": self.usuario.username, "password": self.clave_prueba,
        }).status_code, 302)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.usuario.pk))
