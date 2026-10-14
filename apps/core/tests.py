"""Permisos de futuros módulos, siempre con datos en la base aislada de pruebas."""

from dataclasses import replace
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from .constants import INSTITUTIONAL_ROLES
from .modules import DASHBOARD_MODULES
from .permissions import can_access_module, module_access_required


class AccesoModulosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO(), verbosity=0)
        cls.usuario = get_user_model().objects.create_user(username="permisos_ficticio")
        cls.superusuario = get_user_model().objects.create_user(
            username="super_permisos_ficticio", is_superuser=True, is_staff=True,
        )
        cls.permission = Permission.objects.get(
            content_type__app_label="usuarios", codename="consultar_inscripciones"
        )
        cls.module = replace(
            DASHBOARD_MODULES[0],
            enabled=True,
            permission="usuarios.consultar_inscripciones",
            url_name="core:dashboard",
        )

    def test_solo_inscripciones_habilitado_y_exige_permiso(self):
        for module in DASHBOARD_MODULES:
            with self.subTest(module=module.key):
                self.assertEqual(module.enabled, module.key == "inscripciones")
                self.assertFalse(can_access_module(self.usuario, module))
                self.assertEqual(can_access_module(self.superusuario, module), module.key == "inscripciones")

    def test_usuario_anonimo_no_accede(self):
        self.assertFalse(can_access_module(AnonymousUser(), self.module))

    def test_sin_permiso_no_accede(self):
        self.assertFalse(can_access_module(self.usuario, self.module))

    def test_permiso_directo_permite_acceso(self):
        self.usuario.user_permissions.add(self.permission)
        self.assertTrue(can_access_module(self.usuario, self.module))

    def test_grupo_nativo_permite_acceso_sin_privilegios_administrativos(self):
        group = Group.objects.get(name=INSTITUTIONAL_ROLES[-1])
        group.permissions.add(self.permission)
        self.usuario.groups.add(group)
        self.assertTrue(can_access_module(self.usuario, self.module))
        self.assertFalse(self.usuario.is_staff)
        self.assertFalse(self.usuario.is_superuser)

    def test_superusuario_accede_a_modulo_habilitado(self):
        self.assertTrue(can_access_module(self.superusuario, self.module))

    def test_sin_ruta_o_permiso_se_deniega_incluso_al_superusuario(self):
        for module in (replace(self.module, permission=None), replace(self.module, url_name=None)):
            with self.subTest(module=module):
                self.assertFalse(can_access_module(self.superusuario, module))

    def test_usuario_inactivo_no_accede(self):
        self.superusuario.is_active = False
        self.assertFalse(can_access_module(self.superusuario, self.module))

    def protected_view(self):
        return module_access_required(self.module)(lambda request: HttpResponse("Acceso de prueba"))

    def test_decorador_redirige_usuario_anonimo(self):
        request = RequestFactory().get("/modulo-ficticio/")
        request.user = AnonymousUser()
        response = self.protected_view()(request)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/login/?next=/modulo-ficticio/")

    def test_decorador_deniega_acceso_en_el_servidor(self):
        request = RequestFactory().get("/modulo-ficticio/")
        request.user = self.usuario
        with self.assertRaises(PermissionDenied):
            self.protected_view()(request)

    def test_decorador_permite_acceso_con_permiso_nativo(self):
        self.usuario.user_permissions.add(self.permission)
        request = RequestFactory().get("/modulo-ficticio/")
        request.user = self.usuario
        self.assertEqual(self.protected_view()(request).status_code, 200)
