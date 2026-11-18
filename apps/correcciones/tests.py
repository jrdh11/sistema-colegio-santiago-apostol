"""Ocho escenarios de autorización con datos exclusivos de la base de pruebas."""

from datetime import date
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError
from django.test import Client, RequestFactory
from django.urls import reverse

from apps.academico.models import OfertaAcademica, TarifaAcademica
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT, TEACHER
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado, FamiliaEstudiante
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.test_http import RegistroHTTPBase
from apps.usuarios.models import CuentaEncargado

from .catalog import valores_actuales
from .models import Notificacion, SolicitudCorreccion
from .services import aprobar_solicitud, crear_solicitud, rechazar_solicitud


class CorreccionesInstitucionalesTests(RegistroHTTPBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        users = get_user_model()
        for atributo, rol in (
            ("secretaria", SECRETARIAT), ("direccion", DIRECTION),
            ("coordinacion", ACADEMIC_COORDINATION), ("docente", TEACHER),
        ):
            actor = users.objects.create_user(username=f"correcciones_ficticio_{atributo}")
            actor.groups.add(Group.objects.get(name=rol))
            setattr(cls, atributo, actor)
        cls.kinder = OfertaAcademica.objects.get(
            ciclo_escolar__anio=2027, nivel__codigo="preprimaria", grado__codigo="kinder",
        )

    def solicitar(self, registro, propuestas=None, actor=None):
        return crear_solicitud(
            actor=actor or self.secretaria, inscripcion=registro,
            propuestas=propuestas or {"estudiante.direccion": "Dirección corregida ficticia"},
            motivo="Justificación ficticia exclusiva de pruebas",
        )

    def test_secretaria_solicita_sin_modificar_expediente_ni_admitir_campos_arbitrarios(self):
        registro = self.registrar()
        originales = valores_actuales(registro)
        self.client.force_login(self.secretaria)
        response = self.client.get(reverse("correcciones:solicitar", args=[registro.pk]))
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        datos = {
            nombre: field.value() for nombre, field in ((nombre, form[nombre]) for nombre in form.fields)
            if field.value() not in (None, False)
        }
        datos.update(estudiante_nombres="Nombre corregido ficticio", motivo="Corrección nominal justificada")
        response = self.client.post(reverse("correcciones:solicitar", args=[registro.pk]), datos)
        self.assertEqual(response.status_code, 302)
        solicitud = SolicitudCorreccion.objects.get()
        self.assertEqual(solicitud.estado, SolicitudCorreccion.Estado.PENDIENTE)
        self.assertEqual(solicitud.solicitante_id, self.secretaria.pk)
        self.assertEqual(solicitud.valores_propuestos, {"estudiante.nombres": "Nombre corregido ficticio"})
        registro.refresh_from_db()
        self.assertEqual(valores_actuales(registro), originales)
        for propuestas in ({}, {"inscripcion.estado": "INSCRITO"}, {"inscripcion.costo_inscripcion": "1.00"}):
            with self.subTest(propuestas=propuestas), self.assertRaises(ValidationError):
                crear_solicitud(actor=self.secretaria, inscripcion=registro, propuestas=propuestas, motivo="Motivo válido")
        self.assertEqual(SolicitudCorreccion.objects.count(), 1)

    def test_registro_historico_solo_consulta_fuera_de_fixture_aislada(self):
        registro = self.registrar()
        self.client.force_login(self.secretaria)
        formulario = self.client.get(reverse("correcciones:solicitar", args=[registro.pk]))
        self.assertEqual(formulario.status_code, 200)
        self.assertNotIn("inscripcion_oferta", formulario.context["form"].fields)
        solicitud = self.solicitar(registro)
        with patch("apps.correcciones.services._fixture_historica_aislada", return_value=False):
            with self.assertRaises(ValidationError):
                self.solicitar(registro, {"estudiante.direccion": "Otro domicilio ficticio"})
            with self.assertRaises(ValidationError):
                aprobar_solicitud(actor=self.direccion, solicitud=solicitud)
        with patch("apps.correcciones.views._fixture_historica_aislada", return_value=False):
            self.assertEqual(self.client.get(reverse("correcciones:solicitar", args=[registro.pk])).status_code, 403)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, SolicitudCorreccion.Estado.PENDIENTE)

    def test_direccion_aprueba_cambio_tarifario_y_conserva_evidencia_y_estado_preinscrito(self):
        registro = self.registrar()
        tarifas_antes = list(TarifaAcademica.objects.order_by("pk").values())
        precio_anterior = registro.costo_inscripcion
        solicitud = self.solicitar(registro, {"inscripcion.oferta": self.primaria.pk})
        auditoria_antes = (solicitud.valores_anteriores.copy(), solicitud.valores_propuestos.copy())
        self.assertTrue(solicitud.requiere_direccion)
        with self.captureOnCommitCallbacks(execute=True):
            aprobada = aprobar_solicitud(actor=self.direccion, solicitud=solicitud, observaciones="Cambio académico autorizado")
        registro.refresh_from_db()
        self.assertEqual(aprobada.estado, SolicitudCorreccion.Estado.APROBADA)
        self.assertEqual(aprobada.resuelto_por_id, self.direccion.pk)
        self.assertIsNotNone(aprobada.fecha_resolucion)
        self.assertEqual((aprobada.valores_anteriores, aprobada.valores_propuestos), auditoria_antes)
        self.assertEqual(aprobada.valores_anteriores["inscripcion.oferta"], self.oferta.pk)
        self.assertNotEqual(registro.costo_inscripcion, precio_anterior)
        self.assertEqual(registro.costo_inscripcion, self.primaria.tarifa_vigente.inscripcion)
        self.assertEqual(registro.costo_mensualidad, self.primaria.tarifa_vigente.mensualidad)
        self.assertEqual(registro.oferta_id, self.primaria.pk)
        self.assertEqual(registro.estado, "PREINSCRITO")
        self.assertEqual(list(TarifaAcademica.objects.order_by("pk").values()), tarifas_antes)
        with self.assertRaises(ValidationError):
            aprobar_solicitud(actor=self.direccion, solicitud=aprobada)
        aprobada.motivo = "Intento de alterar evidencia"
        with self.assertRaises(ValidationError):
            aprobada.save()
        with self.assertRaises(ValidationError):
            registro.delete()

    def test_coordinacion_aprueba_cambio_personal_y_oferta_con_las_mismas_tarifas(self):
        registro = self.registrar()
        valores_economicos = (registro.costo_inscripcion, registro.costo_mensualidad)
        solicitud = self.solicitar(registro, {
            "estudiante.nombres": "Nombre personal autorizado", "inscripcion.oferta": self.kinder.pk,
        })
        self.assertFalse(solicitud.requiere_direccion)
        aprobada = aprobar_solicitud(actor=self.coordinacion, solicitud=solicitud)
        registro.refresh_from_db()
        registro.estudiante.refresh_from_db()
        self.assertEqual(aprobada.estado, "APROBADA")
        self.assertEqual(registro.estudiante.nombres, "Nombre personal autorizado")
        self.assertEqual(registro.oferta_id, self.kinder.pk)
        self.assertEqual((registro.costo_inscripcion, registro.costo_mensualidad), valores_economicos)
        with self.assertRaises(ValidationError):
            registro.estudiante.nombres = "Edición libre posterior"
            registro.estudiante.save()

    def test_coordinacion_no_puede_autorizar_una_oferta_que_altere_tarifas(self):
        registro = self.registrar()
        solicitud = self.solicitar(registro, {"inscripcion.oferta": self.primaria.pk})
        antes = Inscripcion.objects.values().get(pk=registro.pk)
        with self.assertRaises(PermissionDenied):
            aprobar_solicitud(actor=self.coordinacion, solicitud=solicitud)
        self.client.force_login(self.coordinacion)
        response = self.client.post(reverse("correcciones:aprobar", args=[solicitud.identificador]), {"observaciones": "Intento rechazado"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Inscripcion.objects.values().get(pk=registro.pk), antes)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "PENDIENTE")

    def test_no_hay_autoaprobacion_autoridad_tecnica_ni_resolucion_sin_csrf_o_motivo(self):
        registro = self.registrar()
        # Una autoridad puede recibir un permiso de solicitud, sin saltar separación de funciones.
        self.direccion.user_permissions.add(
            self.secretaria.groups.get(name=SECRETARIAT).permissions.get(codename="solicitar_correcciones_inscripcion"),
        )
        propia = self.solicitar(registro, actor=self.direccion)
        for actor in (self.direccion, self.secretaria, self.docente, self.tecnico):
            with self.subTest(actor=actor.username), self.assertRaises(PermissionDenied):
                aprobar_solicitud(actor=actor, solicitud=propia)
        with self.assertRaises(ValidationError):
            rechazar_solicitud(actor=self.coordinacion, solicitud=propia, observaciones=" ")
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.coordinacion)
        self.assertEqual(protected.post(reverse("correcciones:aprobar", args=[propia.identificador])).status_code, 403)
        self.client.force_login(self.docente)
        self.assertEqual(self.client.get(reverse("correcciones:bandeja")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("correcciones:bandeja")).status_code, 302)
        rechazada = rechazar_solicitud(actor=self.coordinacion, solicitud=propia, observaciones="Motivo de rechazo ficticio")
        self.assertEqual(rechazada.estado, "RECHAZADA")
        self.assertEqual(rechazada.observaciones_resolucion, "Motivo de rechazo ficticio")

    def test_motivo_de_rechazo_se_muestra_al_elegir_rechazar_y_reabre_con_error(self):
        solicitud = self.solicitar(self.registrar())
        self.client.force_login(self.coordinacion)
        detalle = reverse("correcciones:detalle", args=[solicitud.identificador])
        inicial = self.client.get(detalle)
        self.assertContains(inicial, '<details class="enrollment-panel correction-rejection"')
        self.assertNotContains(inicial, '<details class="enrollment-panel correction-rejection" open>')
        error = self.client.post(reverse("correcciones:rechazar", args=[solicitud.identificador]), {"observaciones": ""})
        self.assertContains(error, '<details class="enrollment-panel correction-rejection" open>')
        self.assertContains(error, "Indica el motivo del rechazo")
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "PENDIENTE")

    def test_fallo_en_aplicacion_revierte_datos_resolucion_y_notificacion(self):
        registro = self.registrar()
        solicitud = self.solicitar(registro)
        originales = valores_actuales(registro)
        from . import services
        aplicar = services._aplicar_cambios_validos

        def fallo_despues_de_actualizar(*args, **kwargs):
            aplicar(*args, **kwargs)
            raise ValidationError("Fallo de escritura simulado")

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            with patch("apps.correcciones.services._aplicar_cambios_validos", side_effect=fallo_despues_de_actualizar):
                with self.assertRaises(ValidationError):
                    aprobar_solicitud(actor=self.direccion, solicitud=solicitud)
        registro.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertEqual(valores_actuales(registro), originales)
        self.assertEqual(solicitud.estado, "PENDIENTE")
        self.assertIsNone(solicitud.resuelto_por_id)
        self.assertEqual(callbacks, [])
        self.assertFalse(Notificacion.objects.filter(solicitud=solicitud, tipo="RESOLUCION").exists())

    def test_notificaciones_confirmadas_sin_duplicados_y_privadas_por_destinatario(self):
        registro = self.registrar()
        inactivo = get_user_model().objects.create_user(username="direccion_inactiva_ficticia", is_active=False)
        inactivo.groups.add(Group.objects.get(name=DIRECTION))
        with patch("apps.correcciones.notifications.Notificacion.objects.get_or_create", side_effect=OperationalError("Fallo simulado con información privada ficticia")):
            with self.assertLogs("apps.correcciones.notifications", level="WARNING") as registro_log:
                with self.captureOnCommitCallbacks(execute=True) as callbacks:
                    solicitud = self.solicitar(registro)
                    self.assertFalse(Notificacion.objects.filter(solicitud=solicitud).exists())
        self.assertEqual(SolicitudCorreccion.objects.get(pk=solicitud.pk).estado, "PENDIENTE")
        self.assertFalse(Notificacion.objects.filter(solicitud=solicitud).exists())
        self.assertNotIn("información privada ficticia", " ".join(registro_log.output))
        for callback in callbacks:
            callback()
            callback()
        avisos = Notificacion.objects.filter(solicitud=solicitud, tipo="SOLICITUD")
        self.assertEqual(set(avisos.values_list("destinatario_id", flat=True)), {self.direccion.pk, self.coordinacion.pk})
        self.assertEqual(avisos.count(), 2)
        # Admin tampoco puede consultar avisos de un destinatario diferente.
        admin_request = RequestFactory().get("/admin/")
        admin_request.user = self.tecnico
        notification_admin = admin.site._registry[Notificacion]
        self.assertFalse(notification_admin.get_queryset(admin_request).exists())
        self.assertFalse(notification_admin.has_view_permission(admin_request, avisos.first()))
        for mensaje in avisos.values_list("mensaje", flat=True):
            self.assertNotIn(registro.estudiante.nombres, mensaje)
            self.assertNotIn(registro.estudiante.codigo_expediente, mensaje)
            self.assertNotIn("Dirección corregida ficticia", mensaje)
        self.client.force_login(self.secretaria)
        aviso_ajeno = avisos.first()
        self.assertEqual(self.client.post(reverse("correcciones:leer_notificacion", args=[aviso_ajeno.pk])).status_code, 404)
        aviso_ajeno.refresh_from_db()
        self.assertFalse(aviso_ajeno.leida)
        with self.captureOnCommitCallbacks(execute=True):
            aprobar_solicitud(actor=self.direccion, solicitud=solicitud)
        propio = Notificacion.objects.get(solicitud=solicitud, destinatario=self.secretaria, tipo="RESOLUCION")
        response = self.client.get(reverse("correcciones:notificaciones"))
        self.assertContains(response, propio.mensaje)
        self.assertNotContains(response, registro.estudiante.nombres)
        self.assertEqual(self.client.post(reverse("correcciones:leer_notificacion", args=[propio.pk])).status_code, 302)
        propio.refresh_from_db()
        self.assertTrue(propio.leida)

    def test_solicitudes_contradictorias_obsoletas_y_encargado_compartido_se_corrige(self):
        registro = self.registrar()
        solicitud = self.solicitar(registro)
        with self.assertRaises(ValidationError):
            self.solicitar(registro, {"estudiante.direccion": "Otra propuesta contradictoria"})
        Estudiante._base_manager.filter(pk=registro.estudiante_id).update(direccion="Cambio externo simulado")
        obsoleta = aprobar_solicitud(actor=self.direccion, solicitud=solicitud)
        self.assertEqual(obsoleta.estado, "OBSOLETA")
        registro.estudiante.refresh_from_db()
        self.assertEqual(registro.estudiante.direccion, "Cambio externo simulado")
        self.assertEqual(obsoleta.valores_propuestos["estudiante.direccion"], "Dirección corregida ficticia")
        principal = registro.estudiante.encargado_principal
        otro_estudiante = Estudiante.objects.create(
            nombres="Segundo expediente ficticio", apellidos="Contacto compartido",
            fecha_nacimiento=date(2021, 1, 1), sexo="HOMBRE", direccion="Otra dirección ficticia",
        )
        EstudianteEncargado.objects.create(
            estudiante=otro_estudiante, encargado=principal.encargado, parentesco="MADRE", principal=True,
        )
        nueva = self.solicitar(registro, {"encargado.telefono": "55558888"})
        self.assertEqual(SolicitudCorreccion.objects.count(), 2)
        aprobada = aprobar_solicitud(actor=self.direccion, solicitud=nueva)
        self.assertEqual(aprobada.estado, "APROBADA")
        principal.encargado.refresh_from_db()
        self.assertEqual(principal.encargado.telefono, "55558888")

    def test_cui_rectificado_exige_identidad_autoridad_y_no_duplica_cuentas(self):
        registro = self.registrar()
        encargado = registro.estudiante.encargado_principal.encargado
        cuenta = get_user_model().objects.create_user(username="cuenta_cui_ficticia")
        perfil = CuentaEncargado.objects.create(encargado=encargado, usuario=cuenta, vinculada_por=self.direccion)
        original = encargado.cui
        otro = Encargado.objects.create(nombres="Otra", apellidos="Persona Ficticia", telefono="55556666", cui="0000000000002")
        with self.assertRaises(ValidationError):
            self.solicitar(registro, {"encargado.cui": otro.cui})
        with self.assertRaises(ValidationError):
            self.solicitar(registro, {"encargado.cui": "123"})
        solicitud = self.solicitar(registro, {"encargado.cui": "0000000000001"})
        self.client.force_login(self.direccion)
        detalle = self.client.get(reverse("correcciones:detalle", args=[solicitud.identificador]))
        self.assertContains(detalle, "Verifiqué institucionalmente la identidad")
        self.assertNotContains(detalle, original)
        self.assertNotContains(detalle, "0000000000001")
        with self.assertRaises(ValidationError):
            aprobar_solicitud(actor=self.direccion, solicitud=solicitud, observaciones="Documento visto")
        self.assertEqual(self.client.post(reverse("correcciones:aprobar", args=[solicitud.identificador]), {
            "observaciones": "Documento visto",
        }).status_code, 200)
        self.client.force_login(self.secretaria)
        self.assertEqual(self.client.post(reverse("correcciones:aprobar", args=[solicitud.identificador]), {
            "observaciones": "Documento visto", "identidad_verificada": "on",
        }).status_code, 403)
        self.client.force_login(self.direccion)
        self.assertEqual(self.client.post(reverse("correcciones:aprobar", args=[solicitud.identificador]), {
            "observaciones": "Documento de identidad físico cotejado con el registro institucional",
            "identidad_verificada": "on",
        }).status_code, 302)
        encargado.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertEqual((encargado.cui, solicitud.estado), ("0000000000001", "APROBADA"))
        self.assertEqual(otro.cui, "0000000000002")
        self.assertEqual(CuentaEncargado.objects.get(pk=perfil.pk).usuario_id, cuenta.pk)
        self.assertEqual(get_user_model().objects.get(pk=cuenta.pk).username, cuenta.username)
        self.assertEqual(registro.estudiante.encargado_principal.encargado_id, encargado.pk)

    def test_contacto_compartido_conserva_familias_y_vinculos(self):
        registro = self.registrar()
        principal = registro.estudiante.encargado_principal
        encargado = principal.encargado
        otro = Estudiante.objects.create(nombres="Segundo expediente ficticio", apellidos="Contacto compartido",
            fecha_nacimiento=date(2021, 1, 1), sexo="HOMBRE", direccion="Otra dirección ficticia")
        vinculo = EstudianteEncargado.objects.create(estudiante=otro, encargado=encargado, parentesco="MADRE", principal=True)
        familia = FamiliaEstudiante.objects.get(estudiante=registro.estudiante, ciclo=registro.ciclo_escolar).familia
        FamiliaEstudiante.objects.create(familia=familia, estudiante=otro,
            ciclo=registro.ciclo_escolar, vinculada_por=self.direccion)
        cuenta = get_user_model().objects.create_user(username="cuenta_compartida_ficticia")
        CuentaEncargado.objects.create(encargado=encargado, usuario=cuenta, vinculada_por=self.direccion)
        solicitud = self.solicitar(registro, {"encargado.telefono": "55558888"})
        self.client.force_login(self.direccion)
        detalle = self.client.get(reverse("correcciones:detalle", args=[solicitud.identificador]))
        self.assertContains(detalle, registro.estudiante.nombre_completo)
        self.assertContains(detalle, otro.nombre_completo)
        aprobar_solicitud(actor=self.direccion, solicitud=solicitud)
        encargado.refresh_from_db()
        self.assertEqual(encargado.telefono, "55558888")
        self.assertEqual(EstudianteEncargado.objects.get(pk=principal.pk).encargado_id, encargado.pk)
        self.assertEqual((EstudianteEncargado.objects.get(pk=vinculo.pk).encargado_id,
            EstudianteEncargado.objects.get(pk=vinculo.pk).parentesco), (encargado.pk, "MADRE"))
        self.assertEqual(FamiliaEstudiante.objects.filter(familia=familia).count(), 2)
        self.assertEqual(CuentaEncargado.objects.get(encargado=encargado).usuario_id, cuenta.pk)

    def test_vinculo_nuevo_vuelve_obsoleta_la_solicitud_compartida(self):
        registro = self.registrar()
        encargado = registro.estudiante.encargado_principal.encargado
        solicitud = self.solicitar(registro, {"encargado.telefono": "55558888"})
        otro = Estudiante.objects.create(nombres="Tercer expediente ficticio", apellidos="Vínculo nuevo",
            fecha_nacimiento=date(2020, 1, 1), sexo="MUJER", direccion="Dirección ficticia")
        EstudianteEncargado.objects.create(estudiante=otro, encargado=encargado, parentesco="TIO", principal=True)
        aprobada = aprobar_solicitud(actor=self.direccion, solicitud=solicitud)
        encargado.refresh_from_db()
        self.assertEqual(aprobada.estado, "OBSOLETA")
        self.assertNotEqual(encargado.telefono, "55558888")

    def test_cui_ocupado_despues_de_solicitar_se_rechaza_al_aprobar(self):
        registro = self.registrar()
        encargado = registro.estudiante.encargado_principal.encargado
        anterior = encargado.cui
        solicitud = self.solicitar(registro, {"encargado.cui": "0000000000004"})
        Encargado.objects.create(nombres="Otra", apellidos="Identidad Ficticia",
            telefono="55556666", cui="0000000000004")
        with self.assertRaises(ValidationError):
            aprobar_solicitud(actor=self.direccion, solicitud=solicitud,
                observaciones="Documento cotejado presencialmente", identidad_verificada=True)
        encargado.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertEqual(encargado.cui, anterior)
        self.assertEqual(solicitud.estado, "PENDIENTE")

    def test_nombre_de_cuenta_familiar_y_expediente_retroceden_juntos_si_falla_aprobacion(self):
        registro = self.registrar()
        encargado = registro.estudiante.encargado_principal.encargado
        cuenta = get_user_model().objects.create_user(username="cuenta_nombre_atomico_ficticia",
            first_name=encargado.nombres, last_name=encargado.apellidos)
        CuentaEncargado.objects.create(encargado=encargado, usuario=cuenta, vinculada_por=self.direccion)
        nombre_anterior = encargado.nombre_completo
        cuenta_anterior = (cuenta.first_name, cuenta.last_name)
        solicitud = self.solicitar(registro, {"encargado.nombre_completo": "Nombre rectificado ficticio"})
        with patch("apps.correcciones.services._registrar_resolucion", side_effect=ValidationError("Fallo de prueba")):
            with self.assertRaises(ValidationError):
                aprobar_solicitud(actor=self.direccion, solicitud=solicitud)
        encargado.refresh_from_db()
        cuenta.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertEqual(encargado.nombre_completo, nombre_anterior)
        self.assertEqual((cuenta.first_name, cuenta.last_name), cuenta_anterior)
        self.assertEqual(solicitud.estado, "PENDIENTE")
