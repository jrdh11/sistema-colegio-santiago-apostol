"""Cinco escenarios agrupados de conteo físico, en SQLite aislada."""

from decimal import Decimal
from io import StringIO
from unittest.mock import patch
import uuid

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, models, transaction
from django.http import QueryDict
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.usuarios.personal_services import habilitar_caja_personal

from .caja_models import ArqueoCaja, DetalleDenominacionArqueo, JornadaCaja, MovimientoCaja
from .caja_services import abrir_caja, cerrar_caja, iniciar_arqueo_cierre, registrar_arqueo, resumen_jornada, solicitar_cierre_caja
from .denominaciones import DENOMINACIONES, DENOMINACIONES_HISTORICAS
from .models import PagoInscripcion
from .testing import cantidades_para_arqueo_pruebas


class ArqueoDenominacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        for atributo, rol in (
            ("direccion", DIRECTION), ("caja", SECRETARIAT),
            ("coordinacion", ACADEMIC_COORDINATION), ("sin_habilitacion", SECRETARIAT),
        ):
            cuenta = get_user_model().objects.create_user(username=f"denominacion_ficticia_{atributo}")
            cuenta.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, cuenta)
        cls.tecnico = get_user_model().objects.create_superuser(username="denominacion_tecnica_ficticia")
        habilitar_caja_personal(
            actor=cls.direccion, objetivo_pk=cls.caja.pk,
            habilitada=True, tipo_cobro="INSCRIPCION",
        )

    def abrir(self, monto="0.00"):
        return abrir_caja(
            actor=self.caja, fondo_inicial=monto,
            token_operacion=uuid.uuid4(), confirmado=True,
        )[0]

    def contar(self, jornada, desglose, **cambios):
        datos = {
            "actor": self.caja, "jornada": jornada, "desglose": desglose,
            "token_operacion": uuid.uuid4(), "confirmado": True,
        }
        datos.update(cambios)
        return registrar_arqueo(**datos)

    def test_calculo_exacto_nueve_denominaciones(self):
        jornada = self.abrir("386.75")
        cantidades = {denominacion.campo: 1 for denominacion in DENOMINACIONES}
        arqueo, creado = self.contar(jornada, cantidades)
        self.assertTrue(creado)
        self.assertEqual(arqueo.total_contado, Decimal("386.75"))
        self.assertEqual(arqueo.efectivo_esperado, Decimal("386.75"))
        self.assertEqual(arqueo.diferencia, Decimal("0.00"))
        detalles = DetalleDenominacionArqueo.objects.filter(arqueo=arqueo)
        self.assertEqual(detalles.count(), 9)
        self.assertEqual(
            sum((detalle.denominacion * detalle.cantidad for detalle in detalles), Decimal("0.00")),
            arqueo.total_contado,
        )
        self.assertEqual(set(detalles.filter(denominacion=Decimal("1.00")).values_list("tipo", flat=True)), {"MONEDA"})
        self.assertEqual(
            sum((detalle.denominacion * detalle.cantidad for detalle in detalles if detalle.tipo == "BILLETE"), Decimal("0.00")),
            Decimal("385.00"),
        )
        self.assertEqual(
            sum((detalle.denominacion * detalle.cantidad for detalle in detalles if detalle.tipo == "MONEDA"), Decimal("0.00")),
            Decimal("1.75"),
        )
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "EN_ARQUEO")
        self.assertEqual(MovimientoCaja.objects.count(), 0)
        self.assertEqual(PagoInscripcion.objects.count(), 0)

    def test_cantidades_invalidas_y_campos_arbitrarios_rechazados_por_servidor(self):
        jornada = self.abrir()
        invalidas = (-1, "-1", "1.5", "1.0", "1e2", True, False, 1.0, Decimal("1"), "1000000001")
        for valor in invalidas:
            with self.subTest(valor=repr(valor)), self.assertRaises(ValidationError):
                self.contar(jornada, {"billete_200": valor})
        for extra in ({"billete_500": 1}, {"total_contado": "0.00"}, {"denominacion": "200"}, {"moneda_002": 1}):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                self.contar(jornada, extra)
        repetido = QueryDict("billete_5=1&billete_5=2")
        with self.assertRaises(ValidationError):
            self.contar(jornada, repetido)
        iniciar_arqueo_cierre(actor=self.caja, jornada=jornada, confirmado=True)
        self.client.force_login(self.caja)
        url = reverse("pagos:caja_arqueo", args=[jornada.pk])
        respuesta = self.client.get(url)
        token = respuesta.context["form"]["token_operacion"].value()
        for valor in ("-1", "1.5", "1.0", "1e2"):
            with self.subTest(post=valor):
                respuesta = self.client.post(url, {"token_operacion": token, "confirmado": "on", "billete_200": valor})
                self.assertEqual(respuesta.status_code, 200)
                self.assertTrue(respuesta.context["form"].errors)
        inyectado = self.client.post(url, {"token_operacion": token, "confirmado": "on", "total_contado": "0.00"})
        self.assertEqual(inyectado.status_code, 200)
        self.assertTrue(inyectado.context["form"].non_field_errors())
        self.assertFalse(ArqueoCaja.objects.exists())
        self.assertFalse(DetalleDenominacionArqueo.objects.exists())
        for retirada in ("billete_1", "moneda_010", "moneda_005", "moneda_001"):
            with self.subTest(retirada=retirada), self.assertRaises(ValidationError):
                self.contar(jornada, {retirada: 1})
            respuesta = self.client.post(url, {"token_operacion": token, "confirmado": "on", retirada: "1"})
            self.assertEqual(respuesta.status_code, 200)
            self.assertContains(respuesta, "campos no permitidos")
        vacio, _ = self.contar(jornada, {"billete_5": "", "moneda_025": None})
        self.assertEqual(vacio.total_contado, Decimal("0.00"))
        self.assertEqual(DetalleDenominacionArqueo.objects.filter(arqueo=vacio, cantidad=0).count(), 9)

    def test_detalle_total_atomicidad_idempotencia_e_inmutabilidad(self):
        jornada = self.abrir("100.00")
        guardar = DetalleDenominacionArqueo.save
        contador = {"filas": 0}

        def fallar_tras_detalle(detalle, *args, **kwargs):
            resultado = guardar(detalle, *args, **kwargs)
            contador["filas"] += 1
            if contador["filas"] == 3:
                raise RuntimeError("Fallo ficticio tras guardar el tercer detalle")
            return resultado

        with patch.object(DetalleDenominacionArqueo, "save", new=fallar_tras_detalle):
            with self.assertRaises(RuntimeError):
                self.contar(jornada, {"billete_100": 1})
        self.assertEqual(contador["filas"], 3)
        self.assertEqual(ArqueoCaja.objects.count(), 0)
        self.assertEqual(DetalleDenominacionArqueo.objects.count(), 0)
        jornada.refresh_from_db()
        self.assertEqual(jornada.estado, "ABIERTA")
        token = uuid.uuid4()
        arqueo, _ = self.contar(jornada, {"billete_100": 1}, token_operacion=token)
        repetido, creado = self.contar(jornada, {"billete_100": "1"}, token_operacion=token)
        self.assertFalse(creado)
        self.assertEqual(repetido.pk, arqueo.pk)
        with self.assertRaises(ValidationError):
            self.contar(jornada, {"billete_50": 2}, token_operacion=token)
        self.assertEqual(ArqueoCaja.objects.count(), 1)
        self.assertEqual(DetalleDenominacionArqueo.objects.count(), 9)
        detalle = DetalleDenominacionArqueo.objects.filter(arqueo=arqueo, tipo="BILLETE", denominacion=100).get()
        detalle.cantidad = 2
        with self.assertRaises(ValidationError):
            detalle.save()
        with self.assertRaises(ValidationError):
            detalle.delete()
        with self.assertRaises(ValidationError):
            DetalleDenominacionArqueo.objects.filter(pk=detalle.pk).update(cantidad=2)
        with self.assertRaises(ValidationError):
            DetalleDenominacionArqueo.objects.filter(pk=detalle.pk).delete()
        with self.assertRaises(ValidationError):
            DetalleDenominacionArqueo.objects.bulk_create([])
        arqueo.total_contado = Decimal("1.00")
        with self.assertRaises(ValidationError):
            arqueo.save()
        for cantidad_invalida in (-1, Decimal("1.5")):
            with self.subTest(sql_cantidad=cantidad_invalida), self.assertRaises(IntegrityError), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE pagos_detalledenominacionarqueo SET cantidad=%s WHERE id=%s",
                        [cantidad_invalida, detalle.pk],
                    )
        with self.assertRaises(IntegrityError), transaction.atomic():
            duplicado = DetalleDenominacionArqueo(arqueo=arqueo, tipo="BILLETE", denominacion=100, cantidad=1)
            models.Model.save(duplicado, force_insert=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            invalido = DetalleDenominacionArqueo(arqueo=arqueo, tipo="BILLETE", denominacion=Decimal("0.50"), cantidad=1)
            models.Model.save(invalido, force_insert=True)
        detalle.refresh_from_db()
        self.assertEqual(detalle.cantidad, 1)
        arqueo.refresh_from_db()
        self.assertEqual(arqueo.total_contado, Decimal("100.00"))

    def test_arqueo_historico_sin_desglose_y_nuevas_versiones_conservadas(self):
        jornada = self.abrir("50.00")
        # Simula exclusivamente una fila anterior a la actualización, sin
        # fabricar detalles ni ofrecer una entrada operativa de total manual.
        historico = ArqueoCaja(
            jornada=jornada, version=1, token_operacion=uuid.uuid4(), contado_por=self.caja,
            total_contado=Decimal("50.00"), fondo_inicial=Decimal("50.00"),
            ingresos_brutos=Decimal("0.00"), importe_reversiones=Decimal("0.00"),
            neto_academico=Decimal("0.00"), por_conciliar=Decimal("0.00"),
            efectivo_esperado=Decimal("50.00"), diferencia=Decimal("0.00"),
        )
        models.Model.save(historico, force_insert=True)
        anterior = ArqueoCaja.objects.filter(pk=historico.pk).values().get()
        self.assertFalse(DetalleDenominacionArqueo.objects.filter(arqueo=historico).exists())
        self.client.force_login(self.direccion)
        url = reverse("pagos:caja_reporte", args=[jornada.pk])
        reporte = self.client.get(url)
        self.assertEqual(reporte.status_code, 200)
        self.assertContains(reporte, "50.00")
        self.assertContains(reporte, "Arqueo histórico sin desglose por denominaciones.")
        primero, _ = self.contar(jornada, {"billete_50": 1})
        segundo, _ = self.contar(jornada, {"billete_20": 2, "billete_10": 1})
        self.assertEqual((primero.version, segundo.version), (2, 3))
        self.assertEqual(ArqueoCaja.objects.filter(pk=historico.pk).values().get(), anterior)
        self.assertEqual(DetalleDenominacionArqueo.objects.filter(arqueo=primero, cantidad=1).count(), 1)
        self.assertFalse(DetalleDenominacionArqueo.objects.filter(arqueo=historico).exists())
        with self.assertRaises(ValidationError):
            DetalleDenominacionArqueo.objects.create(arqueo=historico, tipo="BILLETE", denominacion=50, cantidad=1)
        with self.assertRaises(ValidationError):
            solicitar_cierre_caja(actor=self.caja, jornada=jornada, confirmado=True,
                arqueo_revisado=primero.identificador, token_operacion=uuid.uuid4())
        solicitud, _ = solicitar_cierre_caja(actor=self.caja, jornada=jornada, confirmado=True,
            arqueo_revisado=segundo.identificador, token_operacion=uuid.uuid4())
        cerrada = cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            arqueo_revisado=segundo.identificador, solicitud=solicitud.identificador)
        self.assertEqual(cerrada.arqueo_cierre_id, segundo.pk)
        self.assertEqual(ArqueoCaja.objects.count(), 3)
        self.assertEqual(DetalleDenominacionArqueo.objects.count(), 18)
        self.assertEqual(ArqueoCaja.objects.filter(pk=historico.pk).values().get(), anterior)

    def test_centavos_no_representables_y_desglose_historico_intacto(self):
        jornada = self.abrir("387.91")
        historico = ArqueoCaja(
            jornada=jornada, version=1, token_operacion=uuid.uuid4(), contado_por=self.caja,
            total_contado=Decimal("387.91"), fondo_inicial=Decimal("387.91"),
            ingresos_brutos=Decimal("0.00"), importe_reversiones=Decimal("0.00"),
            neto_academico=Decimal("0.00"), por_conciliar=Decimal("0.00"),
            efectivo_esperado=Decimal("387.91"), diferencia=Decimal("0.00"),
        )
        models.Model.save(historico, force_insert=True)
        for denominacion in DENOMINACIONES_HISTORICAS:
            models.Model.save(DetalleDenominacionArqueo(
                arqueo=historico, tipo=denominacion.tipo, denominacion=denominacion.valor, cantidad=1,
            ), force_insert=True)
        anterior = ArqueoCaja.objects.filter(pk=historico.pk).values().get()
        self.assertEqual(historico.validar_desglose(exigir=True)["moneda_001"], 1)
        self.assertEqual(historico.totales_denominaciones["total"], Decimal("387.91"))
        self.assertEqual(sum(len(grupo["filas"]) for grupo in historico.grupos_denominaciones), 13)
        DetalleDenominacionArqueo.objects.get(arqueo=historico, tipo="BILLETE", denominacion=1).full_clean()
        repetido, creado = self.contar(jornada, {d.campo: 1 for d in DENOMINACIONES_HISTORICAS},
                                       token_operacion=historico.token_operacion)
        self.assertFalse(creado)
        self.assertEqual(repetido.pk, historico.pk)
        with self.assertRaises(ValidationError):
            self.contar(jornada, {"billete_200": 1, "billete_100": 1,
                                  "billete_50": 1, "billete_20": 1,
                                  "billete_10": 1, "billete_5": 1,
                                  "moneda_1": 1, "moneda_050": 1, "moneda_025": 1})
        nuevo, _ = self.contar(jornada, {d.campo: 1 for d in DENOMINACIONES},
                               observaciones="Los Q1.16 restantes no son representables con las denominaciones actuales.")
        self.assertEqual((nuevo.total_contado, nuevo.efectivo_esperado, nuevo.diferencia),
                         (Decimal("386.75"), Decimal("387.91"), Decimal("-1.16")))
        self.assertEqual(ArqueoCaja.objects.filter(pk=historico.pk).values().get(), anterior)
        self.assertEqual(DetalleDenominacionArqueo.objects.filter(arqueo=historico).count(), 13)
        self.assertEqual(DetalleDenominacionArqueo.objects.filter(arqueo=nuevo).count(), 9)

    def test_permisos_csrf_cierre_separado_y_reporte_institucional(self):
        jornada = self.abrir("25.50")
        for actor in (self.coordinacion, self.sin_habilitacion, self.tecnico):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                self.contar(jornada, cantidades_para_arqueo_pruebas("25.50"), actor=actor)
        with self.assertRaises(PermissionDenied):
            self.contar(jornada, {"billete_20": 1, "billete_5": 1, "moneda_050": 1}, actor=self.direccion)
        propio, _ = self.contar(jornada, {"billete_20": 1, "billete_5": 1, "moneda_050": 1}, actor=self.caja)
        with self.assertRaises(ValidationError):
            cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True, arqueo_revisado=propio.identificador)
        url = reverse("pagos:caja_arqueo", args=[jornada.pk])
        self.client.force_login(self.caja)
        formulario = self.client.get(url).context["form"]
        self.assertNotIn("total_contado", formulario.fields)
        self.assertEqual(len([campo for campo in formulario.fields if campo.startswith(("billete_", "moneda_"))]), 9)
        seguro = Client(enforce_csrf_checks=True)
        seguro.force_login(self.caja)
        datos = {
            "token_operacion": formulario["token_operacion"].value(), "confirmado": "on",
            **cantidades_para_arqueo_pruebas("25.50"),
        }
        self.assertEqual(seguro.post(url, datos).status_code, 403)
        recibido = self.client.post(url, datos)
        self.assertEqual(recibido.status_code, 302, recibido.context["form"].errors if recibido.status_code == 200 else None)
        vigente = ArqueoCaja.objects.latest("version")
        self.assertEqual(vigente.total_contado, Decimal("25.50"))
        self.assertEqual(vigente.contado_por_id, self.caja.pk)
        for actor in (self.caja, self.tecnico):
            with self.subTest(cierre=actor.pk), self.assertRaises(PermissionDenied):
                cerrar_caja(actor=actor, jornada=jornada, confirmado=True, arqueo_revisado=vigente.identificador)
        self.client.force_login(self.direccion)
        revision = self.client.get(reverse("pagos:caja_revision", args=[jornada.pk]))
        self.assertEqual(revision.status_code, 200)
        self.assertContains(revision, "25.50")
        solicitud, _ = solicitar_cierre_caja(actor=self.caja, jornada=jornada, confirmado=True,
            arqueo_revisado=vigente.identificador, token_operacion=uuid.uuid4())
        cerrada = cerrar_caja(actor=self.direccion, jornada=jornada, confirmado=True,
            arqueo_revisado=vigente.identificador, solicitud=solicitud.identificador)
        evidencia = cerrada.resumen_cierre["arqueo"]["denominaciones"]
        self.assertEqual(len(evidencia), 9)
        self.assertEqual(
            sum((Decimal(fila["denominacion"]) * fila["cantidad"] for fila in evidencia), Decimal("0.00")),
            Decimal("25.50"),
        )
        resumen = resumen_jornada(actor=self.direccion, jornada=cerrada)
        self.assertEqual(resumen["efectivo_esperado"], Decimal("25.50"))
        self.assertEqual(resumen["ingresos_brutos"], Decimal("0.00"))
        reporte = self.client.get(reverse("pagos:caja_reporte", args=[jornada.pk]))
        self.assertEqual(reporte.status_code, 200)
        self.assertTemplateUsed(reporte, "includes/encabezado_institucional.html")
        self.assertContains(reporte, "25.50")
        self.assertContains(reporte, "Billetes")
        self.assertContains(reporte, "Monedas")
        self.assertContains(reporte, self.caja.username)
        self.assertContains(reporte, "Aprobado por supervisor")
        self.assertIn("no-store", reporte.headers["Cache-Control"])
        self.assertEqual(MovimientoCaja.objects.count(), 0)
        request = RequestFactory().get("/admin/")
        request.user = self.tecnico
        administrador = admin.site._registry[DetalleDenominacionArqueo]
        self.assertFalse(administrador.has_add_permission(request))
        self.assertFalse(administrador.has_change_permission(request))
        self.assertFalse(administrador.has_delete_permission(request))
