"""Regresiones de filtros sobre los participantes publicados, en base aislada."""
from io import BytesIO
from uuid import uuid4

from django.db import models
from django.test import TransactionTestCase
from django.urls import reverse
from openpyxl import load_workbook

from apps.academico.models import OfertaAcademica
from apps.estudiantes.models import EstudianteEncargado
from . import test_eventos as preparacion
from . import evento_services as servicios
from .evento_models import ParticipanteEvento
from .mensual_services import confirmar_pago_mensualidad
from .reportes_financieros import FiltrosFinancierosForm, construir_reporte


class FiltrosEventosTests(TransactionTestCase):
    serialized_rollback = True
    # Reutilizar solo preparación y helpers, sin duplicar las pruebas anteriores.
    setUp = preparacion.EventosTests.setUp
    datos = preparacion.EventosTests.datos
    obtener_datos = preparacion.EventosTests.obtener_datos
    registrar = preparacion.EventosTests.registrar
    cuota = preparacion.EventosTests.cuota
    evento = preparacion.EventosTests.evento
    publicar = preparacion.EventosTests.publicar
    aceptar = preparacion.EventosTests.aceptar
    habilitar = preparacion.EventosTests.habilitar
    pago = preparacion.EventosTests.pago

    def familia(self, ofertas, encargado_id=None):
        registros = []
        for oferta in ofertas:
            self.oferta = oferta
            registro = self.cuota().inscripcion
            relacion = registro.estudiante.encargado_principal
            encargado_id = encargado_id or relacion.encargado_id
            # Fixture aislada: varios hijos conservan un mismo encargado.
            models.QuerySet(model=EstudianteEncargado).filter(pk=relacion.pk).update(
                encargado_id=encargado_id,
            )
            registros.append(registro)
        return registros, encargado_id

    def reporte(self, filtros, apartado="recaudacion", actor=None):
        actor = actor or self.direccion
        form = FiltrosFinancierosForm(filtros, actor=actor, apartado=apartado)
        self.assertTrue(form.is_valid(), form.errors)
        return construir_reporte(actor=actor, apartado=apartado, filtros=form)

    def comprobar_formatos(self, filtros, esperado, referencias):
        self.client.force_login(self.direccion)
        for apartado in ("recaudacion", "cajeros"):
            for ruta in ("finanzas", "finanzas_imprimir"):
                respuesta = self.client.get(reverse("pagos:" + ruta, args=[apartado]), filtros)
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(dict(respuesta.context["datos"]["resumen"])["Cuotas extraordinarias / eventos"], esperado)
                self.assertIn("no-store", respuesta["Cache-Control"])
                for referencia, incluida in referencias:
                    if incluida:
                        self.assertContains(respuesta, referencia)
                    else:
                        self.assertNotContains(respuesta, referencia)
            respuesta = self.client.get(reverse("pagos:finanzas_excel", args=[apartado]), filtros)
            self.assertEqual(respuesta.status_code, 200)
            libro = load_workbook(BytesIO(respuesta.content))
            resumen = {fila[0]: fila[1] for fila in libro["Resumen"].iter_rows(min_row=9, max_col=2, values_only=True)}
            self.assertEqual(resumen["Cuotas extraordinarias / eventos"], esperado)
            valores = [c.value for hoja in libro for fila in hoja for c in fila]
            for referencia, incluida in referencias:
                self.assertEqual(valores.count(referencia), int(incluida))
            libro.close()

    def test_filtros_no_combinan_hijos_distintos_del_encargado(self):
        ofertas = OfertaAcademica.objects.filter(ciclo_escolar__anio=2027)
        primaria = ofertas.get(nivel__codigo="primaria", grado__codigo="primero")
        contador = ofertas.get(carrera__codigo="perito-contador", grado__codigo="cuarto")
        administracion = ofertas.get(carrera__codigo="perito-administracion", grado__codigo="quinto")
        self.familia([primaria, contador, administracion])
        evento = self.evento("ENCARGADO")
        self.publicar(evento)
        solicitud = evento.solicitudes.get()
        self.aceptar(solicitud)
        self.habilitar()
        pago = self.pago(solicitud)
        combinaciones = (
            {"nivel": primaria.nivel_id, "grado": contador.grado_id},
            {"jornada": primaria.jornada_id, "carrera": contador.carrera_id},
            {"nivel": contador.nivel_id, "jornada": contador.jornada_id,
             "carrera": contador.carrera_id, "grado": administracion.grado_id},
            {"carrera": administracion.carrera_id, "grado": contador.grado_id},
        )
        for combinacion in combinaciones:
            with self.subTest(filtros=combinacion):
                self.assertFalse(solicitud.participantes.filter(**{
                    "oferta_original__" + campo: valor for campo, valor in combinacion.items()
                }).exists())
                filtros = {"ciclo_escolar": evento.ciclo_id, "tipo": "EVENTO", **combinacion}
                for apartado, actor in (("recaudacion", self.direccion), ("cajeros", self.direccion), ("cajeros", self.caja)):
                    reporte = self.reporte(filtros, apartado, actor)
                    self.assertEqual(dict(reporte["resumen"])["Cuotas extraordinarias / eventos"], 0)
                    self.assertEqual(reporte["secciones"][-1]["filas"], [])
        self.comprobar_formatos(filtros, 0, [(pago.referencia, False)])

    def test_participantes_publicados_pago_unico_reversion_y_otros_conceptos(self):
        ofertas = OfertaAcademica.objects.filter(ciclo_escolar__anio=2027)
        original = ofertas.get(carrera__codigo="perito-contador", grado__codigo="cuarto")
        posterior = ofertas.get(nivel__codigo="primaria", grado__codigo="primero")
        registros, encargado = self.familia([original, original])
        evento = self.evento("ENCARGADO")
        self.publicar(evento)
        solicitud = evento.solicitudes.get()
        self.assertEqual(solicitud.participantes.count(), 2)
        self.aceptar(solicitud)
        self.habilitar()
        familiar = self.pago(solicitud)
        # Un nuevo hijo del encargado no se incorpora a la invitación ya publicada.
        self.familia([posterior], encargado)
        filtros = {"ciclo_escolar": evento.ciclo_id, "tipo": "EVENTO", **{
            campo: getattr(original, campo + "_id") for campo in ("nivel", "jornada", "carrera", "grado")
        }}
        for campos in (("nivel",), ("nivel", "jornada"), ("nivel", "jornada", "carrera", "grado")):
            datos = {k: v for k, v in filtros.items() if k in (*campos, "tipo", "ciclo_escolar")}
            for apartado in ("recaudacion", "cajeros"):
                reporte = self.reporte(datos, apartado)
                self.assertEqual(dict(reporte["resumen"])["Cuotas extraordinarias / eventos"], 50)
                self.assertEqual(len(reporte["secciones"][-1]["filas"]), 1)
        sin_invitacion = {"tipo": "EVENTO", "nivel": posterior.nivel_id, "grado": posterior.grado_id}
        self.assertEqual(dict(self.reporte(sin_invitacion)["resumen"])["Cuotas extraordinarias / eventos"], 0)
        # La oferta de la matrícula puede cambiar: se consulta el contexto publicado.
        participante = solicitud.participantes.get(estudiante=registros[0].estudiante)
        models.QuerySet(model=type(registros[0])).filter(pk=registros[0].pk).update(oferta_id=posterior.pk)
        participante.refresh_from_db()
        self.assertEqual(participante.oferta_original_id, original.pk)
        self.comprobar_formatos(filtros, 50, [(familiar.referencia, True)])
        # Otra modalidad, dos pagos del mismo importe: ambos se cuentan, sin DISTINCT monetario.
        individual = self.evento("ESTUDIANTE", ofertas=[original])
        self.publicar(individual)
        otra = individual.solicitudes.get()
        self.aceptar(otra)
        estudiante = self.pago(otra)
        self.assertEqual(dict(self.reporte(filtros)["resumen"])["Cuotas extraordinarias / eventos"], 100)
        for accion, actor in (("SOLICITAR", self.caja), ("APROBAR", self.direccion), ("EJECUTAR", self.caja)):
            servicios.anular(actor=actor, pago=familiar, accion=accion, motivo="Regresión aislada sin devolución física")
        for apartado in ("recaudacion", "cajeros", "anulaciones"):
            reporte = self.reporte(filtros, apartado)
            resumen = dict(reporte["resumen"])
            self.assertEqual(resumen["Cuotas extraordinarias / eventos"], 100)
            self.assertEqual(resumen["Eventos anulados"], 50)
            self.assertEqual(resumen["Neto total vigente"], 50)
            self.assertEqual(resumen["Entradas físicas registradas"], 100)
            self.assertEqual(resumen["Por conciliar institucional"], 50)
        self.comprobar_formatos({**filtros, "estado": "VIGENTE"}, 50,
                               [(familiar.referencia, False), (estudiante.referencia, True)])
        self.comprobar_formatos({**filtros, "estado": "ANULADO"}, 50,
                               [(familiar.referencia, True), (estudiante.referencia, False)])
        mensualidad = registros[1].mensualidades.get(mes=2)
        confirmar_pago_mensualidad(
            actor=self.caja, mensualidad=mensualidad, monto=mensualidad.importe_neto,
            confirmado=True, token_operacion=uuid4(),
        )
        sin_tipo = {k: v for k, v in filtros.items() if k != "tipo"}
        resumen = dict(self.reporte(sin_tipo)["resumen"])
        self.assertEqual(resumen["Inscripciones"], 1)  # La otra matrícula cambió de oferta en el fixture.
        self.assertEqual(resumen["Mensualidades"], mensualidad.importe_neto)
        self.assertEqual(resumen["Neto académico vigente"], 1 + mensualidad.importe_neto)
        self.assertEqual(resumen["Neto total vigente"], 51 + mensualidad.importe_neto)
        self.assertEqual(ParticipanteEvento.objects.filter(evento=evento).count(), 2)
