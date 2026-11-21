"""Revisión nominal SIRE con identidades sintéticas, sin tocar bases institucionales."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.core.role_catalog import ACADEMIC_COORDINATION

from .models import ImportacionSIRE, RegistroSIRE
from .sire import validar_seleccion


class RevisionSIRETests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        cls.actor = get_user_model().objects.create_user(username="revisor_sire_sintetico")
        cls.actor.groups.add(Group.objects.get(name=ACADEMIC_COORDINATION))
        cls.ajeno = get_user_model().objects.create_user(username="sin_permiso_sire_sintetico")

    def setUp(self):
        self.client.force_login(self.actor)
        self.lote = ImportacionSIRE.objects.create(nombre_archivo="sintetico.pdf", sha256="v" * 64,
            creada_por=self.actor, estado="CONFIRMADA")

    def _registro(self, codigo, incidencia):
        datos = {"nombres": "MAR IA", "primer_apellido": "LO P", "segundo_apellido": "",
            "apellidos_originales": "LO P", "fecha_nacimiento": "2018-01-02",
            "codigo_personal": codigo, "incidencia_lectura": incidencia}
        return RegistroSIRE.objects.create(importacion=self.lote, fila=2 if codigo == "SINT001" else 3,
            codigo_personal=codigo, datos=datos, incidencias=[incidencia])

    def _buscar(self, codigo):
        return self.client.get(reverse("inscripciones:buscar_sire"),
            {"q": codigo, "token": "vis04"}).json()["resultados"][0]

    def test_motivo_revision_autorizada_y_originales_conservados(self):
        incidencia = "Fila 2 de página 4: El nombre SIRE partido no coincide entre texto y tabla."
        registro = self._registro("SINT001", incidencia)
        encontrado = self._buscar("SINT001")
        self.assertFalse(encontrado["seleccionable"])
        self.assertIn("nombre SIRE partido", encontrado["motivo_no_seleccionable"])
        self.assertEqual(encontrado["revision_url"], reverse("inscripciones:revisar_sire", args=[registro.pk]))
        respuesta = self.client.post(encontrado["revision_url"], {"nombres": "MARÍA",
            "primer_apellido": "LÓPEZ", "segundo_apellido": "GARCÍA", "confirmar_verificacion": "on"})
        self.assertContains(respuesta, "Corrección registrada")
        registro.refresh_from_db()
        revision = registro.datos["revision_identidad"]
        self.assertEqual(revision["originales"]["nombres"], "MAR IA")
        self.assertEqual(revision["originales"]["incidencia_lectura"], incidencia)
        self.assertEqual((revision["actor_id"], revision["verificado_con_pdf"]), (self.actor.pk, True))
        self.assertTrue(revision["fecha"])
        self.assertEqual(registro.datos["incidencia_lectura"], "")
        self.assertEqual(registro.incidencias, [])
        encontrado = self._buscar("SINT001")
        self.assertTrue(encontrado["seleccionable"])
        self.assertEqual((encontrado["nombres"], encontrado["primer_apellido"], encontrado["segundo_apellido"]),
            ("María", "López", "García"))
        self.assertEqual(validar_seleccion(actor=self.actor, seleccion=encontrado["seleccion"], token="vis04",
            datos={"nombres": "MARÍA", "primer_apellido": "LÓPEZ", "segundo_apellido": "GARCÍA",
                "fecha_nacimiento": "2018-01-02", "codigo_personal": "SINT001"}).pk, registro.pk)

    def test_no_resuelve_cui_y_rechaza_revision_sin_permiso(self):
        incidencia = ("Fila 2 de página 4: El nombre SIRE partido no coincide entre texto y tabla. "
            "Fila 2 de página 4: el CUI no coincide entre texto y tabla.")
        registro = self._registro("SINT001", incidencia)
        url = reverse("inscripciones:revisar_sire", args=[registro.pk])
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"nombres": "MARÍA", "primer_apellido": "LÓPEZ",
            "confirmar_verificacion": "on"}).status_code, 403)
        self.client.force_login(self.actor)
        sin_confirmar = self.client.post(url, {"nombres": "MARÍA", "primer_apellido": "LÓPEZ",
            "segundo_apellido": "GARCÍA"})
        self.assertContains(sin_confirmar, "Confirma que verificaste")
        registro.refresh_from_db()
        self.assertNotIn("revision_identidad", registro.datos)
        self.client.post(url, {"nombres": "MARÍA", "primer_apellido": "LÓPEZ",
            "segundo_apellido": "GARCÍA", "confirmar_verificacion": "on"})
        registro.refresh_from_db()
        self.assertIn("CUI no coincide", registro.datos["incidencia_lectura"])
        self.assertEqual(len(registro.incidencias), 1)
        self.assertIn("CUI no coincide", registro.incidencias[0])
        self.assertFalse(self._buscar("SINT001")["seleccionable"])

    def test_confirmacion_obligatoria_y_guardado_atomico_entre_paginas(self):
        filas = []
        incidencia = "Fila 2 de página 4: El nombre SIRE partido no coincide entre texto y tabla."
        for numero in range(2, 28):
            filas.append({"fila": numero, "valores": ["MAR IA" if numero == 2 else "ANA",
                "LO P" if numero == 2 else "LÓPEZ GARCÍA", f"SINT{numero:03}", "2018-01-02",
                incidencia if numero == 2 else ""]})
        lote = ImportacionSIRE.objects.create(nombre_archivo="borrador-sintetico.pdf", sha256="b" * 64,
            creada_por=self.actor, encabezados=["Nombres", "Apellidos", "Código", "Fecha", "Incidencia"],
            filas=filas, correspondencia={"nombres": 0, "apellidos_originales": 1,
                "codigo_personal": 2, "fecha_nacimiento": 3, "incidencia_lectura": 4})
        url = reverse("inscripciones:importar_sire")
        vista = self.client.get(url, {"lote": lote.identificador})
        self.assertContains(vista, "Guardar correcciones y pasar a la siguiente página")
        campos = {f"{tipo}_{fila['fila']}": fila[tipo] for fila in vista.context["muestra"]
            for tipo in ("primer_apellido", "segundo_apellido") if fila["apellidos_originales"]}
        campos.update(nombres_2="MARÍA", primer_apellido_2="LÓPEZ", segundo_apellido_2="GARCÍA")
        payload = {"accion": "GUARDAR_APELLIDOS", "lote": str(lote.identificador), "pagina": "1", **campos}
        error = self.client.post(url + "?ir_a=2", payload)
        self.assertEqual(error.context["pagina_obj"].number, 1)
        self.assertIn("Fila 2", error.context["error"])
        lote.refresh_from_db()
        self.assertNotIn("revision_identidad", lote.filas[0])
        payload["verificado_2"] = "on"
        payload["segundo_apellido_3"] = "Apellido inventado"
        error_tardia = self.client.post(url + "?ir_a=2", payload)
        self.assertEqual(error_tardia.context["pagina_obj"].number, 1)
        self.assertIn("fila 3", error_tardia.context["error"].lower())
        lote.refresh_from_db()
        self.assertNotIn("revision_identidad", lote.filas[0])
        payload["segundo_apellido_3"] = campos["segundo_apellido_3"]
        guardado = self.client.post(url + "?ir_a=2", payload)
        self.assertEqual(guardado.context["pagina_obj"].number, 2)
        lote.refresh_from_db()
        self.assertEqual(lote.filas[0]["revision_identidad"]["originales"]["nombres"], "MAR IA")
        regreso = self.client.get(url, {"lote": lote.identificador, "pagina": 1})
        self.assertEqual(regreso.context["muestra"][0]["datos"]["nombres"], "MARÍA")
