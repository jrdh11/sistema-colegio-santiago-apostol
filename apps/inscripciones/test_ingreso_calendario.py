"""Seis garantías de CSA-INS-02; datos y fotografías exclusivamente temporales."""
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.academico.models import CicloEscolar, OfertaAcademica, TarifaAcademica
from apps.correcciones.services import crear_solicitud, aprobar_solicitud
from apps.estudiantes.models import Estudiante
from apps.pagos.models import PagoInscripcion
from apps.pagos.testing_historico import pago_inscripcion_historico as confirmar_pago
from apps.pagos.testing import asegurar_jornada_pruebas
from apps.usuarios.personal_services import habilitar_caja_personal
from .forms import InscripcionPagoForm, PreinscripcionForm
from .ingreso import fecha_local, validar_formalizacion
from .models import Inscripcion
from apps.pagos.testing_historico import preinscripcion_historica as registrar_preinscripcion
from .test_http import RegistroHTTPBase, imagen_ficticia


class IngresoCalendarioTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.direccion = get_user_model().objects.create_user(username="direccion_ingreso_ficticia")
        cls.direccion.groups.add(Group.objects.get(name="Dirección"))
        cls.caja = get_user_model().objects.create_user(username="caja_ingreso_ficticia")
        cls.caja.groups.add(Group.objects.get(name="Secretaría"))
        habilitar_caja_personal(actor=cls.direccion, objetivo_pk=cls.caja.pk, habilitada=True)
        ciclo = cls.oferta.ciclo_escolar
        ciclo.fecha_limite_ordinaria = date(2027, 3, 31)
        ciclo.save(update_fields=["fecha_limite_ordinaria"])

    def registrar_datos(self, actor=None, **extra):
        actor = actor or self.caja
        datos = self.datos(**extra)
        datos["token_registro"] = uuid.uuid4()
        form = PreinscripcionForm(datos, actor=actor)
        self.assertTrue(form.is_valid(), form.errors)
        return registrar_preinscripcion(actor=actor, datos=form.cleaned_data, token_registro=datos["token_registro"])[0]

    def cobrar(self, registro, monto="10.00"):
        asegurar_jornada_pruebas(actor=self.caja)
        return confirmar_pago(actor=self.caja, inscripcion=registro, monto=Decimal(monto),
                              token_operacion=uuid.uuid4(), confirmado=True)[0]

    def test_enlace_calendario_solo_direccion_autorizada_y_ciclo_existente(self):
        url = reverse("inscripciones:listado")
        enlace = reverse("inscripciones:calendario", args=[self.oferta.ciclo_escolar_id])
        self.client.force_login(self.direccion)
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, f'href="{enlace}"')
        grupo = Group.objects.get(name="Dirección")
        permiso = Permission.objects.get(content_type__app_label="usuarios", codename="formalizar_inscripciones")
        grupo.permissions.remove(permiso)
        self.assertNotContains(self.client.get(url), "Configurar calendario de inscripciones")
        grupo.permissions.add(permiso)
        self.client.force_login(self.caja)
        self.assertNotContains(self.client.get(url), "Configurar calendario de inscripciones")
        CicloEscolar.objects.filter(pk=self.oferta.ciclo_escolar_id).update(anio=2099)
        self.client.force_login(self.direccion)
        self.assertNotContains(self.client.get(url), "Configurar calendario de inscripciones")

    def test_formulario_y_formalizacion_usan_fecha_vigente_del_ciclo(self):
        ciclo = self.oferta.ciclo_escolar
        registro = self.registrar_datos()
        datos = self.datos(nombres="Otra persona ficticia", token_registro=uuid.uuid4(), accion_registro="REVISION")

        def comprobar(hoy, permitido):
            with patch("apps.inscripciones.ingreso.fecha_local", return_value=hoy):
                form = InscripcionPagoForm(datos, actor=self.caja)
                self.assertEqual(form.is_valid(), permitido, form.errors)
                if permitido:
                    validar_formalizacion(registro, hoy=hoy)
                else:
                    self.assertIn("fecha límite", str(form.errors))
                    with self.assertRaisesRegex(ValidationError, "fecha límite"):
                        validar_formalizacion(registro, hoy=hoy)

        self.assertFalse(ciclo.calendario_validado)
        comprobar(date(2027, 3, 30), True)
        comprobar(date(2027, 3, 31), True)
        comprobar(date(2027, 4, 1), False)

        self.client.force_login(self.direccion)
        url = reverse("inscripciones:calendario", args=[ciclo.pk])
        version = self.client.get(url).context["form"]["version"].value()
        self.assertEqual(self.client.post(url, {
            "version": version, "fecha_limite_ordinaria": "2027-04-15", "fecha_limite_traslado": "",
            "referencia_calendario": "", "motivo": "Ajuste ficticio de calendario pendiente de validación",
        }).status_code, 302)
        ciclo.refresh_from_db()
        self.assertFalse(ciclo.calendario_validado)
        comprobar(date(2027, 4, 1), True)
        comprobar(date(2027, 4, 15), True)
        comprobar(date(2027, 4, 16), False)
        with patch("apps.inscripciones.ingreso.fecha_local", return_value=date(2027, 4, 16)):
            manipulado = InscripcionPagoForm({**datos, "fecha_limite_ordinaria": "2027-12-31"}, actor=self.caja)
            self.assertFalse(manipulado.is_valid())
            self.assertIn("fecha límite", str(manipulado.errors))

        traslado = self.datos(oferta=self.primaria, nombres="Traslado ficticio", token_registro=uuid.uuid4(), accion_registro="REVISION",
            es_traslado="on", estudia_en_colegio="", establecimiento_origen="Escuela ficticia",
            tipo_establecimiento="PRIVADO", inicio_ciclo_en_origen="on", fecha_traslado="2027-04-10")
        with patch("apps.inscripciones.ingreso.fecha_local", return_value=date(2027, 4, 16)):
            form = InscripcionPagoForm(traslado, actor=self.caja)
            self.assertFalse(form.is_valid())  # La verificación del traslado continúa siendo obligatoria.
            self.assertEqual(form.cleaned_data["tipo_ingreso"], "TRASLADO")
            self.assertNotIn("fecha límite de inscripción ordinaria", str(form.errors))
        CicloEscolar.objects.filter(pk=ciclo.pk).update(fecha_limite_ordinaria=None)
        comprobar(date(2027, 5, 1), True)

    def test_clasificacion_explicita_y_antecedentes_sin_inferir_expediente(self):
        escenarios = (
            {"tipo_ingreso":"REINGRESO"},
            {"tipo_ingreso":"NUEVO_ESTUDIOS", "estudia_en_colegio":"", "establecimiento_origen":"Escuela ficticia", "tipo_establecimiento":"PUBLICO", "curso_grado_anterior":"true", "curso_preparatoria":"false"},
            {"tipo_ingreso":"PRIMER_INGRESO", "estudia_en_colegio":""},
        )
        for n, datos in enumerate(escenarios):
            with self.subTest(tipo=datos["tipo_ingreso"]):
                registro = self.registrar_datos(nombres=f"Modalidad ficticia {n}", **datos)
                self.assertEqual(registro.tipo_ingreso, datos["tipo_ingreso"])
                if registro.tipo_ingreso == "NUEVO_ESTUDIOS":
                    self.assertIs(registro.curso_grado_anterior,True)
                    self.assertIs(registro.curso_preparatoria,False)
        form = PreinscripcionForm(self.datos(tipo_ingreso="TRASLADO", token_registro=uuid.uuid4()), actor=self.caja)
        self.assertFalse(form.is_valid())
        self.assertIn("inicio_ciclo_en_origen", form.errors)
        form = PreinscripcionForm(self.datos(tipo_ingreso="PRIMER_INGRESO", token_registro=uuid.uuid4()), actor=self.caja)
        self.assertFalse(form.is_valid())
        self.assertIn("tipo_ingreso", form.errors)
        # Reutilizar un expediente no decide si estudió en este colegio.
        anterior = Inscripcion.objects.first()
        self.assertIsNotNone(anterior.estudiante.numero_expediente)

    def test_limite_inclusive_fecha_guatemala_y_configuracion_auditada(self):
        self.client.force_login(self.direccion)
        url = reverse("inscripciones:calendario", args=[self.oferta.ciclo_escolar_id])
        get = self.client.get(url)
        self.assertEqual(get.status_code, 200)
        self.assertEqual(self.client.post(url, {
            "version":get.context["form"]["version"].value(),
            "fecha_limite_ordinaria":"2027-03-31", "fecha_limite_traslado":"",
            "referencia_calendario":"", "motivo":"Fecha institucional pendiente de calendario oficial",
        }).status_code,302)
        self.assertTrue(LogEntry.objects.filter(change_message__contains="calendario_inscripcion").exists())
        self.client.force_login(self.caja)
        self.assertEqual(self.client.get(url).status_code,403)
        with patch("django.utils.timezone.now", return_value=datetime(2027,4,1,5,59,tzinfo=dt_timezone.utc)):
            self.assertEqual(fecha_local(),date(2027,3,31))
        with patch("apps.inscripciones.ingreso.fecha_local",return_value=date(2027,3,31)):
            registro = self.registrar_datos()
            pago = self.cobrar(registro)
            registro.refresh_from_db()
            self.assertEqual(registro.estado,"INSCRITO")
            self.assertEqual(registro.fecha_formalizacion,pago.fecha_confirmacion)

    def test_ordinaria_posterior_rechaza_formulario_y_primer_pago_sin_efectos(self):
        registro = self.registrar_datos()
        with patch("apps.inscripciones.ingreso.fecha_local",return_value=date(2027,4,1)):
            datos = self.datos(nombres="Rechazo ficticio", token_registro=uuid.uuid4(),
                              accion_registro="PAGO", modalidad_pago="TOTAL", confirmar_cobro="on")
            form = PreinscripcionForm(datos, actor=self.caja)
            self.assertFalse(form.is_valid())
            self.assertIn("fecha límite",str(form.errors))
            with self.assertRaisesRegex(ValidationError,"fecha límite"):
                self.cobrar(registro)
            self.assertFalse(PagoInscripcion.objects.exists())
            registro.refresh_from_db()
            self.assertEqual(registro.estado,"PREINSCRITO")
            registro.tipo_ingreso="TRASLADO"
            with self.assertRaises(ValidationError):
                registro.save()
            # Preparación anticipada del siguiente ciclo, sin heredar el límite de 2027.
            ciclo = CicloEscolar.objects.create(anio=2028)
            oferta = OfertaAcademica.objects.create(ciclo_escolar=ciclo, nivel=self.oferta.nivel,
                grado=self.oferta.grado,jornada=self.oferta.jornada)
            TarifaAcademica.objects.create(oferta=oferta,inscripcion=250,mensualidad=140)
            self.assertIsNone(ciclo.fecha_limite_ordinaria)
            futuro = self.registrar_datos(oferta=oferta,nombres="Anticipada ficticia")
            self.assertEqual(futuro.ciclo_escolar_id,ciclo.pk)

    def test_traslado_posterior_requiere_evidencia_y_revision_autorizada(self):
        with patch("apps.inscripciones.ingreso.fecha_local",return_value=date(2027,4,15)):
            registro = self.registrar_datos(tipo_ingreso="TRASLADO",estudia_en_colegio="",
                establecimiento_origen="Escuela temporal ajena",tipo_establecimiento="PRIVADO",
                inicio_ciclo_en_origen="on",fecha_traslado="2027-04-10")
            with self.assertRaisesRegex(ValidationError,"verificación"):
                self.cobrar(registro)
            solicitud = crear_solicitud(actor=self.caja,inscripcion=registro,
                propuestas={"inscripcion.referencia_verificacion_traslado":"Revisión institucional ficticia del ciclo y calendario"},
                motivo="Procedencia y fecha comprobadas en escenario temporal")
            aprobada = aprobar_solicitud(actor=self.direccion,solicitud=solicitud)
            self.assertEqual(aprobada.estado,"APROBADA")
            registro.refresh_from_db()
            self.assertEqual(registro.traslado_verificado_por_id,self.direccion.pk)
            self.cobrar(registro)
            ciclo = registro.ciclo_escolar
            ciclo.fecha_limite_traslado=date(2027,4,12)
            ciclo.save(update_fields=["fecha_limite_traslado"])
            with self.assertRaisesRegex(ValidationError,"calendario"):
                validar_formalizacion(registro)
            self.assertEqual(PagoInscripcion.objects.count(),1)

    def test_historicos_pendientes_y_pagos_anteriores_se_conservan(self):
        registro=self.registrar_datos()
        primero=self.cobrar(registro)
        registro.refresh_from_db()
        # Fixture equivalente a una matrícula anterior sin clasificación disponible.
        models.QuerySet(model=Inscripcion).filter(pk=registro.pk).update(tipo_ingreso="PENDIENTE")
        registro.refresh_from_db()
        fecha=registro.fecha_formalizacion
        snapshot=PagoInscripcion.objects.filter(pk=primero.pk).values().get()
        with patch("apps.inscripciones.ingreso.fecha_local",return_value=date(2027,5,1)):
            self.cobrar(registro)
        registro.refresh_from_db()
        self.assertEqual(registro.tipo_ingreso,"PENDIENTE")
        self.assertEqual(registro.fecha_formalizacion,fecha)
        self.assertEqual(PagoInscripcion.objects.filter(pk=primero.pk).values().get(),snapshot)
        self.client.force_login(self.registrador)
        self.assertContains(self.client.get(reverse("inscripciones:ficha",args=[registro.pk])),"Pendiente de revisión")

    def test_fotografia_persistente_visible_privada_y_estado_vacio(self):
        self.client.force_login(self.registrador)
        for n,nombre in enumerate(("captura.jpg","archivo.png")):
            datos=self.obtener_datos(nombres=f"Fotografía ficticia {n}")
            datos["fotografia"]=imagen_ficticia(nombre,"PNG" if n else "JPEG")
            registro=self.guardar_historico(datos)
            url=reverse("estudiantes:foto",args=[registro.estudiante.numero_expediente])
            ficha=self.client.get(reverse("inscripciones:ficha",args=[registro.pk]))
            self.assertContains(ficha,f'src="{url}"')
            foto=self.client.get(url)
            self.assertEqual(foto.status_code,200)
            self.assertIn("no-store",foto["Cache-Control"])
            self.assertTrue(b"".join(foto.streaming_content))
            foto.close()
            self.assertEqual(Client().get(url).status_code,302)
            self.assertEqual(Client().get("/media/"+registro.estudiante.fotografia.name).status_code,404)
        self.assertEqual(len(self.archivos_media()),2)
        sin_foto=self.registrar(nombres="Sin foto ficticia")
        self.assertContains(self.client.get(reverse("inscripciones:ficha",args=[sin_foto.pk])),"Sin fotografía disponible")
        registro.estudiante.fotografia.storage.delete(registro.estudiante.fotografia.name)
        ficha=self.client.get(reverse("inscripciones:ficha",args=[registro.pk]))
        self.assertNotContains(ficha,f'src="{url}"')
        self.assertContains(ficha,"Sin fotografía disponible")
