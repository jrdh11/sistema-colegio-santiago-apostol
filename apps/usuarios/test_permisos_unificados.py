"""Permisos personales unificados con cuentas y base exclusivamente de prueba."""

from io import StringIO

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.pagos.caja_policy import puede_aprobar_cierre
from apps.pagos.policy import puede_registrar_cobro

from .caja import DelegacionCierreCaja, HabilitacionCaja, tiene_habilitacion_caja
from .evento_permisos import DelegacionPermisoEvento


class PermisosUnificadosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        usuarios = get_user_model()
        cls.direccion = usuarios.objects.create_user(username="permisos_direccion_ficticia")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.coordinacion = usuarios.objects.create_user(username="permisos_coordinacion_ficticia")
        cls.coordinacion.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))
        cls.secretaria = usuarios.objects.create_user(username="permisos_secretaria_ficticia")
        cls.secretaria.groups.add(Group.objects.get(name=SECRETARIAT))
        cls.docente = usuarios.objects.create_user(username="permisos_docente_ficticio")
        cls.docente.groups.add(Group.objects.get(name=TEACHER))
        cls.tecnico = usuarios.objects.create_user(
            username="permisos_tecnico_ficticio", is_staff=True, is_superuser=True,
        )

    def formulario(self, cuenta):
        respuesta = self.client.get(reverse("personal:permisos", args=[cuenta.pk]))
        self.assertEqual(respuesta.status_code, 200)
        return respuesta, respuesta.context["form_permisos"]["version"].value()

    def test_direccion_concede_y_revoca_docente_con_auditoria_en_un_envio(self):
        self.client.force_login(self.direccion)
        pagina, version = self.formulario(self.docente)
        self.assertContains(pagina, "Permisos de cuotas extraordinarias")
        ruta = reverse("personal:permisos", args=[self.docente.pk])
        conceder = self.client.post(ruta, {"version": version, "permisos": [
            "consultar_inscripciones", "crear_eventos", "aprobar_cierre_caja",
        ]})
        self.assertEqual(conceder.status_code, 302)
        docente = get_user_model().objects.get(pk=self.docente.pk)
        self.assertTrue(docente.has_perm("usuarios.consultar_inscripciones"))
        self.assertTrue(docente.has_perm("usuarios.crear_eventos"))
        self.assertTrue(puede_aprobar_cierre(docente))
        self.assertEqual(DelegacionCierreCaja.objects.filter(usuario=docente).count(), 1)
        self.assertEqual(DelegacionPermisoEvento.objects.filter(usuario=docente).count(), 1)
        self.assertEqual(LogEntry.objects.filter(object_id=str(docente.pk)).count(), 1)
        _, version = self.formulario(docente)
        self.assertEqual(self.client.post(ruta, {"version": version}).status_code, 302)
        docente = get_user_model().objects.get(pk=docente.pk)
        self.assertFalse(docente.has_perm("usuarios.consultar_inscripciones"))
        self.assertFalse(docente.has_perm("usuarios.crear_eventos"))
        self.assertFalse(puede_aprobar_cierre(docente))
        self.assertEqual(DelegacionCierreCaja.objects.filter(usuario=docente).count(), 2)
        self.assertEqual(DelegacionPermisoEvento.objects.filter(usuario=docente).count(), 2)
        self.assertEqual(LogEntry.objects.filter(object_id=str(docente.pk)).count(), 2)

    def test_caja_independiente_conserva_habilitaciones_y_no_revoca_otro_cobro(self):
        self.client.force_login(self.direccion)
        ruta = reverse("personal:permisos", args=[self.secretaria.pk])
        _, version = self.formulario(self.secretaria)
        respuesta = self.client.post(ruta, {"version": version, "permisos": [
            "caja_INSCRIPCION", "anulacion_INSCRIPCION", "caja_MENSUALIDAD",
        ]})
        self.assertEqual(respuesta.status_code, 302)
        cuenta = get_user_model().objects.get(pk=self.secretaria.pk)
        self.assertTrue(tiene_habilitacion_caja(cuenta, "INSCRIPCION"))
        self.assertTrue(tiene_habilitacion_caja(cuenta, "MENSUALIDAD"))
        self.assertEqual(HabilitacionCaja.objects.filter(usuario=cuenta, habilitada=True).count(), 2)
        _, version = self.formulario(cuenta)
        self.assertEqual(self.client.post(ruta, {"version": version, "permisos": [
            "caja_MENSUALIDAD",
        ]}).status_code, 302)
        cuenta = get_user_model().objects.get(pk=cuenta.pk)
        self.assertFalse(tiene_habilitacion_caja(cuenta, "INSCRIPCION"))
        self.assertTrue(tiene_habilitacion_caja(cuenta, "MENSUALIDAD"))

    def test_tecnico_no_puede_conceder_caja_cierres_eventos_ni_operarlos(self):
        self.client.force_login(self.tecnico)
        admin = self.client.get(reverse("admin:usuarios_usuario_change", args=[self.docente.pk]))
        self.assertEqual(admin.status_code, 200)
        self.assertContains(admin, reverse("personal:permisos", args=[self.docente.pk]))
        ruta = reverse("personal:permisos", args=[self.docente.pk])
        pagina, version = self.formulario(self.docente)
        self.assertContains(pagina, "Permisos institucionales")
        self.assertEqual(self.client.post(ruta, {"version": version, "permisos": ["aprobar_cierre_caja"]}).status_code, 400)
        self.assertEqual(self.client.post(ruta, {"version": version, "permisos": ["crear_eventos"]}).status_code, 400)
        self.assertEqual(self.client.post(ruta, {"version": version, "permisos": ["consultar_inscripciones"]}).status_code, 302)
        self.assertFalse(puede_aprobar_cierre(self.docente))
        self.assertFalse(puede_registrar_cobro(self.tecnico))
        self.assertEqual(DelegacionPermisoEvento.objects.count(), 0)
        self.assertEqual(DelegacionCierreCaja.objects.count(), 0)
        self.assertEqual(LogEntry.objects.filter(object_id=str(self.docente.pk)).count(), 1)

    def test_grupo_heredado_y_version_obsoleta_no_se_pueden_revocar(self):
        self.client.force_login(self.tecnico)
        pagina, version = self.formulario(self.direccion)
        self.assertContains(pagina, "Heredado del grupo")
        self.assertContains(pagina, 'value="consultar_caja_general" checked disabled')
        self.assertEqual(self.client.post(reverse("personal:permisos", args=[self.direccion.pk]), {
            "version": version, "permisos": ["consultar_caja_general"],
        }).status_code, 400)
        self.client.force_login(self.direccion)
        _, version = self.formulario(self.docente)
        Group.objects.get(name=TEACHER).permissions.add(Permission.objects.get(
            content_type__app_label="usuarios", codename="consultar_inscripciones",
        ))
        self.assertEqual(self.client.post(reverse("personal:permisos", args=[self.docente.pk]), {
            "version": version, "permisos": ["aprobar_cierre_caja"],
        }).status_code, 400)
        self.assertFalse(DelegacionCierreCaja.objects.exists())
        self.assertTrue(Group.objects.get(name=TEACHER).permissions.filter(codename="consultar_inscripciones").exists())
        self.client.force_login(self.coordinacion)
        self.assertEqual(self.client.post(reverse("personal:permisos", args=[self.docente.pk]), {
            "version": version, "permisos": ["crear_eventos"],
        }).status_code, 400)
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.get(reverse("personal:permisos", args=[self.direccion.pk])).status_code, 403)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.direccion)
        self.assertEqual(csrf.post(reverse("personal:permisos", args=[self.docente.pk]), {
            "version": version, "permisos": ["aprobar_cierre_caja"],
        }).status_code, 403)
        self.assertFalse(DelegacionCierreCaja.objects.exists())
