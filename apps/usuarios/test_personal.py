"""Ocho regresiones de selección académica y administración institucional.

Todas las cuentas y credenciales de este archivo pertenecen exclusivamente a la
base aislada de pruebas. Los escenarios relacionados comparten un método para
mantener una suite acotada y evitar repetir la cobertura de CSA-04.1.
"""

from io import StringIO
import json
import sys
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.views.debug import ExceptionReporter

from apps.academico.models import OfertaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.inscripciones.forms import PreinscripcionForm
from apps.inscripciones.test_http import RegistroHTTPBase
from .middleware import CambioPasswordObligatorioMiddleware


class SeleccionAcademicaAjustadaTests(RegistroHTTPBase):
    def test_nivel_carrera_grado_resuelven_jornada_desde_oferta_con_alternativa_sin_js(self):
        response = self.client.get(reverse("inscripciones:nueva"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        positions = [html.index(marker) for marker in (
            'for="id_nivel"', 'for="id_carrera"', 'for="id_grado"', 'id="academic-journey"',
        )]
        self.assertEqual(positions, sorted(positions))
        self.assertContains(response, "data-offer-fallback")
        self.assertContains(response, 'id="id_oferta"')
        source = response.context["ofertas_data"]
        self.assertEqual(len(source), 23)
        self.assertTrue(all("requiere_carrera" in offer["nivel"] for offer in source))
        for offer in OfertaAcademica.objects.disponibles().filter(ciclo_escolar__anio=2027):
            with self.subTest(oferta=offer.pk):
                data = self.datos(offer, jornada="", token_registro=str(uuid4()))
                form = PreinscripcionForm(data, actor=self.registrador)
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["jornada"], offer.jornada)

    def test_oferta_y_jornada_manipuladas_se_rechazan_sin_registros(self):
        other_journey = OfertaAcademica.objects.filter(carrera__isnull=False).first().jornada_id
        for changes, campo in (
            ({"oferta": -1}, "oferta"),
            ({"jornada": other_journey}, "jornada"),
        ):
            with self.subTest(campo=campo):
                data = self.obtener_datos()
                data.update(changes)
                response = self.client.post(reverse("inscripciones:nueva"), data)
                self.assertEqual(response.status_code, 200)
                self.assertIn(campo, response.context["form"].errors)
        self.assertEqual(self.oferta.inscripciones.count(), 0)


class AdministracionPersonalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        cls.cuentas = {}
        for index, role in enumerate((DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT, TEACHER)):
            account = get_user_model().objects.create_user(
                username=f"personal_actor_ficticio_{index}", first_name="Persona ficticia",
                last_name=f"Rol {index}",
            )
            account.groups.add(Group.objects.get(name=role))
            cls.cuentas[role] = account
        cls.tecnico = get_user_model().objects.create_user(
            username="personal_tecnico_ficticio", is_staff=True, is_superuser=True,
        )

    @staticmethod
    def datos(rol=TEACHER, username="personal_nuevo_ficticio", **changes):
        result = {
            "first_name": "  Elena   ficticia  ", "last_name": "  Prueba   institucional ",
            "username": username, "email": "", "rol": rol, "is_active": "on",
        }
        result.update(changes)
        return result

    @staticmethod
    def estado_autorizaciones():
        user = get_user_model()
        return {
            "users": list(user.objects.order_by("pk").values_list()),
            "groups": list(Group.objects.order_by("pk").values_list()),
            "permissions": list(Permission.objects.order_by("pk").values_list()),
            "membership": list(user.groups.through.objects.order_by("pk").values_list()),
            "direct": list(user.user_permissions.through.objects.order_by("pk").values_list()),
            "group_permissions": list(Group.permissions.through.objects.order_by("pk").values_list()),
        }

    def crear(self, actor=None, **changes):
        self.client.force_login(actor or self.cuentas[DIRECTION])
        response = self.client.post(reverse("personal:crear"), self.datos(**changes))
        self.assertEqual(response.status_code, 200)
        self.assertIn("temporal_password", response.context)
        return response.context["cuenta"], response.context["temporal_password"], response

    def test_direccion_crea_tres_roles_ordinarios_y_muestra_credencial_una_vez(self):
        for index, role in enumerate((ACADEMIC_COORDINATION, SECRETARIAT, TEACHER)):
            with self.subTest(rol=role):
                account, temporary, response = self.crear(rol=role, username=f"alta_dir_ficticia_{index}")
                self.assertEqual(account.get_full_name(), "Elena ficticia Prueba institucional")
                self.assertEqual(list(account.groups.values_list("name", flat=True)), [role])
                self.assertTrue(account.is_active)
                self.assertFalse(account.is_staff)
                self.assertFalse(account.is_superuser)
                self.assertTrue(account.debe_cambiar_password)
                self.assertTrue(account.check_password(temporary))
                self.assertNotEqual(account.password, temporary)
                self.assertEqual(len(temporary), 8)
                self.assertRegex(temporary, r"^[ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789]{8}$")
                self.assertTrue(any(character.isupper() for character in temporary))
                self.assertTrue(any(character.islower() for character in temporary))
                self.assertTrue(any(character.isdigit() for character in temporary))
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(response["Referrer-Policy"], "no-referrer")
                self.assertNotIn(temporary, json.dumps(dict(self.client.session.items())))
                for route in (reverse("personal:crear"), reverse("personal:detalle", args=[account.pk])):
                    self.assertNotContains(self.client.get(route), temporary)
        repeated = self.client.post(reverse("personal:crear"), self.datos(username="alta_dir_ficticia_0"))
        self.assertEqual(repeated.status_code, 200)
        self.assertNotIn("temporal_password", repeated.context)
        self.assertEqual(get_user_model().objects.filter(username="alta_dir_ficticia_0").count(), 1)

    def test_coordinacion_crea_solo_docentes_y_consulta_su_alcance(self):
        actor = self.cuentas[ACADEMIC_COORDINATION]
        account, _, _ = self.crear(actor=actor)
        self.assertEqual(list(account.groups.values_list("name", flat=True)), [TEACHER])
        for role in (DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT):
            with self.subTest(rol=role):
                before = get_user_model().objects.count()
                response = self.client.post(reverse("personal:crear"), self.datos(rol=role, username="rol_rechazado_ficticio"))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
                self.assertEqual(get_user_model().objects.count(), before)
                self.assertEqual(self.client.get(reverse("personal:detalle", args=[self.cuentas[role].pk])).status_code, 403)
        listing = self.client.get(reverse("personal:listado"), {"q": "Elena ficticia"})
        self.assertEqual(list(listing.context["page_obj"]), [account])
        self.assertNotContains(listing, self.tecnico.username)
        self.assertNotContains(listing, self.cuentas[SECRETARIAT].username)

    def test_campos_arbitrarios_y_objetivos_protegidos_no_escalan_privilegios(self):
        self.client.force_login(self.cuentas[DIRECTION])
        for field, value in (
            ("is_staff", "on"), ("is_superuser", "on"),
            ("groups", Group.objects.get(name=DIRECTION).pk),
            ("user_permissions", Permission.objects.first().pk), ("debe_cambiar_password", "false"),
        ):
            with self.subTest(campo=field):
                before = self.estado_autorizaciones()
                response = self.client.post(reverse("personal:crear"), self.datos(**{field: value}))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
                self.assertEqual(self.estado_autorizaciones(), before)
        teacher = self.cuentas[TEACHER]
        teacher.user_permissions.add(Permission.objects.get(codename="view_usuario", content_type__app_label="usuarios"))
        mixed = get_user_model().objects.create_user(username="personal_mixto_ficticio")
        mixed.groups.add(Group.objects.get(name=TEACHER), Group.objects.get(name=SECRETARIAT))
        for target in (self.cuentas[DIRECTION], self.tecnico, teacher, mixed):
            with self.subTest(objetivo=target.pk):
                before = self.estado_autorizaciones()
                for route, payload in (
                    ("personal:estado", {"is_active": "false"}),
                    ("personal:restablecer", {"confirmacion": "on"}),
                ):
                    self.assertEqual(self.client.post(reverse(route, args=[target.pk]), payload).status_code, 403)
                self.assertEqual(self.estado_autorizaciones(), before)

    def test_acceso_exige_rol_permiso_usuario_activo_y_csrf(self):
        self.assertRedirects(self.client.get(reverse("personal:listado")), reverse("usuarios:login") + "?next=/usuarios/")
        for actor in (self.cuentas[SECRETARIAT], self.cuentas[TEACHER], self.tecnico):
            actor.user_permissions.add(*Permission.objects.filter(content_type__app_label="usuarios"))
            self.client.force_login(actor)
            with self.subTest(actor=actor.pk):
                for route in ("personal:listado", "personal:crear"):
                    self.assertEqual(self.client.get(reverse(route)).status_code, 403)
        actor = self.cuentas[DIRECTION]
        group = Group.objects.get(name=DIRECTION)
        permission = Permission.objects.get(codename="crear_personal_institucional")
        group.permissions.remove(permission)
        self.client.force_login(actor)
        self.assertEqual(self.client.get(reverse("personal:crear")).status_code, 403)
        group.permissions.add(permission)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(actor)
        before = self.estado_autorizaciones()
        self.assertEqual(csrf.post(reverse("personal:crear"), self.datos()).status_code, 403)
        self.assertEqual(self.estado_autorizaciones(), before)
        actor.is_active = False
        actor.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(reverse("personal:listado")).status_code, 302)
        with override_settings(DEBUG=True):
            secret = f"credencial-ficticia-{uuid4().hex}"
            request = RequestFactory().post("/usuarios/nuevo/", {"password": secret})
            CambioPasswordObligatorioMiddleware(lambda _: None).process_request(request)
            try:
                sensitive_context = {"temporal_password": secret}
                raise RuntimeError("Fallo controlado de prueba")
            except RuntimeError:
                reporter = ExceptionReporter(request, *sys.exc_info())
                self.assertFalse(secret in reporter.get_traceback_text())
                self.assertFalse(secret in reporter.get_traceback_html())

    def test_estado_y_restablecimiento_preservan_datos_y_revocan_la_credencial_anterior(self):
        account, temporary, _ = self.crear()
        # force_login actualiza last_login de cada actor por diseño de Django.
        fields = [field.name for field in get_user_model()._meta.fields if field.name != "last_login"]
        other_users = list(get_user_model().objects.exclude(pk=account.pk).order_by("pk").values_list(*fields))
        groups = list(Group.permissions.through.objects.order_by("pk").values_list())
        for actor in (self.cuentas[DIRECTION], self.cuentas[ACADEMIC_COORDINATION]):
            self.client.force_login(actor)
            with self.subTest(actor=actor.pk):
                self.assertEqual(self.client.get(reverse("personal:estado", args=[account.pk])).status_code, 405)
                for active in ("false", "true"):
                    response = self.client.post(reverse("personal:estado", args=[account.pk]), {"is_active": active})
                    self.assertEqual(response.status_code, 302)
                    account.refresh_from_db()
                    self.assertEqual(account.is_active, active == "true")
                old_hash = account.password
                response = self.client.post(reverse("personal:restablecer", args=[account.pk]), {"confirmacion": "on"})
                self.assertEqual(response.status_code, 200)
                account.refresh_from_db()
                new_temporary = response.context["temporal_password"]
                self.assertEqual(len(new_temporary), 8)
                self.assertNotEqual(account.password, old_hash)
                self.assertFalse(account.check_password(temporary))
                self.assertTrue(account.check_password(new_temporary))
                self.assertTrue(account.debe_cambiar_password)
                self.assertIn("no-store", response["Cache-Control"])
                self.assertNotContains(self.client.get(reverse("personal:restablecer", args=[account.pk])), new_temporary)
                temporary = new_temporary
        self.assertEqual(list(get_user_model().objects.exclude(pk=account.pk).order_by("pk").values_list(*fields)), other_users)
        self.assertEqual(list(Group.permissions.through.objects.order_by("pk").values_list()), groups)
        self.assertEqual(list(account.groups.values_list("name", flat=True)), [TEACHER])
        self.assertFalse(account.user_permissions.exists())

    def test_credencial_temporal_exige_cambio_distinto_fuerte_antes_de_modulos(self):
        account, temporary, _ = self.crear()
        client = Client()
        response = client.post(reverse("usuarios:login"), {"username": account.username, "password": temporary})
        self.assertRedirects(response, reverse("usuarios:cambiar_password"))
        for route in ("core:dashboard", "inscripciones:listado", "inscripciones:nueva", "personal:listado", "admin:index"):
            with self.subTest(ruta=route):
                self.assertEqual(client.get(reverse(route)).url, reverse("usuarios:cambiar_password"))
        for candidate in (temporary, "12345678"):
            response = client.post(reverse("usuarios:cambiar_password"), {"new_password1": candidate, "new_password2": candidate})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
            account.refresh_from_db()
            self.assertTrue(account.debe_cambiar_password)
        replacement = "Clave-ficticia-distinta-2027!p9Z"
        response = client.post(reverse("usuarios:cambiar_password"), {"new_password1": replacement, "new_password2": replacement, "next": "https://example.invalid/"})
        self.assertRedirects(response, reverse("core:dashboard"))
        account.refresh_from_db()
        self.assertFalse(account.debe_cambiar_password)
        self.assertTrue(account.check_password(replacement))
        self.assertFalse(account.check_password(temporary))
        self.assertEqual(client.get(reverse("core:dashboard")).status_code, 200)
        self.assertRedirects(client.post(reverse("usuarios:logout")), reverse("usuarios:login"))
        account.debe_cambiar_password = True
        account.save(update_fields=["debe_cambiar_password"])
        client.force_login(account)
        self.assertRedirects(client.post(reverse("usuarios:logout")), reverse("usuarios:login"))
