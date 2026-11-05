"""Navegación agrupada con las autorizaciones y consultas originales."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal


class NavegacionAgrupadaTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for nombre, rol in (("direccion", DIRECTION), ("coordinacion", ACADEMIC_COORDINATION),
                            ("secretaria", SECRETARIAT)):
            actor = get_user_model().objects.create_user(username="ux02_" + nombre)
            actor.groups.add(Group.objects.get(name=rol))
            setattr(cls, nombre, actor)
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.secretaria.pk,
                               habilitada=True, tipo_cobro="INSCRIPCION", permitir_anulaciones=True)

    def test_estado_cuenta_y_eventos_respetan_los_roles(self):
        ruta_cuenta = reverse("pagos:estado_cuenta_inicio")
        ruta_eventos = reverse("pagos:eventos")
        for actor, cuenta in ((self.direccion, True), (self.coordinacion, False),
                              (self.secretaria, True)):
            with self.subTest(actor=actor.username):
                self.client.force_login(actor)
                inicio = self.client.get(reverse("core:dashboard"))
                self.assertEqual(inicio.status_code, 200)
                self.assertContains(inicio, "Estado de Cuenta")
                self.assertEqual(self.client.get(ruta_cuenta).status_code, 200 if cuenta else 403)
                eventos = self.client.get(ruta_eventos)
                self.assertEqual(eventos.status_code, 200)
                self.assertContains(eventos, 'aria-label="Estado de Cuenta"')
                self.assertContains(eventos, 'aria-current="page">Cuotas extraordinarias')
                self.assertEqual(ruta_cuenta in eventos.content.decode(), cuenta)
        self.client.force_login(self.ordinario)
        self.assertEqual(self.client.get(ruta_cuenta).status_code, 403)
        self.assertEqual(self.client.get(ruta_eventos).status_code, 403)
        solo_matricula = get_user_model().objects.create_user(username="ux02_solo_matricula")
        solo_matricula.groups.add(Group.objects.get(name=SECRETARIAT))
        habilitar_caja_personal(actor=self.direccion, objetivo_pk=solo_matricula.pk,
                               habilitada=True, tipo_cobro="INSCRIPCION")
        self.client.force_login(self.registrador)
        registro = self.registrar()
        self.client.force_login(solo_matricula)
        resumen = self.client.get(reverse("pagos:estado_cuenta", args=[registro.pk]))
        self.assertEqual(resumen.status_code, 200)
        self.assertContains(resumen, "Saldo de inscripción")
        self.assertNotContains(resumen, "No hay resultados para los filtros seleccionados")

    def test_correcciones_y_anulaciones_comparten_menu_sin_ampliar_acceso(self):
        for actor in (self.direccion, self.coordinacion, self.secretaria):
            with self.subTest(actor=actor.username):
                self.client.force_login(actor)
                respuesta = self.client.get(reverse("correcciones:bandeja"))
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, 'aria-label="Correcciones y Anulaciones"')
                self.assertContains(respuesta, 'aria-current="page">Correcciones')
                self.assertEqual(self.client.get(reverse("pagos:anulaciones")).status_code,
                                 403 if actor == self.coordinacion else 200)

    def test_reportes_conservan_filtros_y_consultas_anteriores(self):
        registro = self.registrar(nombres="Estudiante UX02")
        self.client.force_login(self.direccion)
        filtros = {"ciclo_escolar": "2027", "nivel": str(self.oferta.nivel_id)}
        reporte = self.client.get(reverse("inscripciones:reportes"), filtros)
        self.assertEqual(reporte.status_code, 200)
        self.assertContains(reporte, 'aria-current="page">Inscripciones')
        self.assertContains(reporte, "ciclo_escolar=2027")
        financiero = self.client.get(reverse("pagos:finanzas_inicio"), filtros, follow=True)
        self.assertEqual(financiero.status_code, 200)
        self.assertContains(financiero, 'aria-current="page">Financieros')
        self.assertContains(financiero, "nivel=" + str(self.oferta.nivel_id))
        buscador = self.client.get(reverse("pagos:estado_cuenta_inicio"), {"q": "Estudiante UX02", "tab": "resumen"})
        self.assertEqual(buscador.status_code, 200)
        self.assertContains(buscador, reverse("pagos:estado_cuenta", args=[registro.pk]))
        self.assertEqual(buscador.context["page_obj"].paginator.count, 1)
        cuenta = self.client.get(reverse("pagos:estado_cuenta", args=[registro.pk]), {"tab": "pagos"})
        self.assertEqual(cuenta.status_code, 200)
        self.assertContains(cuenta, "Historial financiero")
        self.assertNotContains(cuenta, "Mensualidades y suspensiones")
        self.assertEqual(self.client.get(reverse("pagos:estado_cuenta_excel", args=[registro.pk])).status_code, 200)
        self.client.force_login(self.coordinacion)
        self.assertEqual(self.client.get(reverse("pagos:finanzas_inicio")).status_code, 403)
