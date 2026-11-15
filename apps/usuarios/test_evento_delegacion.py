"""Pruebas focalizadas CSA-EVE-01; solo se ejecutan en la BD temporal de Django."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.pagos import evento_policy
from apps.usuarios.evento_permisos import DelegacionPermisoEvento
from apps.usuarios.personal_services import delegar_evento_personal


class DelegacionEventosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        usuario = get_user_model()

        def crear(nombre, rol):
            cuenta = usuario.objects.create_user(
                username="evento_permiso_ficticio_" + nombre,
                password="ClaveFicticia#2027",
                is_active=True,
            )
            cuenta.groups.add(Group.objects.get(name=rol))
            return cuenta

        cls.direccion = crear("direccion", DIRECTION)
        cls.coordinacion = crear("coordinacion", ACADEMIC_COORDINATION)
        cls.secretaria = crear("secretaria", SECRETARIAT)

    def recargar(self, cuenta):
        # Evita la caché de has_perm en las instancias de usuario.
        return get_user_model().objects.get(pk=cuenta.pk)

    def test_otorgar_revocar_y_auditar_permiso_individual(self):
        self.assertFalse(evento_policy.crear(self.recargar(self.coordinacion)))
        cuenta, registro = delegar_evento_personal(
            actor=self.direccion, objetivo_pk=self.coordinacion.pk,
            codigo="crear_eventos", habilitada=True,
        )
        self.assertEqual(cuenta.pk, self.coordinacion.pk)
        self.assertTrue(registro.habilitada)
        self.assertEqual(registro.autorizado_por_id, self.direccion.pk)
        self.assertTrue(evento_policy.crear(self.recargar(self.coordinacion)))
        self.assertTrue(evento_policy.consultar(self.recargar(self.coordinacion)))
        self.assertFalse(evento_policy.editar(self.recargar(self.coordinacion)))
        self.assertFalse(evento_policy.publicar(self.recargar(self.coordinacion)))

        _, revocacion = delegar_evento_personal(
            actor=self.direccion, objetivo_pk=self.coordinacion.pk,
            codigo="crear_eventos", habilitada=False,
        )
        self.assertFalse(revocacion.habilitada)
        self.assertFalse(evento_policy.crear(self.recargar(self.coordinacion)))
        self.assertEqual(
            list(DelegacionPermisoEvento.objects.filter(
                usuario=self.coordinacion, codigo="crear_eventos"
            ).order_by("pk").values_list("habilitada", flat=True)),
            [True, False],
        )

    def test_sin_autoasignacion_y_sin_autorizacion_de_secretaria(self):
        self.assertFalse(evento_policy.crear(self.recargar(self.secretaria)))
        with self.assertRaises(PermissionDenied):
            delegar_evento_personal(
                actor=self.secretaria, objetivo_pk=self.coordinacion.pk,
                codigo="crear_eventos", habilitada=True,
            )
        with self.assertRaises(PermissionDenied):
            delegar_evento_personal(
                actor=self.direccion, objetivo_pk=self.direccion.pk,
                codigo="crear_eventos", habilitada=True,
            )
        self.assertEqual(DelegacionPermisoEvento.objects.count(), 0)

    def test_no_duplicar_decision_identica(self):
        delegar_evento_personal(
            actor=self.direccion, objetivo_pk=self.coordinacion.pk,
            codigo="publicar_eventos", habilitada=True,
        )
        _, segundo = delegar_evento_personal(
            actor=self.direccion, objetivo_pk=self.coordinacion.pk,
            codigo="publicar_eventos", habilitada=True,
        )
        self.assertIsNone(segundo)
        self.assertEqual(DelegacionPermisoEvento.objects.count(), 1)

    def test_gestion_desde_detalle_y_post_protegido(self):
        self.client.force_login(self.direccion)
        detalle = self.client.get(reverse("personal:detalle", args=[self.coordinacion.pk]))
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, "Permisos de cuotas extraordinarias")

        ruta = reverse("personal:eventos", args=[self.coordinacion.pk])
        respuesta = self.client.post(ruta, {
            "codigo": "crear_eventos", "accion": "HABILITAR",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(evento_policy.crear(self.recargar(self.coordinacion)))

        respuesta = self.client.post(ruta, {
            "codigo": "crear_eventos", "accion": "REVOCAR",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(evento_policy.crear(self.recargar(self.coordinacion)))

        self.client.force_login(self.secretaria)
        self.assertEqual(self.client.post(ruta, {
            "codigo": "crear_eventos", "accion": "HABILITAR",
        }).status_code, 403)
        self.assertFalse(evento_policy.crear(self.recargar(self.coordinacion)))
