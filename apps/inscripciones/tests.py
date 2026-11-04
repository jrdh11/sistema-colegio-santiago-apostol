"""Invariantes del expediente y el registro, exclusivamente en SQLite de pruebas."""

import uuid
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, OperationalError, models, transaction
from django.test import TestCase

from apps.academico.models import CicloEscolar, OfertaAcademica, TarifaAcademica
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado

from .forms import PreinscripcionForm, edad_en_fecha
from .models import COLEGIO, Inscripcion
from apps.pagos.testing_historico import preinscripcion_historica as registrar_preinscripcion


class PreinscripcionModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("configurar_roles", stdout=StringIO())
        call_command("configurar_oferta_2027", stdout=StringIO())
        cls.actor = get_user_model().objects.create_user(username="registro_unidad_ficticio")
        cls.actor.groups.add(Group.objects.get(name="Secretaría"))
        cls.oferta = OfertaAcademica.objects.get(nivel__codigo="preprimaria", grado__codigo="prekinder")
        cls.otro = get_user_model().objects.create_user(username="sin_permiso_unidad_ficticio")

    def datos(self, **extra):
        return {
            "nombres": "Nombre Ficticio", "apellidos": "Apellido Ficticio", "fecha_nacimiento": date(2020, 4, 12), "sexo": "MUJER",
            "codigo_personal": "", "posee_telefono_propio": False, "telefono_propio": "", "direccion": "Dirección ficticia de pruebas",
            "oferta": self.oferta, "encargado_nombres": "Encargado Ficticio", "encargado_apellidos": "Pruebas", "encargado_telefono": "23456789",
            "encargado_telefono_alternativo": "", "parentesco": "MADRE", "especificacion_parentesco": "",
            "tipo_ingreso": "PENDIENTE", "estudia_en_colegio": False, "establecimiento_origen": "", "tipo_establecimiento": "", "observaciones": "",
            **extra,
        }

    def registrar(self, **extra):
        registro, creada = registrar_preinscripcion(actor=self.actor, datos=self.datos(**extra), token_registro=uuid.uuid4())
        self.assertTrue(creada)
        return registro

    def test_registro_atómico_crea_estudiante_encargado_relacion_e_inscripcion(self):
        registro = self.registrar()
        self.assertEqual((Estudiante.objects.count(), Encargado.objects.count(), EstudianteEncargado.objects.count(), Inscripcion.objects.count()), (1, 1, 1, 1))
        self.assertEqual(registro.estado, Inscripcion.Estado.PREINSCRITO)
        self.assertEqual(registro.registrado_por, self.actor)
        self.assertIsNotNone(registro.fecha_registro)
        self.assertTrue(registro.estudiante.encargados.get().principal)

    def test_prekinder_no_requiere_procedencia(self):
        registro = self.registrar()
        self.assertEqual(registro.establecimiento_origen, "")
        self.assertEqual(registro.tipo_establecimiento, "")

    def test_otros_grados_requieren_procedencia_y_revierten_todo(self):
        oferta = OfertaAcademica.objects.get(nivel__codigo="primaria", grado__codigo="primero")
        with self.assertRaises(ValidationError):
            self.registrar(oferta=oferta)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Encargado.objects.count(), 0)

    def test_mismo_colegio_normaliza_establecimiento_y_tipo_en_servidor(self):
        registro = self.registrar(estudia_en_colegio=True, establecimiento_origen="Valor del navegador", tipo_establecimiento="PUBLICO")
        self.assertEqual(registro.establecimiento_origen, COLEGIO)
        self.assertEqual(registro.tipo_establecimiento, "PRIVADO")

    def test_procedencia_acepta_publico_y_privado(self):
        for index, tipo in enumerate(("PUBLICO", "PRIVADO")):
            registro = self.registrar(nombres=f"Estudiante {index} Ficticio", establecimiento_origen="Escuela de pruebas", tipo_establecimiento=tipo)
            self.assertEqual(registro.tipo_establecimiento, tipo)

    def test_tipo_origen_invalido_no_persiste_expedientes(self):
        with self.assertRaises(ValidationError):
            self.registrar(establecimiento_origen="Escuela ficticia", tipo_establecimiento="AMBOS")
        self.assertEqual(Estudiante.objects.count(), 0)

    def test_tarifa_y_costos_son_del_servidor(self):
        registro = self.registrar(costo_inscripcion=Decimal("0.01"), costo_mensualidad=Decimal("0.02"), estado="INSCRITO")
        self.assertEqual((registro.costo_inscripcion, registro.costo_mensualidad, registro.moneda), (Decimal("250.00"), Decimal("140.00"), "GTQ"))
        self.assertEqual(registro.estado, "PREINSCRITO")

    def test_snapshot_preserva_costos_al_revisar_tarifa(self):
        registro = self.registrar()
        tarifa = registro.tarifa
        tarifa.activo = False
        tarifa.save(update_fields=["activo"])
        TarifaAcademica.objects.create(oferta=tarifa.oferta, revision=2, inscripcion=Decimal("299.00"), mensualidad=Decimal("199.00"))
        registro.refresh_from_db()
        self.assertEqual((registro.costo_inscripcion, registro.costo_mensualidad), (Decimal("250.00"), Decimal("140.00")))
        registro.full_clean()

    def test_oferta_no_disponible_rechaza_registro(self):
        self.oferta.disponible = False
        self.oferta.save(update_fields=["disponible"])
        with self.assertRaises(ValidationError):
            self.registrar()
        self.assertEqual(Estudiante.objects.count(), 0)

    def test_oferta_sin_tarifa_vigente_rechaza_registro(self):
        tarifa = self.oferta.tarifa_vigente
        tarifa.activo = False
        tarifa.save(update_fields=["activo"])
        with self.assertRaises(ValidationError):
            self.registrar()
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_ciclo_de_inscripcion_no_puede_ser_ajeno_a_oferta(self):
        registro = self.registrar()
        otro = CicloEscolar.objects.create(anio=2028)
        registro.pk = None
        registro._state.adding = True
        registro.token_registro = uuid.uuid4()
        registro.ciclo_escolar = otro
        with self.assertRaises(ValidationError):
            registro.save()

    def test_no_cambia_estado_a_inscrito_o_anulado(self):
        registro = self.registrar()
        for estado in ("INSCRITO", "ANULADO"):
            registro.estado = estado
            with self.assertRaises(ValidationError):
                registro.save()
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "PREINSCRITO")

    def test_cambiar_pk_no_permite_insertar_estado_manual_en_otro_ciclo(self):
        original = self.registrar()
        ciclo_alternativo = CicloEscolar.objects.create(anio=2028)
        for nueva_pk in (original.pk + 1000000, None):
            with self.subTest(pk=nueva_pk):
                registro = Inscripcion.objects.get(pk=original.pk)
                registro.pk = nueva_pk
                registro.ciclo_escolar = ciclo_alternativo
                registro.estado = "INSCRITO"
                registro.token_registro = uuid.uuid4()
                with self.assertRaisesRegex(ValidationError, "identificador fue modificado"):
                    registro.save()
        original.refresh_from_db()
        self.assertEqual(Inscripcion.objects.count(), 1)
        self.assertEqual(original.estado, "PREINSCRITO")
        self.assertEqual(original.ciclo_escolar.anio, 2027)

    def test_nuevas_inscripciones_no_admiten_estados_posteriores(self):
        registro = self.registrar()
        registro.pk = None
        registro._state.adding = True
        registro.token_registro = uuid.uuid4()
        registro.estado = "INSCRITO"
        with self.assertRaises(ValidationError):
            registro.save()

    def test_no_edita_observaciones_usuario_fecha_o_identidad_registrada(self):
        registro = self.registrar()
        for field, value in (("observaciones", "Cambio no autorizado"), ("registrado_por", self.otro), ("token_registro", uuid.uuid4()), ("costo_inscripcion", Decimal("1.00"))):
            with self.subTest(field=field):
                registro.refresh_from_db()
                setattr(registro, field, value)
                with self.assertRaises(ValidationError):
                    registro.save()

    def test_queryset_update_y_delete_no_eluden_inmutabilidad(self):
        registro = self.registrar()
        with self.assertRaises(ValidationError):
            Inscripcion.objects.filter(pk=registro.pk).update(estado="INSCRITO")
        with self.assertRaises(ValidationError):
            Inscripcion.objects.filter(pk=registro.pk).delete()
        with self.assertRaises(ValidationError):
            registro.delete()
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_unicidad_vigente_tambien_protegida_por_base_de_datos(self):
        registro = self.registrar()
        registro.pk = None
        registro._state.adding = True
        registro.token_registro = uuid.uuid4()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                # Bypass deliberado del clean solo en la base aislada de pruebas.
                models.Model.save(registro, force_insert=True)
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_token_propio_es_idempotente(self):
        token = uuid.uuid4()
        primero, creada = registrar_preinscripcion(actor=self.actor, datos=self.datos(), token_registro=token)
        segundo, creada_segunda = registrar_preinscripcion(actor=self.actor, datos=self.datos(), token_registro=token)
        self.assertTrue(creada)
        self.assertFalse(creada_segunda)
        self.assertEqual(primero.pk, segundo.pk)
        self.assertEqual(Estudiante.objects.count(), 1)

    def test_otro_usuario_no_puede_reutilizar_token_de_tercero(self):
        token = uuid.uuid4()
        registrar_preinscripcion(actor=self.actor, datos=self.datos(), token_registro=token)
        self.otro.groups.add(Group.objects.get(name="Secretaría"))
        with self.assertRaises(PermissionDenied):
            registrar_preinscripcion(actor=self.otro, datos=self.datos(), token_registro=token)

    def test_servicio_comprueba_permiso_e_inactividad(self):
        with self.assertRaises(PermissionDenied):
            registrar_preinscripcion(actor=self.otro, datos=self.datos(), token_registro=uuid.uuid4())
        self.actor.is_active = False
        self.actor.save(update_fields=["is_active"])
        with self.assertRaises(PermissionDenied):
            self.registrar()
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_fallo_en_inscripcion_revierte_estudiante_encargado_y_relacion(self):
        with patch.object(Inscripcion, "save", side_effect=ValidationError("Fallo ficticio")):
            with self.assertRaises(ValidationError):
                self.registrar()
        self.assertEqual((Estudiante.objects.count(), Encargado.objects.count(), EstudianteEncargado.objects.count()), (0, 0, 0))

    def test_bloqueo_concurrente_sqlite_revierte_y_muestra_reintento_seguro(self):
        with patch.object(Inscripcion, "save", side_effect=OperationalError("database is locked")):
            with self.assertRaisesRegex(ValidationError, "otro registro en curso"):
                self.registrar()
        self.assertEqual((Estudiante.objects.count(), Encargado.objects.count(), EstudianteEncargado.objects.count(), Inscripcion.objects.count()), (0, 0, 0, 0))

    def test_otras_excepciones_sql_no_se_disfrazan_como_conflictos(self):
        with patch.object(Inscripcion, "save", side_effect=OperationalError("error SQL ficticio de prueba")):
            with self.assertRaises(OperationalError):
                self.registrar()
        self.assertEqual(Estudiante.objects.count(), 0)

    def test_coincidencias_advierten_sin_fusionar_y_requieren_confirmacion(self):
        self.registrar()
        with self.assertRaises(ValidationError):
            self.registrar()
        self.assertEqual(Estudiante.objects.count(), 1)
        otro = self.registrar(confirmar_nuevo=True)
        self.assertEqual(Estudiante.objects.count(), 2)
        self.assertNotEqual(otro.estudiante.numero_expediente, Estudiante.objects.order_by("pk").first().numero_expediente)

    def test_reutilizar_expediente_no_cambia_datos_permanentes_ni_encargado(self):
        registro = self.registrar()
        with self.assertRaises(ValidationError):
            self.registrar(estudiante_existente=registro.estudiante.numero_expediente, nombres="Ataque ficticio")
        registro.estudiante.refresh_from_db()
        self.assertEqual(registro.estudiante.nombres, "Nombre Ficticio")
        self.assertEqual(Encargado.objects.count(), 1)

    def test_edad_depende_cumpleanos_y_no_es_columna(self):
        self.assertEqual(edad_en_fecha(date(2020, 4, 12), date(2027, 4, 11)), 6)
        self.assertEqual(edad_en_fecha(date(2020, 4, 12), date(2027, 4, 12)), 7)
        self.assertNotIn("edad", {field.name for field in Estudiante._meta.fields})

    def test_form_rechaza_fecha_futura_telefono_y_parentesco_otro_sin_detalle(self):
        datos = self.datos(fecha_nacimiento="2099-01-01", encargado_telefono="123", parentesco="OTRO")
        datos["oferta"] = self.oferta.pk
        datos["token_registro"] = str(uuid.uuid4())
        form = PreinscripcionForm(datos, actor=self.actor)
        self.assertFalse(form.is_valid())
        self.assertIn("fecha_nacimiento", form.errors)
        self.assertIn("encargado_telefono", form.errors)
        self.assertIn("especificacion_parentesco", form.errors)

    def test_form_rechaza_selector_dependiente_ajeno_a_oferta(self):
        datos = self.datos()
        datos.update(oferta=self.oferta.pk, token_registro=str(uuid.uuid4()), nivel=OfertaAcademica.objects.get(nivel__codigo="primaria", grado__codigo="primero").nivel_id)
        form = PreinscripcionForm(datos, actor=self.actor)
        self.assertFalse(form.is_valid())
        self.assertIn("nivel", form.errors)
