"""Cobro posterior de varias cuotas con datos ficticios y SQLite aislada."""

from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.personal_services import habilitar_caja_personal

from .caja_models import MovimientoCaja
from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import confirmar_pago_mensualidad, resumen_mensualidad
from .testing import asegurar_caja_general_pruebas, asegurar_jornada_pruebas


class CobroLoteMensualTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        asegurar_caja_general_pruebas()
        cls.direccion = get_user_model().objects.create_user(username="autoridad_lote_ficticia")
        cls.direccion.groups.add(Group.objects.get(name=DIRECTION))
        cls.registrador.groups.add(Group.objects.get(name=SECRETARIAT))
        cls.registrador.user_permissions.clear()
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.registrador.pk, habilitada=True)
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.registrador.pk,
                               habilitada=True, tipo_cobro="MENSUALIDAD")

    def setUp(self):
        super().setUp()
        asegurar_jornada_pruebas(actor=self.registrador)

    def _inscribir(self):
        respuesta = self.post_integrado(self.obtener_datos(
            modalidad_pago="TOTAL", codigo_personal="FICTICIO-05E-2027",
        ))
        self.assertEqual(respuesta.status_code, 200)
        inscripcion = Inscripcion.objects.get()
        self.assertEqual(inscripcion.estado, Inscripcion.Estado.INSCRITO)
        return inscripcion

    def _seleccionar(self, inscripcion, meses):
        ids = list(Mensualidad.objects.filter(inscripcion=inscripcion, mes__in=meses)
                   .order_by("mes").values_list("pk", flat=True))
        url = reverse("pagos:mensualidades_lote_cobrar", args=[inscripcion.pk])
        respuesta = self.client.get(url, {"mes": ids})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["filas"]), len(meses))
        return url, respuesta.context["form"]["revision"].value()

    def test_inscripcion_y_cobro_multiple_reimpresion_sin_duplicados(self):
        inscripcion = self._inscribir()
        antes = MovimientoCaja.objects.count()
        url, revision = self._seleccionar(inscripcion, (1, 3, 6))
        datos = {"revision": revision, "confirmar_cobro": "on", "origen_pago": "FAMILIA"}
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(PagoMensualidad.objects.count(), 3)
        self.assertEqual(MovimientoCaja.objects.count(), antes + 3)
        self.assertEqual(self.client.post(url, datos).url, respuesta.url)
        self.assertEqual(PagoMensualidad.objects.count(), 3)
        self.assertEqual(MovimientoCaja.objects.count(), antes + 3)
        for mes in (1, 3, 6):
            cuenta = Mensualidad.objects.get(inscripcion=inscripcion, mes=mes)
            self.assertEqual(resumen_mensualidad(cuenta)["saldo"], Decimal("0.00"))
        for mes in (2, 4):
            cuenta = Mensualidad.objects.get(inscripcion=inscripcion, mes=mes)
            self.assertGreater(resumen_mensualidad(cuenta)["saldo"], 0)
        recibo = self.client.get(respuesta.url)
        self.assertEqual(recibo.status_code, 200)
        for texto in ("Enero", "Marzo", "Junio", "Atendido por", "Copia Estudiante",
                      "Copia Colegio", "FICTICIO-05E-2027"):
            self.assertContains(recibo, texto)
        for texto in ("Acceso al sistema", "Origen del efectivo", "Aporte de familia", "Financiador:", "factura fiscal"):
            self.assertNotContains(recibo, texto)
        self.assertNotContains(recibo, "Contraseña temporal")
        self.assertEqual(PagoMensualidad.objects.count(), 3)
        self.client.force_login(self.ordinario)
        self.assertEqual(self.client.get(respuesta.url).status_code, 403)
        self.assertEqual(self.client.post(url, datos).status_code, 403)

    def test_importe_cambiado_y_error_intermedio_revierten_el_lote(self):
        inscripcion = self._inscribir()
        url, revision = self._seleccionar(inscripcion, (1, 2))
        datos = {"revision": revision, "confirmar_cobro": "on", "origen_pago": "FAMILIA"}
        antes = MovimientoCaja.objects.count()
        llamadas = 0

        def cobrar_con_fallo(**kwargs):
            nonlocal llamadas
            llamadas += 1
            if llamadas == 2:
                from django.core.exceptions import ValidationError
                raise ValidationError("Fallo ficticio en la segunda cuota")
            return confirmar_pago_mensualidad(**kwargs)

        with patch("apps.pagos.mensual_lote.confirmar_pago_mensualidad",
                   side_effect=cobrar_con_fallo):
            respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(PagoMensualidad.objects.count(), 0)
        self.assertEqual(MovimientoCaja.objects.count(), antes)
        self.assertContains(respuesta, "Fallo ficticio en la segunda cuota")

    def test_recibo_individual_usa_dos_copias_sin_credenciales(self):
        inscripcion = self._inscribir()
        url, revision = self._seleccionar(inscripcion, (1,))
        respuesta = self.client.post(url, {
            "revision": revision, "confirmar_cobro": "on", "origen_pago": "FAMILIA",
        })
        self.assertEqual(respuesta.status_code, 302)
        pago = PagoMensualidad.objects.get()
        recibo = self.client.get(reverse("pagos:mensualidad_comprobante",
                                        args=[pago.identificador]))
        self.assertEqual(recibo.status_code, 200)
        self.assertContains(recibo, "Copia Estudiante")
        self.assertContains(recibo, "Copia Colegio")
        self.assertNotContains(recibo, "Contraseña temporal")
        self.assertContains(recibo, "Comprobante de recepción", count=2)
        self.assertNotContains(recibo, "Acceso al sistema")
        self.assertNotContains(recibo, "Origen del efectivo")

    def test_estado_cuenta_enlaza_cobro_solo_con_permiso_y_cuotas_pendientes(self):
        inscripcion = self._inscribir()
        cuenta_url = reverse("pagos:estado_cuenta", args=[inscripcion.pk])
        cobro_url = reverse("pagos:mensualidades_lote_cobrar", args=[inscripcion.pk])
        antes = (PagoMensualidad.objects.count(), MovimientoCaja.objects.count())
        for tab in ("resumen", "pagos"):
            respuesta = self.client.get(cuenta_url, {"tab": tab})
            self.assertContains(respuesta, f'href="{cobro_url}">Cobrar mensualidades</a>')
        self.assertEqual(self.client.get(cobro_url).status_code, 200)
        self.assertEqual((PagoMensualidad.objects.count(), MovimientoCaja.objects.count()), antes)
        self.assertNotContains(self.client.get(reverse("pagos:estado_cuenta_imprimir", args=[inscripcion.pk])),
                               "Cobrar mensualidades")

        self.client.force_login(self.direccion)
        self.assertNotContains(self.client.get(cuenta_url), "Cobrar mensualidades")
        self.assertEqual(self.client.get(cobro_url).status_code, 403)
        self.client.force_login(self.ordinario)
        self.assertEqual(self.client.get(cuenta_url).status_code, 403)

        self.client.force_login(self.registrador)
        url, revision = self._seleccionar(inscripcion, tuple(range(1, 11)))
        self.assertEqual(self.client.post(url, {
            "revision": revision, "confirmar_cobro": "on", "origen_pago": "FAMILIA",
        }).status_code, 302)
        self.assertNotContains(self.client.get(cuenta_url), "Cobrar mensualidades")
