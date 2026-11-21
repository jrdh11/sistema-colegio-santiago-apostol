"""Regresiones de apellidos, familias y antecedentes ficticios SIRE."""

from datetime import date
from io import BytesIO, StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import models
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION
from apps.estudiantes.models import (Encargado, Estudiante, EstudianteEncargado,
    FamiliaEncargado, FamiliaEstudiante, ImportacionSIRE, RegistroSIRE)
from apps.pagos import evento_services
from apps.pagos.evento_models import SolicitudEvento
from apps.pagos import test_eventos as _eventos_tests
from apps.pagos import test_pagos_completos as _pagos_tests
from apps.inscripciones import test_http as _registro_tests


class IdentidadYPrecargaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        cls.actor = get_user_model().objects.create_user(username="sire_ficticio_pre01")
        cls.actor.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))

    def test_apellidos_compuestos_y_parentescos_sin_division_historica(self):
        antiguo = Estudiante.objects.create(nombres="Ana", apellidos="De León De Paz",
            fecha_nacimiento=date(2018, 1, 1), sexo="MUJER", direccion="Lugar ficticio")
        self.assertTrue(antiguo.apellidos_pendientes_revision)
        self.assertEqual(antiguo.primer_apellido, "")
        nuevo = Estudiante.objects.create(nombres="Luis", apellidos="De la Cruz Del Cid",
            primer_apellido="De la Cruz", segundo_apellido="Del Cid",
            apellidos_pendientes_revision=False, fecha_nacimiento=date(2018, 1, 2),
            sexo="HOMBRE", direccion="Lugar ficticio")
        self.assertEqual(nuevo.nombre_completo, "Luis De la Cruz Del Cid")
        for parentesco in ("ABUELO", "TIO", "HERMANO", "PRIMO"):
            encargado = Encargado.objects.create(nombre_completo=f"Pariente ficticio {parentesco}", telefono="55551234")
            relacion = EstudianteEncargado.objects.create(estudiante=nuevo, encargado=encargado,
                parentesco=parentesco, principal=parentesco == "ABUELO")
            self.assertEqual(relacion.parentesco, parentesco)

    def test_carga_excel_correspondencia_duplicados_y_busqueda_privada(self):
        from openpyxl import Workbook

        libro = Workbook(); hoja = libro.active
        hoja.append(["Nombre exportado", "Apellido tal como figura", "Código SIRE", "Fecha", "Nivel 2026", "Grado 2026"])
        hoja.append(["María", "De la Cruz Del Cid", "SIRE-001", "2018-01-03", "Primaria", "Primero"])
        hoja.append(["María", "De la Cruz Del Cid", "SIRE-001", "2018-01-03", "Primaria", "Primero"])
        hoja.append(["Carlos", "Del Cid", "", "", "Básico", "Segundo"])
        contenido = BytesIO(); libro.save(contenido)
        self.client.force_login(self.actor)
        url = reverse("inscripciones:importar_sire")
        carga = self.client.post(url, {"accion": "CARGAR", "archivo": SimpleUploadedFile(
            "sire-ficticio.xlsx", contenido.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        self.assertEqual(carga.status_code, 200)
        lote = ImportacionSIRE.objects.get()
        self.assertEqual(RegistroSIRE.objects.count(), 0)
        mapeo = self.client.post(url, {"lote": str(lote.identificador), "accion": "MAPEAR",
            "nombres": "0", "apellidos_originales": "1", "codigo_personal": "2", "fecha_nacimiento": "3",
            "nivel_2026": "4", "grado_2026": "5"})
        self.assertEqual(mapeo.status_code, 200)
        confirmar = self.client.post(url, {"lote": str(lote.identificador), "accion": "CONFIRMAR", "confirmar": "on"})
        self.assertEqual(confirmar.status_code, 200)
        lote.refresh_from_db()
        self.assertEqual((lote.importados, lote.omitidos, lote.errores), (2, 1, 1))
        self.assertEqual(RegistroSIRE.objects.count(), 2)
        antecedente = RegistroSIRE.objects.get(codigo_personal="SIRE-001")
        self.assertEqual((antecedente.datos["nivel_2026"], antecedente.datos["grado_2026"]),
                         ("Primaria", "Primero"))
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(self.client.post(url, {"lote": str(lote.identificador), "accion": "CONFIRMAR", "confirmar": "on"}).status_code, 200)
        self.assertEqual(RegistroSIRE.objects.count(), 2)
        encontrado = self.client.get(reverse("inscripciones:buscar_sire"), {"q": "María", "token": "prueba"})
        self.assertEqual(encontrado.status_code, 200)
        self.assertEqual(len(encontrado.json()["resultados"]), 1)
        self.assertEqual(encontrado.json()["resultados"][0]["grado_2026"], "Primero")
        from apps.estudiantes.sire import validar_seleccion
        encontrado = encontrado.json()["resultados"][0]
        datos = {"nombres": "María", "fecha_nacimiento": "2018-01-03", "codigo_personal": "SIRE-001",
                 "primer_apellido": "", "segundo_apellido": ""}
        with self.assertRaises(ValidationError):
            validar_seleccion(actor=self.actor, seleccion=encontrado["seleccion"], token="prueba", datos=datos)
        datos["primer_apellido"] = "De la Cruz"
        datos["segundo_apellido"] = "Del Cid"
        self.assertEqual(validar_seleccion(actor=self.actor, seleccion=encontrado["seleccion"],
                                           token="prueba", datos=datos), antecedente)
        from apps.inscripciones.forms import PreinscripcionForm
        formulario = PreinscripcionForm({"accion_registro": "PAGO", "nombres": "María",
            "apellidos": "De la Cruz Del Cid"}, actor=self.actor)
        self.assertFalse(formulario.is_valid())
        self.assertIn("primer_apellido", formulario.errors)
        self.client.logout()
        self.assertNotEqual(self.client.get(reverse("inscripciones:buscar_sire"), {"q": "María"}).status_code, 200)


class FamiliasEventosTests(TransactionTestCase):
    serialized_rollback = True
    datos = _pagos_tests.PagosCompletosTests.datos
    obtener_datos = _pagos_tests.PagosCompletosTests.obtener_datos
    registrar = _pagos_tests.PagosCompletosTests.registrar
    cuota = _pagos_tests.PagosCompletosTests.cuota
    post_integrado = _registro_tests.RegistroHTTPBase.post_integrado

    def setUp(self):
        _pagos_tests.PagosCompletosTests.setUp(self)

    def test_encargado_compartido_no_fusiona_familias_y_evento_agrupa_por_familia(self):
        uno = self.cuota().inscripcion
        dos = self.cuota().inscripcion
        responsable = uno.estudiante.encargado_principal.encargado
        models.QuerySet(model=EstudianteEncargado).filter(estudiante=dos.estudiante, principal=True).update(encargado=responsable)
        FamiliaEstudiante.objects.filter(estudiante=dos.estudiante).delete()
        self.client.force_login(self.coordinacion)
        self.assertEqual(self.client.post(reverse("inscripciones:asignar_familia", args=[dos.pk]),
            {"familia": "", "confirmar": "on"}).status_code, 302)
        self.assertNotEqual(FamiliaEstudiante.objects.get(estudiante=uno.estudiante).familia_id,
                            FamiliaEstudiante.objects.get(estudiante=dos.estudiante).familia_id)
        evento = _eventos_tests.EventosTests.evento(self, "FAMILIA")
        vista = evento_services.preview(actor=self.coordinacion, evento=evento)
        self.assertEqual(vista["cantidad"], 2)
        evento_services.publicar(actor=self.coordinacion, evento=evento, token=vista["token"], confirmado=True)
        self.assertEqual(SolicitudEvento.objects.filter(evento=evento).count(), 2)

    def test_seleccion_sire_se_vincula_solo_tras_cobro_y_no_por_nombre(self):
        from django.core import signing
        from apps.estudiantes.sire import SELECCION_SALT
        from apps.pagos.testing import asegurar_jornada_pruebas

        lote = ImportacionSIRE.objects.create(nombre_archivo="ficticio.xlsx", sha256="a" * 64,
            encabezados=["Nombres"], filas=[], correspondencia={"nombres": 0},
            estado="CONFIRMADA", creada_por=self.coordinacion)
        antecedente = RegistroSIRE.objects.create(importacion=lote, fila=2,
            datos={"nombres": "María", "primer_apellido": "De León", "segundo_apellido": "De Paz",
                "codigo_personal": "PRE-001", "fecha_nacimiento": "2022-01-01", "sexo": "MUJER"},
            codigo_personal="PRE-001")
        self.client.force_login(self.caja)
        asegurar_jornada_pruebas(actor=self.caja)
        datos = self.obtener_datos(nombres="María", apellidos="", primer_apellido="De León",
            segundo_apellido="De Paz", fecha_nacimiento="2022-01-01", sexo="MUJER",
            codigo_personal="PRE-001", encargado_nombre_completo="Contacto ficticio")
        datos["sire_seleccion"] = signing.dumps({"actor": self.caja.pk,
            "token": str(datos["token_registro"]), "registro": antecedente.pk,
            "codigo": antecedente.codigo_personal}, salt=SELECCION_SALT)
        datos["codigo_personal"] = "OTRO-CODIGO"
        rechazada = self.post_integrado(datos)
        self.assertEqual(rechazada.status_code, 200)
        self.assertFalse(Estudiante.objects.filter(codigo_personal="OTRO-CODIGO").exists())
        datos["codigo_personal"] = "PRE-001"
        respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 200)
        antecedente.refresh_from_db()
        self.assertIsNotNone(antecedente.estudiante_id)
        self.assertEqual(antecedente.estudiante.primer_apellido, "De León")
        self.assertFalse(antecedente.estudiante.apellidos_pendientes_revision)

    def test_familia_existente_se_reutiliza_sin_duplicar_encargado(self):
        from apps.inscripciones.encargados import seleccion_encargado
        from apps.inscripciones.models import Inscripcion

        primero = self.cuota().inscripcion
        responsable = primero.estudiante.encargado_principal.encargado
        familia = FamiliaEstudiante.objects.get(estudiante=primero.estudiante).familia
        self.client.force_login(self.caja)
        datos = self.obtener_datos(nombres="Otro hijo ficticio", apellidos="Familia",
            encargado_nombre_completo=responsable.nombre_completo,
            encargado_telefono=responsable.telefono,
            encargado_telefono_alternativo=responsable.telefono_alternativo,
            parentesco="TIO", familia=str(familia.pk))
        datos["encargado_seleccion"] = seleccion_encargado(self.caja, responsable, datos["token_registro"])
        respuesta = self.post_integrado(datos)
        self.assertEqual(respuesta.status_code, 200)
        segundo = Inscripcion.objects.get(estudiante__nombres="Otro hijo ficticio")
        self.assertEqual(FamiliaEstudiante.objects.get(estudiante=segundo.estudiante).familia_id, familia.pk)
        self.assertEqual(segundo.estudiante.encargado_principal.encargado_id, responsable.pk)
        evento = _eventos_tests.EventosTests.evento(self, "FAMILIA")
        vista = evento_services.preview(actor=self.coordinacion, evento=evento)
        self.assertEqual(vista["cantidad"], 1)
        evento_services.publicar(actor=self.coordinacion, evento=evento, token=vista["token"], confirmado=True)
        self.assertEqual(SolicitudEvento.objects.get(evento=evento).participantes.count(), 2)
        otro = self.cuota().inscripcion.estudiante.encargado_principal.encargado
        self.client.force_login(self.coordinacion)
        url = reverse("inscripciones:vincular_familia", args=[familia.identificador])
        self.assertEqual(self.client.post(url, {"encargado": otro.pk}).status_code, 200)
        self.assertFalse(FamiliaEncargado.objects.filter(familia=familia, encargado=otro).exists())
        self.assertEqual(self.client.post(url, {"encargado": otro.pk, "confirmar": "on"}).status_code, 302)
        self.assertTrue(FamiliaEncargado.objects.filter(familia=familia, encargado=otro).exists())
