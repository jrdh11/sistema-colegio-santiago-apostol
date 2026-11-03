"""Política institucional probada únicamente con datos ficticios en la base de tests."""

from dataclasses import replace
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import include, path, reverse

from .modules import DASHBOARD_MODULES
from .permissions import (
    can_access_module,
    can_authorize_correction,
    has_institutional_permission,
    institutional_permission_required,
)
from .role_catalog import (
    ACADEMIC_COORDINATION,
    DIRECTION,
    PERMISSION_DEFINITIONS,
    PERMISSIONS,
    SECRETARIAT,
    TEACHER,
    validate_catalog,
)
from .teacher_access import can_delegate_teacher_access, require_teacher_delegation


# Contrato independiente de la matriz de implementación.
EXPECTED_MATRIX = {
    DIRECTION: {
        "consultar_inscripciones", "registrar_preinscripciones", "formalizar_inscripciones",
        "autorizar_correcciones_inscripcion", "consultar_pagos", "aprobar_mensualidad_parcial",
        "autorizar_anulacion_pago", "consultar_personal_autorizado", "habilitar_acceso_docentes",
        "consultar_caja_general", "aprobar_cierre_caja",
        "configurar_requisitos_documentales", "registrar_documentacion",
        "configurar_identidad_institucional",
        "crear_personal_institucional", "gestionar_estado_personal", "restablecer_credenciales_personal",
    },
    ACADEMIC_COORDINATION: {
        "consultar_inscripciones", "registrar_preinscripciones", "formalizar_inscripciones",
        "autorizar_correcciones_inscripcion", "consultar_personal_autorizado", "habilitar_acceso_docentes",
        "crear_personal_institucional", "gestionar_estado_personal", "restablecer_credenciales_personal",
        "configurar_requisitos_documentales", "registrar_documentacion",
    },
    SECRETARIAT: {
        "consultar_inscripciones", "registrar_preinscripciones", "formalizar_inscripciones",
        "solicitar_correcciones_inscripcion",
        "registrar_documentacion",
    },
    TEACHER: set(),
}


def configure(**options):
    output = StringIO()
    call_command("configurar_roles", stdout=output, **options)
    return output.getvalue()


def authorization_snapshot():
    user = get_user_model()
    models = (
        Group, Permission, ContentType, Group.permissions.through,
        user, user.groups.through, user.user_permissions.through,
    )
    return {model._meta.label: list(model.objects.order_by("pk").values_list()) for model in models}


@institutional_permission_required("usuarios.aprobar_mensualidad_parcial")
def financial_test_view(request):
    return HttpResponse("Autorización ficticia de prueba")


# Solo se utiliza al sobrescribir ROOT_URLCONF en un test; no es una ruta real.
urlpatterns = [
    path("solo-pruebas-financieras/", financial_test_view),
    path("", include("config.urls")),
]


class ConfigurarRolesTests(TestCase):
    def test_dry_run_no_crea_ni_modifica_registros(self):
        before = authorization_snapshot()
        output = configure(dry_run=True)
        self.assertEqual(authorization_snapshot(), before)
        self.assertIn("Simulación (--dry-run)", output)
        self.assertIn("No se ha escrito", output)
        for role in EXPECTED_MATRIX:
            self.assertIn(role, output)

    def test_creacion_idempotente_de_cuatro_grupos_y_catorce_permisos(self):
        configure()
        self.assertEqual(Group.objects.count(), 4)
        self.assertEqual(Permission.objects.filter(codename__in=PERMISSIONS).count(), 23)
        before = authorization_snapshot()
        self.assertIn("Sin cambios pendientes", configure())
        self.assertEqual(authorization_snapshot(), before)

    def test_matriz_exacta_segun_contrato_institucional(self):
        configure()
        for role, expected in EXPECTED_MATRIX.items():
            with self.subTest(role=role):
                self.assertSetEqual(
                    set(Group.objects.get(name=role).permissions.values_list("codename", flat=True)),
                    expected,
                )

    def test_permisos_tienen_content_type_valido_y_no_requieren_modelos_nuevos(self):
        configure()
        for definition in PERMISSION_DEFINITIONS:
            permission = Permission.objects.get(codename=definition.codename)
            self.assertEqual(permission.content_type.app_label, "usuarios")
            self.assertIs(permission.content_type.model_class(), get_user_model())
            self.assertEqual(permission.name, definition.name)
        validate_catalog()

    def test_no_asigna_cobros_a_ningun_grupo_por_defecto(self):
        configure()
        for role in EXPECTED_MATRIX:
            group = Group.objects.get(name=role)
            self.assertFalse(group.permissions.filter(codename__in={
                "registrar_cobro_inscripcion", "registrar_cobro_mensualidad",
                "solicitar_mensualidad_parcial", "solicitar_anulacion_pago",
            }).exists())

    def test_conserva_grupos_permisos_ajenos_y_usuarios_sin_promoverlos(self):
        external = Group.objects.create(name="Grupo externo ficticio")
        group = Group.objects.create(name=DIRECTION)
        native = Permission.objects.get(content_type__app_label="usuarios", codename="view_usuario")
        group.permissions.add(native)
        user = get_user_model().objects.create_user(username="preservado_ficticio")
        user.groups.add(external, group)
        before_user = list(get_user_model().objects.values_list())
        before_memberships = list(get_user_model().groups.through.objects.values_list())
        configure()
        self.assertTrue(Group.objects.filter(pk=external.pk).exists())
        self.assertTrue(group.permissions.filter(pk=native.pk).exists())
        self.assertEqual(list(get_user_model().objects.values_list()), before_user)
        self.assertEqual(list(get_user_model().groups.through.objects.values_list()), before_memberships)
        user.refresh_from_db()
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_reconcilia_solo_permisos_del_catalogo_con_plan_previo(self):
        configure()
        group = Group.objects.get(name=ACADEMIC_COORDINATION)
        forbidden = Permission.objects.get(codename="aprobar_mensualidad_parcial")
        group.permissions.add(forbidden)
        before = authorization_snapshot()
        self.assertIn("Retirar de este grupo: usuarios.aprobar_mensualidad_parcial", configure(dry_run=True))
        self.assertEqual(authorization_snapshot(), before)
        configure()
        self.assertFalse(group.permissions.filter(pk=forbidden.pk).exists())
        self.assertTrue(Permission.objects.filter(pk=forbidden.pk).exists())

    def test_actualiza_etiqueta_sin_recrear_el_permiso(self):
        configure()
        permission = Permission.objects.get(codename="consultar_inscripciones")
        permission.name = "Etiqueta ficticia antigua"
        permission.save(update_fields=["name"])
        pk = permission.pk
        configure()
        permission.refresh_from_db()
        self.assertEqual(permission.pk, pk)
        self.assertEqual(permission.name, "Consultar inscripciones")

    def test_fallo_revierte_la_transaccion_completa(self):
        before = authorization_snapshot()

        def fail_after_write(plan, database):
            Group.objects.using(database).create(name="Grupo ficticio de fallo")
            raise RuntimeError("Fallo controlado de prueba")

        with patch("apps.core.management.commands.configurar_roles.apply_role_plan", side_effect=fail_after_write):
            with self.assertRaises(RuntimeError):
                configure()
        self.assertEqual(authorization_snapshot(), before)

    def test_alias_inexistente_se_rechaza_sin_cambios(self):
        before = authorization_snapshot()
        with self.assertRaises(CommandError):
            configure(database="alias_inexistente_ficticio")
        self.assertEqual(authorization_snapshot(), before)


class InstitutionalFixturesMixin:
    @classmethod
    def setUpTestData(cls):
        configure(verbosity=0)
        cls.users = {}
        for index, role in enumerate(EXPECTED_MATRIX):
            user = get_user_model().objects.create_user(username=f"rol_ficticio_{index}")
            user.groups.add(Group.objects.get(name=role))
            cls.users[role] = user
        cls.technical = get_user_model().objects.create_user(
            username="tecnico_ficticio", is_staff=True, is_superuser=True,
        )
        cls.staff = get_user_model().objects.create_user(username="staff_ficticio", is_staff=True)
        cls.staff.user_permissions.add(*Permission.objects.all())


class PoliticaInstitucionalTests(InstitutionalFixturesMixin, TestCase):
    def test_permisos_de_cada_rol_y_restricciones_iniciales_de_docente(self):
        for role, expected in EXPECTED_MATRIX.items():
            for definition in PERMISSION_DEFINITIONS:
                with self.subTest(role=role, permission=definition.codename):
                    self.assertEqual(
                        has_institutional_permission(self.users[role], definition.identifier),
                        definition.codename in expected,
                    )

    def test_grupos_no_otorgan_staff_superusuario_ni_admin(self):
        for user in self.users.values():
            self.assertFalse(user.is_staff)
            self.assertFalse(user.is_superuser)
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)

    def test_aprobaciones_financieras_exigen_direccion_aun_con_permiso_explicito(self):
        identifiers = ("usuarios.aprobar_mensualidad_parcial", "usuarios.autorizar_anulacion_pago")
        for actor in (self.users[ACADEMIC_COORDINATION], self.users[SECRETARIAT], self.users[TEACHER], self.staff, self.technical):
            actor.user_permissions.add(*Permission.objects.filter(
                codename__in={identifier.split(".")[1] for identifier in identifiers}
            ))
            for identifier in identifiers:
                with self.subTest(actor=actor.username, permission=identifier):
                    # Incluso concediendo el permiso nativo, falta la autoridad institucional.
                    self.assertTrue(actor.has_perm(identifier))
                    self.assertFalse(has_institutional_permission(actor, identifier))

    def test_direccion_aprueba_sin_requerir_staff(self):
        actor = self.users[DIRECTION]
        self.assertFalse(actor.is_staff)
        self.assertTrue(has_institutional_permission(actor, "usuarios.aprobar_mensualidad_parcial"))
        self.assertTrue(has_institutional_permission(actor, "usuarios.autorizar_anulacion_pago"))

    def test_direccion_sin_permiso_especifico_no_aprueba(self):
        Group.objects.get(name=DIRECTION).permissions.remove(
            Permission.objects.get(codename="aprobar_mensualidad_parcial")
        )
        self.assertFalse(has_institutional_permission(self.users[DIRECTION], "usuarios.aprobar_mensualidad_parcial"))

    def test_superusuario_tecnico_no_equivale_a_direccion(self):
        self.assertTrue(self.technical.has_perm("usuarios.aprobar_mensualidad_parcial"))
        self.assertFalse(has_institutional_permission(self.technical, "usuarios.aprobar_mensualidad_parcial"))
        self.technical.groups.add(Group.objects.get(name=DIRECTION))
        self.assertTrue(has_institutional_permission(self.technical, "usuarios.aprobar_mensualidad_parcial"))

    def test_superusuario_en_direccion_sin_asignacion_real_del_permiso_no_aprueba(self):
        group = Group.objects.get(name=DIRECTION)
        self.technical.groups.add(group)
        group.permissions.remove(Permission.objects.get(codename="aprobar_mensualidad_parcial"))
        self.assertTrue(self.technical.has_perm("usuarios.aprobar_mensualidad_parcial"))
        self.assertFalse(has_institutional_permission(self.technical, "usuarios.aprobar_mensualidad_parcial"))

    def test_permiso_desconocido_y_usuario_anonimo_se_deniegan(self):
        self.assertFalse(has_institutional_permission(self.technical, "usuarios.permiso_inexistente"))
        self.assertFalse(has_institutional_permission(AnonymousUser(), "usuarios.consultar_inscripciones"))

    def test_usuario_inactivo_no_tiene_autorizacion_institucional(self):
        for actor in (self.users[DIRECTION], self.technical):
            actor.is_active = False
            self.assertFalse(has_institutional_permission(actor, "usuarios.consultar_inscripciones"))

    def test_correcciones_exigen_autoridad_y_no_permiten_autoaprobacion(self):
        requester = self.users[SECRETARIAT]
        for role in (DIRECTION, ACADEMIC_COORDINATION):
            actor = self.users[role]
            self.assertTrue(can_authorize_correction(actor, requester))
            self.assertFalse(can_authorize_correction(actor, actor))
        requester.user_permissions.add(Permission.objects.get(codename="autorizar_correcciones_inscripcion"))
        self.assertFalse(can_authorize_correction(requester, self.users[TEACHER]))
        self.assertFalse(can_authorize_correction(self.users[DIRECTION], None))

    def test_solo_inscripciones_esta_habilitado_para_roles_autorizados(self):
        for module in DASHBOARD_MODULES:
            with self.subTest(module=module.key):
                self.assertEqual(module.enabled, module.key == "inscripciones")
                self.assertEqual(can_access_module(self.technical, module), module.key == "inscripciones")
                for role, actor in self.users.items():
                    self.assertEqual(can_access_module(actor, module), module.key == "inscripciones" and role != TEACHER)

    def test_catalogo_vincula_consultas_y_solo_la_ruta_de_inscripciones(self):
        modules = {module.key: module for module in DASHBOARD_MODULES}
        self.assertEqual(modules["inscripciones"].permission, "usuarios.consultar_inscripciones")
        self.assertEqual(modules["pagos"].permission, "usuarios.consultar_pagos")
        self.assertEqual(modules["estado-cuenta"].permission, "usuarios.consultar_pagos")
        self.assertEqual(modules["inscripciones"].url_name, "inscripciones:listado")
        self.assertTrue(all(module.url_name is None for key, module in modules.items() if key != "inscripciones"))

    def test_docente_activo_accede_al_dashboard(self):
        self.client.force_login(self.users[TEACHER])
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    def test_usuario_inactivo_no_accede_al_dashboard(self):
        actor = self.users[TEACHER]
        self.client.force_login(actor)
        actor.is_active = False
        actor.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 302)

    @override_settings(ROOT_URLCONF=__name__)
    def test_rechazo_financiero_se_aplica_en_una_vista_del_servidor(self):
        for actor in (self.users[SECRETARIAT], self.users[ACADEMIC_COORDINATION], self.staff, self.technical):
            self.client.force_login(actor)
            self.assertEqual(self.client.get("/solo-pruebas-financieras/").status_code, 403)
        self.client.force_login(self.users[DIRECTION])
        self.assertEqual(self.client.get("/solo-pruebas-financieras/").status_code, 200)

    def test_decorador_redirige_anonimos_y_denega_inactivos(self):
        request = RequestFactory().get("/solo-pruebas-financieras/")
        request.user = AnonymousUser()
        self.assertEqual(financial_test_view(request).status_code, 302)
        request.user = self.users[DIRECTION]
        request.user.is_active = False
        with self.assertRaises(PermissionDenied):
            financial_test_view(request)


class DelegacionDocenteTests(InstitutionalFixturesMixin, TestCase):
    identifier = "usuarios.consultar_inscripciones"

    def enabled_module(self):
        return patch("apps.core.teacher_access.DASHBOARD_MODULES", (
            replace(DASHBOARD_MODULES[0], enabled=True, url_name="core:dashboard"),
        ))

    def test_modulo_deshabilitado_no_admite_delegacion(self):
        with patch("apps.core.teacher_access.DASHBOARD_MODULES", (
            replace(DASHBOARD_MODULES[0], enabled=False),
        )):
            self.assertFalse(can_delegate_teacher_access(self.users[ACADEMIC_COORDINATION], self.users[TEACHER], self.identifier))

    def test_coordinacion_y_direccion_pueden_validar_consulta_permitida(self):
        before = authorization_snapshot()
        with self.enabled_module():
            for role in (DIRECTION, ACADEMIC_COORDINATION):
                self.assertTrue(can_delegate_teacher_access(self.users[role], self.users[TEACHER], self.identifier))
                require_teacher_delegation(self.users[role], self.users[TEACHER], self.identifier)
        self.assertEqual(authorization_snapshot(), before)

    def test_sin_autoridad_no_delega_aunque_tenga_permisos_nativos(self):
        actor = self.users[SECRETARIAT]
        actor.user_permissions.add(Permission.objects.get(codename="habilitar_acceso_docentes"))
        with self.enabled_module():
            for candidate in (actor, self.staff, self.technical):
                self.assertFalse(can_delegate_teacher_access(candidate, self.users[TEACHER], self.identifier))

    def test_docente_no_puede_concederse_permisos(self):
        teacher = self.users[TEACHER]
        teacher.user_permissions.add(Permission.objects.get(codename="habilitar_acceso_docentes"))
        with self.enabled_module():
            self.assertFalse(can_delegate_teacher_access(teacher, teacher, self.identifier))
            with self.assertRaises(PermissionDenied):
                require_teacher_delegation(teacher, teacher, self.identifier)

    def test_no_delega_privilegios_financieros_administrativos_o_de_autorizacion(self):
        with self.enabled_module():
            for identifier in (
                "usuarios.aprobar_mensualidad_parcial", "usuarios.autorizar_anulacion_pago",
                "usuarios.registrar_cobro_inscripcion", "usuarios.autorizar_correcciones_inscripcion",
                "usuarios.habilitar_acceso_docentes", "usuarios.change_usuario", "auth.change_group",
            ):
                self.assertFalse(can_delegate_teacher_access(self.users[ACADEMIC_COORDINATION], self.users[TEACHER], identifier))

    def test_destinatario_debe_ser_docente_sin_privilegios_administrativos(self):
        with self.enabled_module():
            for actor in (self.staff, self.technical, self.users[DIRECTION]):
                self.assertFalse(can_delegate_teacher_access(self.users[ACADEMIC_COORDINATION], actor, self.identifier))
            teacher = self.users[TEACHER]
            teacher.groups.add(Group.objects.get(name=SECRETARIAT))
            self.assertFalse(can_delegate_teacher_access(self.users[ACADEMIC_COORDINATION], teacher, self.identifier))

    def test_actores_y_destinatarios_inactivos_se_rechazan(self):
        actor, teacher = self.users[ACADEMIC_COORDINATION], self.users[TEACHER]
        with self.enabled_module():
            actor.is_active = False
            self.assertFalse(can_delegate_teacher_access(actor, teacher, self.identifier))
            actor.is_active = True
            teacher.is_active = False
            self.assertFalse(can_delegate_teacher_access(actor, teacher, self.identifier))

    def test_coordinacion_sin_permiso_de_habilitacion_no_delega(self):
        Group.objects.get(name=ACADEMIC_COORDINATION).permissions.remove(
            Permission.objects.get(codename="habilitar_acceso_docentes")
        )
        with self.enabled_module():
            self.assertFalse(can_delegate_teacher_access(self.users[ACADEMIC_COORDINATION], self.users[TEACHER], self.identifier))


class AdministracionSeguraTests(InstitutionalFixturesMixin, TestCase):
    def test_superusuario_conserva_dashboard_y_admin(self):
        self.client.force_login(self.technical)
        for route in ("core:dashboard", "admin:index", "admin:usuarios_usuario_changelist", "admin:auth_group_changelist"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 200)

    def test_superusuario_dispone_de_formularios_nativos_de_usuarios_y_grupos(self):
        self.client.force_login(self.technical)
        response = self.client.get(reverse("admin:usuarios_usuario_change", args=[self.users[TEACHER].pk]))
        self.assertEqual(response.status_code, 200)
        form = response.context["adminform"].form
        for field in ("groups", "user_permissions", "is_active", "is_staff", "is_superuser"):
            self.assertIn(field, form.fields)
        self.assertIsInstance(form.fields["password"], ReadOnlyPasswordHashField)
        response = self.client.get(reverse("admin:auth_group_change", args=[Group.objects.get(name=TEACHER).pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("permissions", response.context["adminform"].form.fields)

    def test_staff_con_permisos_genericos_no_administra_grupos_o_usuarios(self):
        self.client.force_login(self.staff)
        for route in ("admin:usuarios_usuario_changelist", "admin:auth_group_changelist"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 403)

    def test_staff_no_puede_promoverse_ni_asignarse_direccion(self):
        self.client.force_login(self.staff)
        before = authorization_snapshot()
        response = self.client.post(reverse("admin:usuarios_usuario_change", args=[self.staff.pk]), {
            "username": self.staff.username,
            "is_superuser": "on",
            "groups": [Group.objects.get(name=DIRECTION).pk],
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(authorization_snapshot(), before)

    def test_staff_no_modifica_la_matriz_desde_group_admin(self):
        self.client.force_login(self.staff)
        before = authorization_snapshot()
        response = self.client.post(reverse("admin:auth_group_change", args=[Group.objects.get(name=TEACHER).pk]), {
            "name": TEACHER,
            "permissions": [Permission.objects.get(codename="aprobar_mensualidad_parcial").pk],
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(authorization_snapshot(), before)
