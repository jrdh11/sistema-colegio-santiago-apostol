"""Cobertura focalizada del formulario de cuotas extraordinarias (base aislada)."""
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db.models import Q
from django.test import TestCase

from apps.academico.models import CicloEscolar, OfertaAcademica
from .evento_forms import EventoForm


class EventoFormMejorasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_oferta_2027", stdout=StringIO())
        cls.ciclo = CicloEscolar.objects.get(anio=2027)
        cls.oferta = OfertaAcademica.objects.filter(
            ciclo_escolar=cls.ciclo, disponible=True,
        ).select_related("jornada", "nivel").first()

    def datos(self, **otros):
        return {
            "nombre": "Actividad ficticia",
            "descripcion": "Solo prueba aislada",
            "ciclo": str(self.ciclo.pk),
            "fecha_limite": "2027-03-15",
            "monto": "25.00",
            "modalidad": "ESTUDIANTE",
            "alcance": "OFERTAS",
            "voluntaria": "on",
            **otros,
        }

    def test_ciclo_activo_predeterminado_y_campo_eliminado(self):
        with patch("apps.pagos.evento_forms.timezone.localdate", return_value=date(2026, 11, 14)):
            form = EventoForm()
        self.assertEqual(form.initial["ciclo"], self.ciclo.pk)
        self.assertNotIn("fundamento", form.fields)

    def test_jornada_y_nivel_incluyen_ofertas_del_mismo_ciclo_sin_duplicar(self):
        jornada = self.oferta.jornada
        nivel = self.oferta.nivel
        form = EventoForm(self.datos(jornadas=[str(jornada.pk)], niveles=[str(nivel.pk)]))
        self.assertTrue(form.is_valid(), form.errors)
        esperadas = set(OfertaAcademica.objects.filter(
            ciclo_escolar=self.ciclo, disponible=True,
        ).filter(Q(jornada=jornada) | Q(nivel=nivel)).values_list("pk", flat=True))
        actuales = [oferta.pk for oferta in form.cleaned_data["ofertas"]]
        self.assertEqual(set(actuales), esperadas)
        self.assertEqual(len(actuales), len(esperadas))

    def test_alcance_general_no_requiere_ofertas(self):
        form = EventoForm(self.datos(alcance="GENERAL"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.cleaned_data["ofertas"])

    def test_alcance_general_rechaza_grupos_inyectados(self):
        form = EventoForm(self.datos(alcance="GENERAL", jornadas=[str(self.oferta.jornada_id)]))
        self.assertFalse(form.is_valid())

    def test_ciclo_no_numerico_se_rechaza_sin_error_de_servidor(self):
        form = EventoForm(self.datos(ciclo="texto-invalido"))
        self.assertFalse(form.is_valid())
