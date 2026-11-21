"""Apellidos y paginación de lotes SIRE ficticios, sin datos institucionales."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION

from .models import ImportacionSIRE, RegistroSIRE
from .sire_grados import dividir_apellidos
from .sire import validar_seleccion


class SeparacionApellidosTests(SimpleTestCase):
    def test_particulas_y_conjuncion(self):
        casos = {
            "DE LEÓN RODRÍGUEZ": ("De León", "Rodríguez", False),
            "RODRÍGUEZ DE LEÓN": ("Rodríguez", "De León", False),
            "DE PAZ MORALES": ("De Paz", "Morales", False),
            "MORALES DE PAZ": ("Morales", "De Paz", False),
            "PÉREZ Y PÉREZ": ("Pérez", "y Pérez", False),
            "DE LEÓN Y DE LEÓN": ("De León", "y De León", False),
            "DE LA CRUZ DEL CID": ("De la Cruz", "Del Cid", False),
        }
        for fuente, esperado in casos.items():
            with self.subTest(fuente=fuente):
                self.assertEqual(dividir_apellidos(fuente), esperado)

    def test_ambiguos_permanecen_pendientes(self):
        self.assertEqual(dividir_apellidos("LÓPEZ GARCÍA PÉREZ"), ("López García Pérez", "", True))
        self.assertEqual(dividir_apellidos("DE LOS SANTOS"), ("De Los Santos", "", True))


class VistaPreviaPaginadaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        cls.actor = get_user_model().objects.create_user(username="sire_aj07_ficticio")
        cls.actor.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))

    def setUp(self):
        self.client.force_login(self.actor)
        filas = []
        for numero in range(2, 29):
            apellidos = "LÓPEZ GARCÍA PÉREZ" if numero == 2 else (
                "PÉREZ GARCÍA MORALES" if numero == 27 else "DE LEÓN RODRÍGUEZ")
            filas.append({"fila": numero, "valores": [f"Nombre Ficticio {numero}", apellidos,
                f"FIC{numero:04d}", "2018-01-02"]})
        self.lote = ImportacionSIRE.objects.create(nombre_archivo="aj07-ficticio.xlsx", sha256="a" * 64,
            creada_por=self.actor, encabezados=["Nombres", "Apellidos", "Código", "Fecha"], filas=filas,
            correspondencia={"nombres": 0, "apellidos_originales": 1, "codigo_personal": 2,
                "fecha_nacimiento": 3})
        self.url = reverse("inscripciones:importar_sire")

    def _campos(self, respuesta):
        return {nombre: valor for fila in respuesta.context["muestra"] if fila["apellidos_originales"]
                for nombre, valor in ((f"primer_apellido_{fila['fila']}", fila["primer_apellido"]),
                                      (f"segundo_apellido_{fila['fila']}", fila["segundo_apellido"]))}

    def test_correcciones_entre_paginas_e_importacion_completa(self):
        primera = self.client.get(self.url, {"lote": self.lote.identificador})
        self.assertEqual((len(primera.context["muestra"]), primera.context["total_filas"]), (25, 27))
        self.assertTrue(primera.context["muestra"][0]["revision_apellidos"])
        self.assertIn("Apellidos pendientes de revisión.", primera.context["muestra"][0]["incidencias"])
        self.assertContains(primera, "Página 1 de 2")
        self.assertNotContains(primera, "{'nombres':")
        campos = self._campos(primera)
        campos.update(primer_apellido_2="López García", segundo_apellido_2="Pérez")
        guardada = self.client.post(self.url + "?ir_a=2", {"accion": "GUARDAR_APELLIDOS",
            "lote": self.lote.identificador, "pagina": "1", **campos})
        self.assertEqual(guardada.status_code, 200)
        self.assertFalse(guardada.context["error"])
        self.assertEqual(guardada.context["pagina_obj"].number, 2)
        segunda = guardada
        self.assertEqual(len(segunda.context["muestra"]), 2)
        self.assertContains(segunda, "Anterior")
        campos = self._campos(segunda)
        campos.update(primer_apellido_27="Pérez", segundo_apellido_27="García Morales")
        guardada = self.client.post(self.url + "?ir_a=1", {"accion": "GUARDAR_APELLIDOS",
            "lote": self.lote.identificador, "pagina": "2", **campos})
        self.assertFalse(guardada.context["error"])
        self.assertEqual(guardada.context["pagina_obj"].number, 1)
        regreso = guardada
        self.assertEqual(regreso.context["muestra"][0]["primer_apellido"], "López García")
        segunda = self.client.get(self.url, {"lote": self.lote.identificador, "pagina": "2"})
        confirmado = self.client.post(self.url, {"accion": "CONFIRMAR", "confirmar": "on",
            "lote": self.lote.identificador, "pagina": "2", **self._campos(segunda)})
        self.assertEqual(confirmado.status_code, 200)
        self.lote.refresh_from_db()
        self.assertEqual((self.lote.importados, self.lote.omitidos, self.lote.errores), (27, 0, 0))
        self.assertEqual(RegistroSIRE.objects.filter(importacion=self.lote).count(), 27)
        revisado = RegistroSIRE.objects.get(importacion=self.lote, fila=2).datos
        self.assertEqual((revisado["primer_apellido"], revisado["segundo_apellido"], revisado["apellidos_originales"]),
            ("López García", "Pérez", "LÓPEZ GARCÍA PÉREZ"))
        self.assertEqual(RegistroSIRE.objects.get(importacion=self.lote, fila=27).datos["segundo_apellido"],
            "García Morales")
        encontrado = self.client.get(reverse("inscripciones:buscar_sire"),
            {"q": "FIC0002", "token": "aj07-ficticio"}).json()["resultados"][0]
        self.assertEqual((encontrado["primer_apellido"], encontrado["segundo_apellido"]),
            ("López García", "Pérez"))
        seleccion = {"nombres": "Nombre Ficticio 2", "primer_apellido": "López García",
            "segundo_apellido": "Pérez", "fecha_nacimiento": "2018-01-02", "codigo_personal": "FIC0002"}
        self.assertEqual(validar_seleccion(actor=self.actor, seleccion=encontrado["seleccion"],
            token="aj07-ficticio", datos=seleccion).fila, 2)
        with self.assertRaises(ValidationError):
            validar_seleccion(actor=self.actor, seleccion=encontrado["seleccion"],
                token="aj07-ficticio", datos={**seleccion, "segundo_apellido": "Morales"})
        posterior = self.client.post(self.url, {"accion": "GUARDAR_APELLIDOS",
            "lote": self.lote.identificador, "pagina": "1"})
        self.assertIn("ya no admite", posterior.context["error"])

    def test_no_permite_alterar_palabras_ni_guardar_filas_ajenas(self):
        primera = self.client.get(self.url, {"lote": self.lote.identificador})
        campos = self._campos(primera)
        campos["segundo_apellido_2"] = "Pérez Agregado"
        respuesta = self.client.post(self.url, {"accion": "GUARDAR_APELLIDOS",
            "lote": self.lote.identificador, "pagina": "1", **campos})
        self.assertIn("fila 2", respuesta.context["error"].lower())
        self.lote.refresh_from_db()
        self.assertNotIn("apellidos_revisados", self.lote.filas[0])
        campos = self._campos(primera)
        campos["primer_apellido_27"] = "Pérez"
        respuesta = self.client.post(self.url, {"accion": "GUARDAR_APELLIDOS",
            "lote": self.lote.identificador, "pagina": "1", **campos})
        self.assertIn("filas ajenas", respuesta.context["error"])
