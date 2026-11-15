"""Visibilidad de Caja General con identidades y dinero ficticios en base aislada."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from apps.core.role_catalog import DIRECTION, SECRETARIAT, TEACHER
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal

from .caja_models import MovimientoCaja
from .caja_services import movimientos_visibles, reportes_rango, resumen_jornada
from .testing import asegurar_jornada_pruebas, verificar_base_aislada_pruebas


class VisibilidadCajaTests(RegistroHTTPBase):
    @classmethod
    def setUpClass(cls):
        verificar_base_aislada_pruebas()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.direccion = get_user_model().objects.create_user(username="direccion_visibilidad_ficticia")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.cajero = get_user_model().objects.create_user(username="cajero_ficticio_caja")
        cls.cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        cls.otro_cajero = get_user_model().objects.create_user(username="otro_cajero_ficticio")
        cls.otro_cajero.groups.add(Group.objects.get(name=SECRETARIAT))
        for cajero in (cls.cajero, cls.otro_cajero):
            habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cajero.pk,
                                    habilitada=True, tipo_cobro="INSCRIPCION")

    def setUp(self):
        super().setUp()
        self.client.force_login(self.cajero)
        self.jornada = asegurar_jornada_pruebas(actor=self.cajero)
        primero = self.post_integrado(self.obtener_datos(nombres="Primera persona ficticia"))
        self.assertIn(primero.status_code, (200, 302))
        self.client.force_login(self.otro_cajero)
        segundo = self.post_integrado(self.obtener_datos(nombres="Segunda persona ficticia"))
        self.assertIn(segundo.status_code, (200, 302))
        self.client.force_login(self.cajero)

    def test_cajero_ve_solo_sus_ingresos_de_hoy_y_saldo_operativo_compartido(self):
        propio = resumen_jornada(actor=self.cajero, jornada=self.jornada)
        ajeno = resumen_jornada(actor=self.otro_cajero, jornada=self.jornada)
        institucional = resumen_jornada(actor=self.direccion, jornada=self.jornada)
        self.assertEqual(propio["ingresos_brutos"], ajeno["ingresos_brutos"])
        self.assertEqual(institucional["ingresos_brutos"], propio["ingresos_brutos"] + ajeno["ingresos_brutos"])
        self.assertEqual(propio["mis_ingresos_dia"], propio["ingresos_inscripcion"])
        self.assertEqual(propio["efectivo_esperado"], institucional["efectivo_esperado"])
        self.assertEqual(len(propio["movimientos"]), 1)
        self.assertEqual(movimientos_visibles(self.cajero).count(), 1)
        self.assertEqual(len(propio["desglose_cajeros"]), 1)
        self.assertEqual(propio["desglose_cajeros"][0]["user_id"], self.cajero.pk)
        self.assertEqual(propio["snapshot_cierre"], {})

        estado = self.client.get(reverse("pagos:caja_estado"))
        self.assertContains(estado, "Mis ingresos del día")
        self.assertNotContains(estado, "Ingresos de la jornada")
        self.assertNotContains(estado, "Reportes</a>")
        movimientos = self.client.get(reverse("pagos:caja_movimientos"))
        self.assertEqual(movimientos.status_code, 200)
        self.assertEqual(len(movimientos.context["page_obj"]), 1)
        reporte_propio = self.client.get(reverse("pagos:caja_reporte", args=[self.jornada.pk]))
        self.assertEqual(reporte_propio.status_code, 200)
        referencia_ajena = MovimientoCaja.objects.get(recibido_por=self.otro_cajero).referencia
        self.assertNotContains(reporte_propio, referencia_ajena)
        self.assertNotContains(movimientos, referencia_ajena)
        self.assertEqual(len(reporte_propio.context["arqueos"]), 0)
        self.assertEqual(self.client.get(reverse("pagos:caja_reporte_intervalo")).status_code, 403)
        self.assertEqual(self.client.get(reverse("pagos:caja_imprimir_cierre", args=[self.jornada.pk])).status_code, 403)
        with self.assertRaises(PermissionDenied):
            reportes_rango(actor=self.cajero, desde=timezone.localdate(), hasta=timezone.localdate())

    def test_direccion_conserva_reporte_consolidado_y_aprobador_no_gana_consulta_global(self):
        self.client.force_login(self.direccion)
        estado = self.client.get(reverse("pagos:caja_estado"))
        self.assertContains(estado, "Ingresos de la jornada")
        self.assertEqual(len(estado.context["resumen"]["desglose_cajeros"]), 2)
        self.assertEqual(len(estado.context["resumen"]["movimientos"]), 2)
        reporte = self.client.get(reverse("pagos:caja_reporte_intervalo"))
        self.assertEqual(reporte.status_code, 200)
        self.assertContains(reporte, "Acumulados del período consultado")
        self.assertEqual(reporte.context["resultado"]["totales"]["ingresos_brutos"],
                         estado.context["resumen"]["ingresos_brutos"])

        supervisor = get_user_model().objects.create_user(username="supervisor_ficticio_caja")
        supervisor.groups.add(Group.objects.get(name=TEACHER))
        supervisor.user_permissions.add(Permission.objects.get(
            content_type__app_label="usuarios", codename="aprobar_cierre_caja"))
        self.client.force_login(supervisor)
        self.assertEqual(self.client.get(reverse("pagos:caja_reporte_intervalo")).status_code, 403)
        self.assertEqual(len(resumen_jornada(actor=supervisor, jornada=self.jornada)["movimientos"]), 0)
