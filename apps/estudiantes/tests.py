"""Expedientes y validaciones con datos ficticios exclusivamente en la base aislada."""

from datetime import date, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from .models import Encargado, Estudiante, EstudianteEncargado, calcular_edad
from .uploads import LimiteRegistroMiddleware


class EdadTests(SimpleTestCase):
    def test_dia_anterior_al_cumpleanos(self):
        self.assertEqual(calcular_edad(date(2010, 5, 10), date(2027, 5, 9)), 16)

    def test_dia_del_cumpleanos(self):
        self.assertEqual(calcular_edad(date(2010, 5, 10), date(2027, 5, 10)), 17)

    def test_fecha_de_nacimiento_actual(self):
        self.assertEqual(calcular_edad(date(2027, 1, 1), date(2027, 1, 1)), 0)

    def test_fecha_local_se_utiliza_como_referencia(self):
        with patch("apps.estudiantes.models.timezone.localdate", return_value=date(2027, 1, 2)):
            self.assertEqual(calcular_edad(date(2015, 1, 3)), 11)

    def test_nacimiento_en_dia_bisiesto(self):
        self.assertEqual(calcular_edad(date(2012, 2, 29), date(2027, 2, 28)), 14)
        self.assertEqual(calcular_edad(date(2012, 2, 29), date(2027, 3, 1)), 15)

    def test_solicitud_con_cuerpo_excesivo_se_rechaza_antes_de_parsear(self):
        request = RequestFactory().post("/inscripciones/nueva/", CONTENT_LENGTH=str(8 * 1024 * 1024))
        response = LimiteRegistroMiddleware(lambda _: self.fail("El cuerpo excesivo no debe procesarse."))(request)
        self.assertEqual(response.status_code, 400)


class ExpedientesTests(TestCase):
    def crear_estudiante(self, **extra):
        valores = dict(nombres="María  José", apellidos="López  Pérez", fecha_nacimiento=date(2016, 3, 15), sexo="MUJER", direccion="Dirección ficticia de pruebas")
        valores.update(extra)
        return Estudiante.objects.create(**valores)

    def test_identidad_uuid_no_depende_del_nombre_ni_conteo(self):
        primero, segundo = self.crear_estudiante(), self.crear_estudiante()
        self.assertNotEqual(primero.numero_expediente, segundo.numero_expediente)
        self.assertTrue(primero.codigo_expediente.startswith("CSA-"))
        self.assertEqual(len(primero.numero_expediente.hex), 32)

    def test_espacios_normalizados_sin_mayusculas_forzadas(self):
        estudiante = self.crear_estudiante(nombres="  María\tJosé  ", apellidos=" López\nPérez ")
        self.assertEqual(estudiante.nombres, "María José")
        self.assertEqual(estudiante.apellidos, "López Pérez")

    def test_edad_es_propiedad_no_columna(self):
        estudiante = self.crear_estudiante()
        self.assertNotIn("edad", {field.name for field in Estudiante._meta.fields})
        self.assertEqual(estudiante.edad, calcular_edad(estudiante.fecha_nacimiento))

    def test_fecha_futura_rechazada(self):
        with self.assertRaises(ValidationError):
            self.crear_estudiante(fecha_nacimiento=timezone.localdate() + timedelta(days=1))

    def test_codigos_opcionales_no_se_duplican_como_cadena_vacia(self):
        primero, segundo = self.crear_estudiante(codigo_personal=""), self.crear_estudiante()
        self.assertIsNone(primero.codigo_personal)
        self.assertIsNone(segundo.codigo_personal)

    def test_codigo_personal_es_unico_sin_diferenciar_caso(self):
        self.crear_estudiante(codigo_personal=" prueba-a ")
        with self.assertRaises(ValidationError):
            self.crear_estudiante(codigo_personal="PRUEBA-A")

    def test_telefono_propio_valido(self):
        estudiante = self.crear_estudiante(posee_telefono_propio=True, telefono_propio="51234567")
        self.assertEqual(estudiante.telefono_propio, "51234567")

    def test_telefono_propio_requiere_ocho_digitos_y_checkbox(self):
        for posee, telefono in ((True, ""), (False, "51234567"), (True, "1234567"), (True, "123456789"), (True, "abcdefgh")):
            with self.subTest(posee=posee, telefono=telefono), self.assertRaises(ValidationError):
                self.crear_estudiante(posee_telefono_propio=posee, telefono_propio=telefono)

    def test_expediente_no_se_edita_libremente(self):
        estudiante = self.crear_estudiante()
        estudiante.nombres = "Cambio ficticio no autorizado"
        with self.assertRaises(ValidationError):
            estudiante.save()

    def test_expediente_no_se_elimina_ordinariamente(self):
        estudiante = self.crear_estudiante()
        with self.assertRaises(ValidationError):
            estudiante.delete()

    def test_encargado_telefonos_validados(self):
        for telefono in ("1234567", "+50212345678", "abcdefgh"):
            with self.subTest(telefono=telefono), self.assertRaises(ValidationError):
                Encargado.objects.create(nombres="Contacto", apellidos="Ficticio", telefono=telefono)

    def test_otro_encargado_requiere_especificacion(self):
        estudiante = self.crear_estudiante()
        encargado = Encargado.objects.create(nombres="Contacto", apellidos="Ficticio", telefono="55551234")
        with self.assertRaises(ValidationError):
            EstudianteEncargado.objects.create(estudiante=estudiante, encargado=encargado, parentesco="OTRO", principal=True)

    def test_encargado_principal_unico_y_contactos_adicionales(self):
        estudiante = self.crear_estudiante()
        principal = Encargado.objects.create(nombres="Contacto", apellidos="Principal", telefono="55551234")
        otro = Encargado.objects.create(nombres="Contacto", apellidos="Adicional", telefono="55554321")
        EstudianteEncargado.objects.create(estudiante=estudiante, encargado=principal, parentesco="MADRE", principal=True)
        with self.assertRaises(ValidationError):
            EstudianteEncargado.objects.create(estudiante=estudiante, encargado=otro, parentesco="PADRE", principal=True)
        EstudianteEncargado.objects.create(estudiante=estudiante, encargado=otro, parentesco="OTRO", especificacion_parentesco="Tía", principal=False)
        self.assertEqual(estudiante.encargados.count(), 2)
        self.assertEqual(estudiante.encargado_principal.encargado, principal)

    def test_encargados_no_se_fusionan_por_nombres(self):
        primero = Encargado.objects.create(nombres="Contacto", apellidos="Ficticio", telefono="55551234")
        segundo = Encargado.objects.create(nombres="Contacto", apellidos="Ficticio", telefono="55551234")
        self.assertNotEqual(primero.pk, segundo.pk)
