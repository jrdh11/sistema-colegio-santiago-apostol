"""Flujos institucionales con actores ficticios y una base de pruebas aislada."""

from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import uuid

from PIL import Image

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.academico.models import CicloEscolar, OfertaAcademica
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado
from apps.pagos.testing_historico import inscripcion_historica_de_modelo

from .models import Inscripcion


def imagen_ficticia(nombre="foto-ficticia.jpg", formato="JPEG"):
    stream = BytesIO()
    Image.new("RGB", (48, 40), color=(64, 92, 130)).save(stream, format=formato)
    mime = "image/png" if formato == "PNG" else "image/jpeg"
    return SimpleUploadedFile(nombre, stream.getvalue(), content_type=mime)


class RegistroHTTPBase(TestCase):
    """Datos independientes de los usuarios, expedientes y medios reales."""

    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        call_command("configurar_oferta_2027", stdout=StringIO())
        cls.oferta = OfertaAcademica.objects.get(
            ciclo_escolar__anio=2027, nivel__codigo="preprimaria", grado__codigo="prekinder",
        )
        cls.primaria = OfertaAcademica.objects.get(
            ciclo_escolar__anio=2027, nivel__codigo="primaria", grado__codigo="primero",
        )
        users = get_user_model()
        cls.registrador = users.objects.create_user(username="registro_http_ficticio")
        cls.lector = users.objects.create_user(username="lectura_http_ficticia")
        cls.escritor = users.objects.create_user(username="escritura_http_ficticia")
        cls.ordinario = users.objects.create_user(username="sin_permisos_http_ficticio")
        cls.staff = users.objects.create_user(username="staff_http_ficticio", is_staff=True)
        cls.tecnico = users.objects.create_user(
            username="tecnico_http_ficticio", is_staff=True, is_superuser=True,
        )
        read = Permission.objects.get(
            content_type__app_label="usuarios", codename="consultar_inscripciones",
        )
        write = Permission.objects.get(
            content_type__app_label="usuarios", codename="registrar_preinscripciones",
        )
        cls.registrador.user_permissions.add(read, write)
        cls.lector.user_permissions.add(read)
        cls.escritor.user_permissions.add(write)

    def setUp(self):
        temporary_root = settings.BASE_DIR / "tmp"
        temporary_root.mkdir(exist_ok=True)
        self.media = TemporaryDirectory(prefix="csa041-test-media-", dir=temporary_root)
        self.media_settings = override_settings(MEDIA_ROOT=self.media.name)
        self.media_settings.enable()
        self.addCleanup(self.media.cleanup)
        self.addCleanup(self.media_settings.disable)
        self.client.force_login(self.registrador)

    def datos(self, oferta=None, **changes):
        oferta = oferta or self.oferta
        result = {
            "nombres": "Elena ficticia",
            "apellidos": "Prueba HTTP",
            "primer_apellido": "Prueba HTTP",
            "fecha_nacimiento": "2022-04-10",
            "sexo": "MUJER",
            "codigo_personal": "",
            "cui": f"{uuid.uuid4().int % 10**13:013d}",
            "direccion": "Dirección ficticia exclusiva de pruebas",
            "oferta": str(oferta.pk),
            "jornada": str(oferta.jornada_id),
            "nivel": str(oferta.nivel_id),
            "carrera": str(oferta.carrera_id) if oferta.carrera_id else "",
            "grado": str(oferta.grado_id),
            "encargado_nombres": "Persona ficticia",
            "encargado_apellidos": "Encargada HTTP",
            "encargado_primer_apellido": "Encargada HTTP",
            "encargado_telefono": "55551234",
            "encargado_telefono_alternativo": "",
            "encargado_cui": f"{uuid.uuid4().int % 10**13:013d}",
            "parentesco": "MADRE",
            "especificacion_parentesco": "",
            "estudia_en_colegio": "on",
            "establecimiento_origen": "",
            "tipo_establecimiento": "",
            "observaciones": "Observación ficticia de pruebas HTTP",
        }
        result.update(changes)
        if "tipo_ingreso" not in result:
            result["tipo_ingreso"] = "REINGRESO" if result.get("estudia_en_colegio") else "NUEVO_ESTUDIOS" if result.get("establecimiento_origen") else "PRIMER_INGRESO"
        return result

    def obtener_datos(self, oferta=None, parametros=None, client=None, **changes):
        client = client or self.client
        response = client.get(reverse("inscripciones:nueva"), parametros or {})
        self.assertEqual(response.status_code, 200)
        datos = self.datos(oferta, **changes)
        datos["token_registro"] = response.context["form"]["token_registro"].value()
        if parametros and parametros.get("estudiante"):
            datos["estudiante_existente"] = parametros["estudiante"]
        return datos

    def registrar(self, oferta=None, **changes):
        datos = self.obtener_datos(oferta, **changes)
        return RegistroHTTPBase.guardar_historico(self, datos)

    def guardar_historico(self, datos):
        """Fixture anterior a CSA-INS-03B; nunca una ruta de escritura del producto."""
        from apps.pagos.testing_historico import preinscripcion_historica
        from .forms import PreinscripcionForm
        actor=get_user_model().objects.get(pk=self.client.session['_auth_user_id'])
        estudiante=Estudiante.objects.filter(numero_expediente=datos.get('estudiante_existente')).first() if datos.get('estudiante_existente') else None
        entrada={**datos,'accion_registro':'PREINSCRIPCION'}
        for campo in ('modalidad_pago','monto_pago','confirmar_cobro','observaciones_pago'):
            entrada.pop(campo,None)
        foto=entrada.pop('fotografia',None)
        form=PreinscripcionForm(entrada,{'fotografia':foto} if foto else None,actor=actor,estudiante_existente=estudiante)
        self.assertTrue(form.is_valid(),form.errors)
        return preinscripcion_historica(actor=actor,datos=form.cleaned_data,token_registro=datos['token_registro'])[0]

    def post_integrado(self, datos):
        """Dos POST reales: revisión sin escrituras y confirmación explícita."""
        if datos.get('revision_cobro') and datos.get('accion_registro')=='PAGO':
            return self.client.post(reverse('inscripciones:nueva'),datos)
        datos['accion_registro']='REVISION'
        foto=datos.get('fotografia')
        if foto: foto.seek(0)
        response=self.client.post(reverse('inscripciones:nueva'),datos)
        if not response.context or not response.context.get('firma_revision') or response.context['form'].errors:
            return response
        datos.update(accion_registro='PAGO',revision_cobro=response.context['firma_revision'],confirmar_cobro='on')
        if foto: foto.seek(0)
        return self.client.post(reverse('inscripciones:nueva'),datos)

    def archivos_media(self):
        return [path for path in Path(self.media.name).rglob("*") if path.is_file()]


class FlujoPreinscripcionHTTPTests(RegistroHTTPBase):
    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group
        from apps.core.role_catalog import DIRECTION, SECRETARIAT
        from apps.usuarios.personal_services import habilitar_caja_personal
        from apps.pagos.testing import asegurar_jornada_pruebas
        autoridad=get_user_model().objects.create_user(username='flujo_direccion')
        autoridad.groups.add(Group.objects.get(name=DIRECTION))
        self.registrador.groups.add(Group.objects.get(name=SECRETARIAT))
        self.registrador.user_permissions.clear()
        habilitar_caja_personal(actor=autoridad,objetivo_pk=self.registrador.pk,habilitada=True)
        asegurar_jornada_pruebas(actor=self.registrador)

    def test_formulario_registra_expediente_encargado_relacion_y_preinscripcion_con_prg(self):
        datos = self.obtener_datos(nombres="  Elena   ficticia ", apellidos="  Prueba   HTTP  ")
        response = self.post_integrado(datos)
        self.assertEqual(response.status_code,200)
        registro = Inscripcion.objects.select_related("estudiante", "tarifa").get()
        alumno = registro.estudiante
        self.assertEqual(alumno.nombres, "Elena ficticia")
        self.assertEqual(alumno.apellidos, "Prueba HTTP")
        self.assertEqual(alumno.fecha_nacimiento, date(2022, 4, 10))
        self.assertEqual(registro.estado, "INSCRITO")
        self.assertEqual(registro.registrado_por_id, self.registrador.pk)
        self.assertIsNotNone(registro.fecha_registro)
        self.assertEqual(registro.costo_inscripcion, registro.tarifa.inscripcion)
        self.assertEqual(registro.costo_mensualidad, registro.tarifa.mensualidad)
        relacion = EstudianteEncargado.objects.get(estudiante=alumno)
        self.assertTrue(relacion.principal)
        self.assertEqual(relacion.parentesco, "MADRE")
        self.assertEqual(relacion.encargado.telefono, "55551234")
        self.assertEqual(Encargado.objects.count(), 1)

    def test_error_conserva_datos_y_no_deja_expedientes_incompletos(self):
        datos = self.obtener_datos(encargado_telefono="1234", nombres="Nombre conservado ficticio")
        response = self.post_integrado(datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertContains(response, "Nombre conservado ficticio")
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Encargado.objects.count(), 0)
        self.assertEqual(EstudianteEncargado.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_reenvio_del_mismo_post_no_duplica_estudiante_encargado_ni_inscripcion(self):
        datos = self.obtener_datos()
        first = self.post_integrado(datos)
        second = self.post_integrado(datos)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 302)
        self.assertContains(first, "Contraseña temporal")
        for modelo in (Estudiante, Encargado, EstudianteEncargado, Inscripcion):
            self.assertEqual(modelo.objects.count(), 1)

    def test_reenvio_no_modifica_datos_del_registro_original(self):
        datos = self.obtener_datos()
        self.post_integrado(datos)
        original = Inscripcion.objects.get()
        self.client.post(reverse("inscripciones:nueva"), {
            **datos, "nombres": "Otro nombre ficticio", "observaciones": "Texto alterado",
        })
        original.refresh_from_db()
        self.assertEqual(original.estudiante.nombres, "Elena ficticia")
        # El formulario simplificado no captura observaciones internas nuevas.
        self.assertEqual(original.observaciones, "")
        self.assertEqual(Estudiante.objects.count(), 1)

    def test_codigo_personal_unico_rechaza_un_segundo_expediente(self):
        self.registrar(codigo_personal="TEST-HTTP-001")
        datos = self.obtener_datos(nombres="Otro estudiante ficticio", codigo_personal="TEST-HTTP-001")
        response = self.post_integrado(datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Estudiante.objects.count(), 1)
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_posible_duplicado_advierte_sin_fusionar_y_exige_confirmacion_explicita(self):
        self.registrar()
        datos = self.obtener_datos()
        response = self.post_integrado(datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Estudiante.objects.count(), 1)
        confirmed = self.post_integrado({**datos, "confirmar_nuevo": "on"})
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(Estudiante.objects.count(), 2)
        self.assertEqual(Encargado.objects.count(), 2)
        self.assertEqual(Inscripcion.objects.count(), 2)

    def test_reutilizar_expediente_del_mismo_ciclo_no_crea_otra_inscripcion(self):
        first = self.registrar()
        datos = self.obtener_datos(parametros={"estudiante": str(first.estudiante.numero_expediente)})
        response = self.post_integrado(datos)
        self.assertIn(response.status_code, (200, 302))
        self.assertEqual(Estudiante.objects.count(), 1)
        self.assertEqual(Encargado.objects.count(), 1)
        self.assertEqual(EstudianteEncargado.objects.count(), 1)
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_expediente_existente_se_reutiliza_sin_editar_personales_o_encargado(self):
        alumno = Estudiante.objects.create(
            nombres="Estudiante previo ficticio", apellidos="Expediente reutilizable",
            primer_apellido="Expediente reutilizable", apellidos_pendientes_revision=False,
            fecha_nacimiento=date(2021, 2, 3), sexo="HOMBRE", codigo_personal="REUSE-HTTP-001",
            direccion="Dirección previa ficticia", posee_telefono_propio=True, telefono_propio="55554444",
        )
        encargado = Encargado.objects.create(
            nombres="Contacto previo ficticio", apellidos="Reutilizable", telefono="55556666",
            primer_apellido="Reutilizable",
        )
        relacion = EstudianteEncargado.objects.create(
            estudiante=alumno, encargado=encargado, parentesco="PADRE", principal=True,
        )
        before_student = Estudiante.objects.values().get(pk=alumno.pk)
        before_guardian = Encargado.objects.values().get(pk=encargado.pk)
        before_relationship = EstudianteEncargado.objects.values().get(pk=relacion.pk)
        datos = self.obtener_datos(
            parametros={"estudiante": str(alumno.numero_expediente)},
            nombres="Cambio no autorizado", direccion="Otra dirección no autorizada",
            encargado_telefono="55559999", fotografia=imagen_ficticia(),
        )
        response = self.post_integrado(datos)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Inscripcion.objects.get().estudiante_id, alumno.pk)
        self.assertEqual(Estudiante.objects.count(), 1)
        self.assertEqual(Encargado.objects.count(), 1)
        self.assertEqual(EstudianteEncargado.objects.count(), 1)
        self.assertEqual(Estudiante.objects.values().get(pk=alumno.pk), before_student)
        self.assertEqual(Encargado.objects.values().get(pk=encargado.pk), before_guardian)
        self.assertEqual(EstudianteEncargado.objects.values().get(pk=relacion.pk), before_relationship)
        self.assertEqual(self.archivos_media(), [])

    def test_reutilizacion_en_2027_conserva_preinscripcion_historica_del_otro_ciclo(self):
        alumno = Estudiante.objects.create(
            nombres="Expediente histórico ficticio", apellidos="Reutilizable",
            primer_apellido="Reutilizable", apellidos_pendientes_revision=False,
            fecha_nacimiento=date(2021, 2, 3), sexo="HOMBRE", direccion="Dirección histórica ficticia",
        )
        encargado = Encargado.objects.create(nombres="Contacto histórico ficticio", apellidos="Prueba", primer_apellido="Prueba", telefono="55556666", cui="1234567890123")
        EstudianteEncargado.objects.create(estudiante=alumno, encargado=encargado, parentesco="PADRE", principal=True)
        ciclo_anterior = CicloEscolar.objects.create(anio=2026, activo=True)
        oferta_anterior = OfertaAcademica.objects.create(
            ciclo_escolar=ciclo_anterior, jornada=self.oferta.jornada, nivel=self.oferta.nivel,
            grado=self.oferta.grado, disponible=True,
        )
        tarifa_anterior = self.oferta.tarifa_vigente.__class__.objects.create(
            oferta=oferta_anterior, inscripcion=self.oferta.tarifa_vigente.inscripcion,
            mensualidad=self.oferta.tarifa_vigente.mensualidad,
        )
        anterior = inscripcion_historica_de_modelo(
            estudiante=alumno, ciclo_escolar=ciclo_anterior, oferta=oferta_anterior,
            registrado_por=self.registrador, tarifa=tarifa_anterior,
            costo_inscripcion=tarifa_anterior.inscripcion, costo_mensualidad=tarifa_anterior.mensualidad,
        )
        before = Inscripcion.objects.values().get(pk=anterior.pk)
        datos = self.obtener_datos(parametros={"estudiante": str(alumno.numero_expediente)})
        self.assertEqual(self.post_integrado(datos).status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 2)
        self.assertEqual(Estudiante.objects.count(), 1)
        self.assertEqual(Encargado.objects.count(), 1)
        self.assertEqual(Encargado.objects.get(pk=encargado.pk).cui, "1234567890123")
        self.assertEqual(Inscripcion.objects.values().get(pk=anterior.pk), before)
        self.assertTrue(Inscripcion.objects.filter(estudiante=alumno, ciclo_escolar__anio=2027).exists())

    def test_falla_del_vinculo_revierte_toda_transaccion_y_retira_archivo_nuevo(self):
        datos = self.obtener_datos(fotografia=imagen_ficticia())
        with patch.object(EstudianteEncargado, "save", side_effect=ValidationError("Fallo ficticio de relación")):
            response = self.post_integrado(datos)
        self.assertEqual(response.status_code, 200)
        for modelo in (Estudiante, Encargado, EstudianteEncargado, Inscripcion):
            self.assertEqual(modelo.objects.count(), 0)
        self.assertEqual(self.archivos_media(), [])

    def test_tarifa_se_toma_del_servidor_y_se_conserva_en_la_ficha(self):
        registro = self.registrar(self.primaria)
        response = self.client.get(reverse("inscripciones:ficha", args=[registro.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "260")
        self.assertContains(response, "150")
        self.assertEqual(registro.costo_inscripcion, self.primaria.tarifa_vigente.inscripcion)
        self.assertEqual(registro.costo_mensualidad, self.primaria.tarifa_vigente.mensualidad)

    def test_ficha_muestra_datos_personales_contacto_procedencia_y_estado(self):
        registro = self.registrar(telefono_propio="55559876", posee_telefono_propio="on")
        response = self.client.get(reverse("inscripciones:ficha", args=[registro.pk]))
        self.assertEqual(response.status_code, 200)
        for expected in (
            registro.estudiante.codigo_expediente, "Elena ficticia", "Prueba HTTP", "55551234",
            "55559876", "2027", "Prekinder", "Preinscrito", "Colegio Santiago Apóstol",
            "Observación ficticia de pruebas HTTP", "Dirección ficticia exclusiva de pruebas",
        ):
            with self.subTest(expected=expected):
                self.assertContains(response, expected)
        self.assertNotContains(response, 'name="estado"')
        self.assertNotContains(response, 'name="observaciones"')

    def test_listado_no_divulga_telefonos_direcciones_ni_observaciones(self):
        registro = self.registrar()
        response = self.client.get(reverse("inscripciones:listado"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, registro.estudiante.codigo_expediente)
        self.assertContains(response, reverse("inscripciones:ficha", args=[registro.pk]))
        self.assertNotContains(response, "55551234")
        self.assertNotContains(response, "Dirección ficticia exclusiva de pruebas")
        self.assertNotContains(response, "Observación ficticia de pruebas HTTP")

    def test_listado_busca_por_nombre_apellido_codigo_y_expediente(self):
        registro = self.registrar(codigo_personal="TEST-SEARCH-001")
        for query in ("Elena", "Prueba HTTP", "TEST-SEARCH-001", registro.estudiante.codigo_expediente):
            with self.subTest(query=query):
                response = self.client.get(reverse("inscripciones:listado"), {"q": query})
                self.assertContains(response, reverse("inscripciones:ficha", args=[registro.pk]))
        response = self.client.get(reverse("inscripciones:listado"), {"q": "Sin coincidencia ficticia"})
        self.assertNotContains(response, reverse("inscripciones:ficha", args=[registro.pk]))

    def test_filtros_academicos_y_estado_excluyen_registros_que_no_corresponden(self):
        registro = self.registrar()
        ofert = registro.oferta
        matching = {
            "ciclo_escolar": ofert.ciclo_escolar_id, "jornada": ofert.jornada_id,
            "nivel": ofert.nivel_id, "grado": ofert.grado_id, "estado": "PREINSCRITO",
        }
        for campo, value in matching.items():
            with self.subTest(campo=campo):
                response = self.client.get(reverse("inscripciones:listado"), {campo: value})
                self.assertContains(response, reverse("inscripciones:ficha", args=[registro.pk]))
        for query in ({"nivel": self.primaria.nivel_id}, {"estado": "INSCRITO"}, {"estado": "ANULADO"}):
            with self.subTest(query=query):
                response = self.client.get(reverse("inscripciones:listado"), query)
                self.assertNotContains(response, reverse("inscripciones:ficha", args=[registro.pk]))

    def test_filtros_incorrectos_y_busqueda_con_comillas_no_producen_error_500(self):
        for query in ({"nivel": "abc"}, {"grado": "-1"}, {"ciclo_escolar": "no-numérico"}, {"q": "' OR 1=1 --"}):
            with self.subTest(query=query):
                response = self.client.get(reverse("inscripciones:listado"), query)
                self.assertEqual(response.status_code, 200)

    def test_listado_pagina_y_evitar_n_mas_uno_en_relaciones(self):
        self.registrar()
        with CaptureQueriesContext(connection) as consultas_una_fila:
            self.client.get(reverse("inscripciones:listado"))
        for number in range(26):
            alumno = Estudiante.objects.create(
                nombres=f"Estudiante ficticio {number}", apellidos="Paginación pruebas",
                fecha_nacimiento=date(2022, 5, 1), sexo="HOMBRE", direccion="Dirección ficticia",
            )
            encargado = Encargado.objects.create(nombres="Contacto ficticio", apellidos="Paginación", telefono="55551234")
            EstudianteEncargado.objects.create(
                estudiante=alumno, encargado=encargado, parentesco="PADRE", principal=True,
            )
            inscripcion_historica_de_modelo(
                estudiante=alumno, ciclo_escolar=self.oferta.ciclo_escolar, oferta=self.oferta,
                registrado_por=self.registrador, tarifa=self.oferta.tarifa_vigente,
                costo_inscripcion=self.oferta.tarifa_vigente.inscripcion,
                costo_mensualidad=self.oferta.tarifa_vigente.mensualidad,
                estudia_en_colegio=True,
            )
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("inscripciones:listado"))
        page = response.context["page_obj"]
        self.assertLess(len(page.object_list), Inscripcion.objects.count())
        self.assertGreater(page.paginator.num_pages, 1)
        self.assertLessEqual(
            len(queries), len(consultas_una_fila) + 3,
            "Mostrar una página completa debe mantener el número de consultas sin crecer por cada fila.",
        )
        next_response = self.client.get(reverse("inscripciones:listado"), {"page": 2})
        self.assertEqual(next_response.context["page_obj"].number, 2)

    def test_ficha_inexistente_devuelve_404_sin_revelar_otro_expediente(self):
        self.assertEqual(self.client.get(reverse("inscripciones:ficha", args=[999999])).status_code, 404)

    def test_busqueda_para_reutilizar_no_incluye_contactos_ni_direcciones(self):
        registro = self.registrar(codigo_personal="TEST-LOOKUP-001")
        response = self.client.get(reverse("inscripciones:buscar_estudiantes"), {"q": "TEST-LOOKUP-001"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-student-search')
        self.assertContains(response, 'id="student-search-results"')
        self.assertContains(response, 'inscripciones/js/buscar_estudiantes.js')
        self.assertContains(response, 'name="q"')
        self.assertContains(response, 'type="submit"')
        self.assertContains(response, str(registro.estudiante.numero_expediente))
        self.assertNotContains(response, "55551234")
        self.assertNotContains(response, "Dirección ficticia exclusiva de pruebas")
        self.assertNotContains(response, "Observación ficticia de pruebas HTTP")
