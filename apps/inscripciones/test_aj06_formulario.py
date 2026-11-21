"""Regresiones aisladas para el CUI y la captura única de antecedentes."""

from django.urls import reverse

from apps.estudiantes.models import Estudiante

from .forms import InscripcionPagoForm
from .test_http import RegistroHTTPBase


class FormularioAJ06Tests(RegistroHTTPBase):
    def test_cui_obligatorio_en_nuevo_y_opcional_en_expediente_historico(self):
        datos = self.obtener_datos(cui="")
        formulario = InscripcionPagoForm(datos, actor=self.registrador)
        self.assertFalse(formulario.is_valid())
        self.assertIn("cui", formulario.errors)
        self.assertTrue(formulario.fields["cui"].required)

        historico = Estudiante.objects.create(nombres="Histórica", apellidos="Ficticia",
            primer_apellido="Ficticia", fecha_nacimiento="2010-01-01", sexo="MUJER",
            direccion="Dirección ficticia")
        reutilizacion = InscripcionPagoForm(actor=self.registrador, estudiante_existente=historico)
        self.assertFalse(reutilizacion.fields["cui"].required)

    def test_cui_invalido_y_duplicado_se_rechazan(self):
        datos = self.obtener_datos(cui="123")
        self.assertIn("cui", InscripcionPagoForm(datos, actor=self.registrador).errors)
        Estudiante.objects.create(nombres="Otro", apellidos="Ficticio", primer_apellido="Ficticio",
            fecha_nacimiento="2010-01-01", sexo="HOMBRE", direccion="Dirección ficticia",
            cui="1234567890123")
        datos["cui"] = "1234567890123"
        self.assertIn("cui", InscripcionPagoForm(datos, actor=self.registrador).errors)

    def test_nombres_es_el_unico_campo_de_busqueda_sire(self):
        respuesta = self.client.get(reverse("inscripciones:nueva"))
        self.assertContains(respuesta, 'data-sire-search')
        self.assertNotContains(respuesta, 'id="sire-query"')
        self.assertNotContains(respuesta, 'Escribe tres caracteres en Nombres para buscar')
        self.assertContains(respuesta, 'name="nombres"')
        self.assertContains(respuesta, 'data-local-today="')
        self.assertContains(respuesta, 'preinscripcion.js?v=csavis03-20261121')
        self.assertContains(respuesta, 'registro_ux.js?v=csavis03-20261121')
        self.assertContains(respuesta, 'CUI del estudiante<span class="field-required" aria-hidden="true"> *</span>')
