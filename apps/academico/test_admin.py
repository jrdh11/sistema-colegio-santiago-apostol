"""Administración académica restringida al superusuario técnico activo."""

from io import StringIO

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.core.modules import DASHBOARD_MODULES
from apps.core.permissions import can_access_module, has_institutional_permission

from .models import (
    Carrera, CicloEscolar, Grado, Jornada, NivelEducativo, OfertaAcademica, TarifaAcademica,
)
from .test_configuracion import academic_snapshot, authorization_snapshot


ACADEMIC_MODELS = (
    CicloEscolar, Jornada, NivelEducativo, Carrera, Grado, OfertaAcademica, TarifaAcademica,
)


class AdministracionAcademicaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        call_command("configurar_oferta_2027", stdout=StringIO())
        cls.technical = get_user_model().objects.create_user(
            username="admin_academico_ficticio", is_staff=True, is_superuser=True,
        )
        cls.staff = get_user_model().objects.create_user(username="staff_academico_ficticio", is_staff=True)
        cls.staff.user_permissions.add(*Permission.objects.all())
        cls.direction = get_user_model().objects.create_user(username="direccion_academica_ficticia")
        cls.direction.groups.add(Group.objects.get(name="Dirección"))

    def test_modelos_estan_registrados_y_superusuario_puede_consultarlos(self):
        self.client.force_login(self.technical)
        for model in ACADEMIC_MODELS:
            with self.subTest(model=model.__name__):
                self.assertTrue(admin.site.is_registered(model))
                route = f"admin:academico_{model._meta.model_name}_changelist"
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                model_admin = admin.site.get_model_admin(model)
                self.assertTrue(model_admin.list_display)
                self.assertTrue(model_admin.search_fields)
                self.assertTrue(model_admin.list_filter)

    def test_staff_con_todos_los_permisos_nativos_no_accede_a_catalogos(self):
        self.client.force_login(self.staff)
        for model in ACADEMIC_MODELS:
            with self.subTest(model=model.__name__):
                prefix = f"admin:academico_{model._meta.model_name}"
                item = model.objects.first()
                self.assertEqual(self.client.get(reverse(f"{prefix}_changelist")).status_code, 403)
                self.assertEqual(self.client.get(reverse(f"{prefix}_change", args=[item.pk])).status_code, 403)

    def test_direccion_institucional_no_obtiene_admin_automaticamente(self):
        self.client.force_login(self.direction)
        self.assertFalse(self.direction.is_staff)
        self.assertFalse(self.direction.is_superuser)
        for model in ACADEMIC_MODELS:
            with self.subTest(model=model.__name__):
                response = self.client.get(reverse(f"admin:academico_{model._meta.model_name}_changelist"))
                self.assertEqual(response.status_code, 302)

    def test_peticion_post_de_staff_no_modifica_catalogo_ni_promueve_privilegios(self):
        self.client.force_login(self.staff)
        cycle = CicloEscolar.objects.get(anio=2027)
        before_catalog = academic_snapshot()
        before_auth = authorization_snapshot()
        response = self.client.post(reverse("admin:academico_cicloescolar_change", args=[cycle.pk]), {
            "anio": "2029", "activo": "on",
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(academic_snapshot(), before_catalog)
        self.assertEqual(authorization_snapshot(), before_auth)

    def test_tarifas_son_solo_consulta_en_admin_y_borrado_academico_esta_bloqueado(self):
        request = RequestFactory().get("/admin/")
        request.user = self.technical
        for model in ACADEMIC_MODELS:
            model_admin = admin.site.get_model_admin(model)
            with self.subTest(model=model.__name__):
                self.assertFalse(model_admin.has_delete_permission(request, model.objects.first()))
        tariff_admin = admin.site.get_model_admin(TarifaAcademica)
        self.assertFalse(tariff_admin.has_add_permission(request))
        self.assertFalse(tariff_admin.has_change_permission(request, TarifaAcademica.objects.first()))
        self.assertTrue(tariff_admin.has_view_permission(request, TarifaAcademica.objects.first()))

    def test_superusuario_inactivo_no_tiene_acceso_administrativo(self):
        request = RequestFactory().get("/admin/")
        self.technical.is_active = False
        request.user = self.technical
        for model in ACADEMIC_MODELS:
            with self.subTest(model=model.__name__):
                self.assertFalse(admin.site.get_model_admin(model).has_view_permission(request))

    def test_admin_deniega_retirar_jornada_utilizada_por_ofertas_existentes(self):
        self.client.force_login(self.technical)
        level = NivelEducativo.objects.get(codigo="primaria")
        incompatible_jornada = Jornada.objects.get(codigo="vespertina")
        before = academic_snapshot()
        response = self.client.post(reverse("admin:academico_niveleducativo_change", args=[level.pk]), {
            "nombre": level.nombre, "orden": level.orden, "activo": "on",
            "jornadas_permitidas": [incompatible_jornada.pk],
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("jornadas_permitidas", response.context["adminform"].form.errors)
        self.assertEqual(academic_snapshot(), before)
        self.assertEqual(OfertaAcademica.objects.disponibles().count(), 23)

    def test_autenticacion_dashboard_admin_y_politica_financiera_se_conservan(self):
        self.client.force_login(self.technical)
        for route in ("core:dashboard", "admin:index", "admin:usuarios_usuario_changelist", "admin:auth_group_changelist"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
        self.assertFalse(has_institutional_permission(self.technical, "usuarios.aprobar_mensualidad_parcial"))
        self.assertFalse(has_institutional_permission(self.technical, "usuarios.autorizar_anulacion_pago"))
        self.assertTrue(has_institutional_permission(self.direction, "usuarios.aprobar_mensualidad_parcial"))
        for module in DASHBOARD_MODULES:
            self.assertEqual(module.enabled, module.key == "inscripciones")
            self.assertEqual(can_access_module(self.technical, module), module.key == "inscripciones")
