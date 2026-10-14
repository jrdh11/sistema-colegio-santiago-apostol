"""Integridad académica probada exclusivamente en la base aislada de Django."""

from datetime import date
from decimal import Decimal
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from .models import (
    Carrera,
    CicloEscolar,
    Grado,
    Jornada,
    NivelEducativo,
    OfertaAcademica,
    TarifaAcademica,
)


# Expectativas oficiales independientes del catálogo utilizado por el comando.
# (jornada, nivel, carrera opcional, grado, inscripción, mensualidad).
EXPECTED_OFFERS = (
    ("matutina", "preprimaria", None, "prekinder", "250.00", "140.00"),
    ("matutina", "preprimaria", None, "kinder", "250.00", "140.00"),
    ("matutina", "preprimaria", None, "preparatoria", "250.00", "140.00"),
    ("matutina", "primaria", None, "primero", "260.00", "150.00"),
    ("matutina", "primaria", None, "segundo", "260.00", "150.00"),
    ("matutina", "primaria", None, "tercero", "260.00", "150.00"),
    ("matutina", "primaria", None, "cuarto", "260.00", "150.00"),
    ("matutina", "primaria", None, "quinto", "260.00", "150.00"),
    ("matutina", "primaria", None, "sexto", "260.00", "150.00"),
    ("matutina", "basico", None, "primero", "275.00", "200.00"),
    ("matutina", "basico", None, "segundo", "275.00", "225.00"),
    ("matutina", "basico", None, "tercero", "275.00", "225.00"),
    ("vespertina", "diversificado", "perito-contador", "cuarto", "350.00", "225.00"),
    ("vespertina", "diversificado", "perito-contador", "quinto", "350.00", "250.00"),
    ("vespertina", "diversificado", "perito-contador", "sexto", "350.00", "250.00"),
    ("vespertina", "diversificado", "perito-administracion", "cuarto", "350.00", "225.00"),
    ("vespertina", "diversificado", "perito-administracion", "quinto", "350.00", "250.00"),
    ("vespertina", "diversificado", "perito-administracion", "sexto", "350.00", "250.00"),
    ("vespertina", "diversificado", "magisterio-infantil", "cuarto", "350.00", "225.00"),
    ("vespertina", "diversificado", "magisterio-infantil", "quinto", "350.00", "250.00"),
    ("vespertina", "diversificado", "magisterio-infantil", "sexto", "350.00", "250.00"),
    ("vespertina", "diversificado", "bachillerato-biologicas", "cuarto", "375.00", "350.00"),
    ("vespertina", "diversificado", "bachillerato-biologicas", "quinto", "375.00", "350.00"),
)


def initialize_catalog():
    call_command("configurar_oferta_2027", stdout=StringIO())


def offer_values(offer):
    return {
        "ciclo_escolar": offer.ciclo_escolar,
        "jornada": offer.jornada,
        "nivel": offer.nivel,
        "carrera": offer.carrera,
        "grado": offer.grado,
        "disponible": offer.disponible,
    }


class CatalogoAcademicoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        initialize_catalog()

    def test_catalogos_normalizados_y_ciclo_2027(self):
        cycle = CicloEscolar.objects.get(anio=2027)
        self.assertTrue(cycle.activo)
        self.assertIsNone(cycle.fecha_inicio)
        self.assertIsNone(cycle.fecha_fin)
        for model, expected in (
            (CicloEscolar, 1), (Jornada, 2), (NivelEducativo, 4),
            (Carrera, 6), (Grado, 15), (OfertaAcademica, 23), (TarifaAcademica, 23),
        ):
            with self.subTest(model=model.__name__):
                self.assertEqual(model.objects.count(), expected)
                for item in model.objects.all():
                    item.full_clean()

    def test_todas_las_ofertas_y_tarifas_oficiales_son_exactas(self):
        expected = {
            (jornada, nivel, carrera, grado): (Decimal(inscripcion), Decimal(mensualidad))
            for jornada, nivel, carrera, grado, inscripcion, mensualidad in EXPECTED_OFFERS
        }
        actual = {}
        for tariff in TarifaAcademica.objects.select_related(
            "oferta__ciclo_escolar", "oferta__jornada", "oferta__nivel",
            "oferta__carrera", "oferta__grado",
        ):
            offer = tariff.oferta
            key = (
                offer.jornada.codigo, offer.nivel.codigo,
                offer.carrera.codigo if offer.carrera_id else None, offer.grado.codigo,
            )
            self.assertNotIn(key, actual)
            actual[key] = (tariff.inscripcion, tariff.mensualidad)
            self.assertEqual(offer.ciclo_escolar.anio, 2027)
            self.assertTrue(offer.disponible)
            self.assertTrue(tariff.activo)
            self.assertEqual(tariff.moneda, "GTQ")
            self.assertEqual(tariff.revision, 1)
            self.assertIsInstance(tariff.inscripcion, Decimal)
            self.assertIsInstance(tariff.mensualidad, Decimal)
        self.assertEqual(actual, expected)
        self.assertEqual(OfertaAcademica.objects.disponibles().count(), 23)
        for field in ("inscripcion", "mensualidad"):
            self.assertEqual(TarifaAcademica._meta.get_field(field).decimal_places, 2)

    def test_carreras_autorizadas_sin_oferta_2027_se_conservan(self):
        for code, duration in (("diseno-grafico", 2), ("mecanica-automotriz", 3)):
            with self.subTest(carrera=code):
                career = Carrera.objects.get(codigo=code)
                self.assertTrue(career.activo)
                self.assertEqual(career.duracion_anios, duration)
                self.assertFalse(OfertaAcademica.objects.filter(carrera=career).exists())
                self.assertFalse(TarifaAcademica.objects.filter(oferta__carrera=career).exists())

    def test_nombres_completos_y_duracion_de_carreras_oficiales(self):
        expected = {
            "perito-contador": ("Perito Contador con Orientación en Computación", 3),
            "perito-administracion": (
                "Perito en Administración de Empresas con Orientación en Computación", 3,
            ),
            "magisterio-infantil": ("Magisterio Infantil Intercultural", 3),
            "bachillerato-biologicas": ("Bachillerato en Ciencias Biológicas", 2),
            "diseno-grafico": ("Diseño Gráfico", 2),
            "mecanica-automotriz": ("Perito en Mecánica Automotriz", 3),
        }
        actual = {
            item.codigo: (item.nombre, item.duracion_anios)
            for item in Carrera.objects.all()
        }
        self.assertEqual(actual, expected)

    def test_ciclo_no_admite_anio_duplicado_ni_fechas_invertidas(self):
        with self.assertRaises(ValidationError):
            CicloEscolar(anio=2027).save()
        with self.assertRaises(ValidationError):
            CicloEscolar(
                anio=2028, fecha_inicio=date(2028, 11, 1), fecha_fin=date(2028, 1, 1),
            ).save()

    def test_mensualidades_2027_son_enero_a_octubre_y_periodos_invalidos_se_rechazan(self):
        cycle = CicloEscolar.objects.get(anio=2027)
        self.assertEqual(cycle.meses_mensualidad, tuple(range(1, 11)))
        for first, last in ((0, 10), (1, 13), (11, 10)):
            with self.subTest(first=first, last=last), self.assertRaises(ValidationError):
                CicloEscolar(
                    anio=2028, mes_inicio_mensualidades=first, mes_fin_mensualidades=last,
                ).save()

    def test_anio_y_periodo_con_ofertas_no_pueden_cambiar_retroactivamente(self):
        cycle = CicloEscolar.objects.get(anio=2027)
        for field, value in (
            ("anio", 2028), ("mes_inicio_mensualidades", 2), ("mes_fin_mensualidades", 11),
        ):
            cycle.refresh_from_db()
            setattr(cycle, field, value)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                cycle.save()

    def test_ofertas_duplicadas_con_y_sin_carrera_se_rechazan_en_modelo(self):
        for offer in (
            OfertaAcademica.objects.filter(carrera__isnull=True).first(),
            OfertaAcademica.objects.filter(carrera__isnull=False).first(),
        ):
            with self.subTest(carrera=offer.carrera_id):
                with self.assertRaises(ValidationError):
                    OfertaAcademica(**offer_values(offer)).save()

    def test_db_impide_duplicados_incluso_con_carrera_nula(self):
        for offer in (
            OfertaAcademica.objects.filter(carrera__isnull=True).first(),
            OfertaAcademica.objects.filter(carrera__isnull=False).first(),
        ):
            with self.subTest(carrera=offer.carrera_id):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    OfertaAcademica.objects.bulk_create([OfertaAcademica(**offer_values(offer))])

    def test_grado_de_otro_nivel_no_se_admite(self):
        offer = OfertaAcademica.objects.filter(nivel__codigo="preprimaria").first()
        offer.grado = Grado.objects.filter(nivel__codigo="primaria").first()
        with self.assertRaises(ValidationError):
            offer.save()

    def test_jornada_no_permitida_por_nivel_no_se_admite(self):
        offer = OfertaAcademica.objects.filter(nivel__codigo="primaria").first()
        offer.jornada = Jornada.objects.get(codigo="vespertina")
        with self.assertRaises(ValidationError):
            offer.save()

    def test_m2m_directa_impide_remove_clear_y_set_de_jornadas_en_uso(self):
        level = NivelEducativo.objects.get(codigo="primaria")
        used = Jornada.objects.get(codigo="matutina")
        other = Jornada.objects.get(codigo="vespertina")
        through = NivelEducativo.jornadas_permitidas.through
        before = list(through.objects.order_by("pk").values_list())
        operations = {
            "remove": lambda: level.jornadas_permitidas.remove(used),
            "clear": lambda: level.jornadas_permitidas.clear(),
            "set": lambda: level.jornadas_permitidas.set([other]),
            "set_clear": lambda: level.jornadas_permitidas.set([used], clear=True),
        }
        for name, operation in operations.items():
            with self.subTest(operation=name):
                # El atomic interno mantiene utilizable la transacción de TestCase
                # cuando el administrador M2M propaga un error de validación.
                with self.assertRaises(ValidationError), transaction.atomic():
                    operation()
                self.assertEqual(list(through.objects.order_by("pk").values_list()), before)
                self.assertEqual(OfertaAcademica.objects.disponibles().count(), 23)

    def test_m2m_inversa_impide_remove_clear_y_set_de_niveles_en_uso(self):
        jornada = Jornada.objects.get(codigo="matutina")
        used = NivelEducativo.objects.get(codigo="primaria")
        remaining = NivelEducativo.objects.get(codigo="basico")
        through = NivelEducativo.jornadas_permitidas.through
        before = list(through.objects.order_by("pk").values_list())
        operations = {
            "remove": lambda: jornada.niveles.remove(used),
            "clear": lambda: jornada.niveles.clear(),
            "set": lambda: jornada.niveles.set([remaining]),
            "set_clear": lambda: jornada.niveles.set(list(jornada.niveles.all()), clear=True),
        }
        for name, operation in operations.items():
            with self.subTest(operation=name):
                with self.assertRaises(ValidationError), transaction.atomic():
                    operation()
                self.assertEqual(list(through.objects.order_by("pk").values_list()), before)
                self.assertEqual(OfertaAcademica.objects.disponibles().count(), 23)

    def test_m2m_protege_jornadas_de_ofertas_desactivadas_en_ambas_direcciones(self):
        level = NivelEducativo.objects.get(codigo="primaria")
        jornada = Jornada.objects.get(codigo="matutina")
        for offer in OfertaAcademica.objects.filter(nivel=level):
            offer.disponible = False
            offer.save(update_fields=["disponible"])
        self.assertFalse(OfertaAcademica.objects.disponibles().filter(nivel=level).exists())
        for operation in (
            lambda: level.jornadas_permitidas.remove(jornada),
            lambda: jornada.niveles.remove(level),
        ):
            with self.assertRaises(ValidationError), transaction.atomic():
                operation()
            self.assertTrue(level.jornadas_permitidas.filter(pk=jornada.pk).exists())

    def test_m2m_permite_retirar_relaciones_sin_ofertas(self):
        level = NivelEducativo.objects.create(
            codigo="nivel-sin-uso-ficticio", nombre="Nivel sin uso ficticio", orden=5,
        )
        first = Jornada.objects.get(codigo="matutina")
        second = Jornada.objects.get(codigo="vespertina")
        level.jornadas_permitidas.add(first, second)
        level.jornadas_permitidas.remove(first)
        self.assertEqual(list(level.jornadas_permitidas.all()), [second])
        level.jornadas_permitidas.set([first])
        self.assertEqual(list(level.jornadas_permitidas.all()), [first])
        level.jornadas_permitidas.clear()
        self.assertFalse(level.jornadas_permitidas.exists())
        unused = Jornada.objects.create(codigo="jornada-sin-uso-ficticia", nombre="Jornada sin uso ficticia")
        unused.niveles.add(level)
        unused.niveles.remove(level)
        self.assertFalse(unused.niveles.exists())
        unused.niveles.add(level)
        unused.niveles.set([])
        self.assertFalse(unused.niveles.exists())
        unused.niveles.add(level)
        unused.niveles.clear()
        self.assertFalse(unused.niveles.exists())
        self.assertEqual(OfertaAcademica.objects.disponibles().count(), 23)

    def test_diversificado_exige_carrera_y_niveles_generales_la_rechazan(self):
        offer = OfertaAcademica.objects.filter(nivel__codigo="diversificado").first()
        offer.carrera = None
        with self.assertRaises(ValidationError):
            offer.save()
        offer = OfertaAcademica.objects.filter(nivel__codigo="primaria").first()
        offer.carrera = Carrera.objects.get(codigo="perito-contador")
        with self.assertRaises(ValidationError):
            offer.save()

    def test_carrera_y_nivel_deben_ser_coherentes(self):
        level = NivelEducativo.objects.get(codigo="primaria")
        with self.assertRaises(ValidationError):
            Carrera(
                codigo="carrera-invalida-ficticia", nombre="Carrera ficticia inválida",
                nivel=level, duracion_anios=2, ordinal_inicial=4,
            ).save()

    def test_bachillerato_no_admite_sexto_fuera_de_su_duracion(self):
        offer = OfertaAcademica.objects.filter(carrera__codigo="bachillerato-biologicas").first()
        values = offer_values(offer)
        values["grado"] = Grado.objects.get(nivel__codigo="diversificado", codigo="sexto")
        with self.assertRaises(ValidationError):
            OfertaAcademica(**values).save()

    def test_grados_con_ordinal_repetido_o_no_positivo_se_rechazan(self):
        level = NivelEducativo.objects.get(codigo="primaria")
        for ordinal in (0, 1):
            with self.subTest(ordinal=ordinal), self.assertRaises(ValidationError):
                Grado(
                    codigo="grado-ficticio", nombre="Grado ficticio", nivel=level,
                    ordinal=ordinal, orden=7,
                ).save()

    def test_relaciones_estructurales_en_uso_no_se_reescriben(self):
        grade = Grado.objects.filter(nivel__codigo="primaria").first()
        grade.nivel = NivelEducativo.objects.get(codigo="basico")
        with self.assertRaises(ValidationError):
            grade.save()
        career = Carrera.objects.get(codigo="perito-contador")
        career.ordinal_inicial = 5
        with self.assertRaises(ValidationError):
            career.save()
        level = NivelEducativo.objects.get(codigo="diversificado")
        level.requiere_carrera = False
        with self.assertRaises(ValidationError):
            level.save()

    def test_montos_negativos_se_rechazan_en_modelo(self):
        offer = OfertaAcademica.objects.first()
        for field in ("inscripcion", "mensualidad"):
            values = {
                "oferta": offer, "revision": 2, "activo": False,
                "inscripcion": Decimal("1.00"), "mensualidad": Decimal("1.00"),
            }
            values[field] = Decimal("-0.01")
            with self.subTest(field=field), self.assertRaises(ValidationError):
                TarifaAcademica(**values).save()

    def test_db_prohibe_montos_negativos_aun_sin_validacion_de_modelo(self):
        tariff = TarifaAcademica.objects.first()
        for field in ("inscripcion", "mensualidad"):
            with self.subTest(field=field):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    TarifaAcademica.objects.filter(pk=tariff.pk).update(**{field: Decimal("-0.01")})

    def test_tarifa_solo_admite_gtq_dos_decimales_y_revision_positiva(self):
        offer = OfertaAcademica.objects.first()
        for override in (
            {"moneda": "USD"}, {"inscripcion": Decimal("1.001")}, {"revision": 0},
        ):
            values = {
                "oferta": offer, "revision": 2, "activo": False,
                "inscripcion": Decimal("1.00"), "mensualidad": Decimal("1.00"),
            }
            values.update(override)
            with self.subTest(override=override), self.assertRaises(ValidationError):
                TarifaAcademica(**values).save()

    def test_oferta_no_admite_dos_tarifas_activas_ni_revision_repetida(self):
        tariff = TarifaAcademica.objects.first()
        for revision, active in ((2, True), (1, False)):
            with self.subTest(revision=revision), self.assertRaises(ValidationError):
                TarifaAcademica(
                    oferta=tariff.oferta, revision=revision, activo=active,
                    inscripcion=tariff.inscripcion, mensualidad=tariff.mensualidad,
                ).save()

    def test_db_impide_tarifas_activas_duplicadas_y_revisiones_repetidas(self):
        tariff = TarifaAcademica.objects.first()
        for revision, active in ((2, True), (1, False)):
            with self.subTest(revision=revision):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    TarifaAcademica.objects.bulk_create([TarifaAcademica(
                        oferta=tariff.oferta, revision=revision, activo=active,
                        inscripcion=tariff.inscripcion, mensualidad=tariff.mensualidad,
                    )])

    def test_importes_y_identidad_de_tarifas_guardadas_son_inmutables(self):
        tariff = TarifaAcademica.objects.first()
        replacement_offer = OfertaAcademica.objects.exclude(pk=tariff.oferta_id).first()
        for field, value in (
            ("inscripcion", Decimal("999.00")), ("mensualidad", Decimal("999.00")),
            ("revision", 2), ("oferta", replacement_offer), ("moneda", "USD"),
        ):
            tariff.refresh_from_db()
            setattr(tariff, field, value)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                tariff.save()

    def test_nueva_revision_preserva_importes_historicos(self):
        tariff = TarifaAcademica.objects.first()
        historical = (tariff.inscripcion, tariff.mensualidad)
        tariff.activo = False
        tariff.save(update_fields=["activo"])
        new = TarifaAcademica.objects.create(
            oferta=tariff.oferta, revision=2, activo=True,
            inscripcion=Decimal("999.00"), mensualidad=Decimal("888.00"),
        )
        tariff.refresh_from_db()
        self.assertEqual((tariff.inscripcion, tariff.mensualidad), historical)
        self.assertFalse(tariff.activo)
        self.assertTrue(new.activo)
        self.assertEqual(TarifaAcademica.objects.filter(oferta=tariff.oferta).count(), 2)

    def test_valores_para_futuras_obligaciones_preservan_revision_y_periodo(self):
        tariff = TarifaAcademica.objects.first()
        values = tariff.valores_para_obligacion()
        expected = {
            "tarifa_id": tariff.pk, "revision": 1,
            "inscripcion": tariff.inscripcion, "mensualidad": tariff.mensualidad,
            "moneda": "GTQ", "meses": tuple(range(1, 11)),
        }
        self.assertEqual(values, expected)
        tariff.activo = False
        tariff.save(update_fields=["activo"])
        TarifaAcademica.objects.create(
            oferta=tariff.oferta, revision=2,
            inscripcion=Decimal("999.00"), mensualidad=Decimal("888.00"),
        )
        tariff.refresh_from_db()
        self.assertEqual(tariff.valores_para_obligacion(), expected)
        self.assertEqual(values, expected)

    def test_identidad_de_oferta_con_tarifas_no_se_reasigna_a_otro_ciclo(self):
        offer = OfertaAcademica.objects.first()
        offer.ciclo_escolar = CicloEscolar.objects.create(anio=2028)
        with self.assertRaises(ValidationError):
            offer.save()

    def test_desactivar_oferta_no_borra_registros_ni_tarifas_historicas(self):
        offer = OfertaAcademica.objects.first()
        tariff_ids = list(TarifaAcademica.objects.filter(oferta=offer).values_list("pk", flat=True))
        offer.disponible = False
        offer.save(update_fields=["disponible"])
        self.assertTrue(OfertaAcademica.objects.filter(pk=offer.pk).exists())
        self.assertFalse(OfertaAcademica.objects.disponibles().filter(pk=offer.pk).exists())
        self.assertEqual(
            list(TarifaAcademica.objects.filter(oferta=offer).values_list("pk", flat=True)),
            tariff_ids,
        )

    def test_seleccion_disponible_excluye_catalogos_inactivos(self):
        offer = OfertaAcademica.objects.filter(carrera__isnull=False).first()
        for related in (
            offer.ciclo_escolar, offer.jornada, offer.nivel, offer.grado, offer.carrera,
        ):
            with self.subTest(model=related._meta.label):
                related.activo = False
                related.save(update_fields=["activo"])
                self.assertFalse(OfertaAcademica.objects.disponibles().filter(pk=offer.pk).exists())
                related.activo = True
                related.save(update_fields=["activo"])
                self.assertTrue(OfertaAcademica.objects.disponibles().filter(pk=offer.pk).exists())

    def test_relaciones_protect_conservan_catalogos_y_ofertas_con_historia(self):
        offer = OfertaAcademica.objects.first()
        for related in (offer.ciclo_escolar, offer.jornada, offer.nivel, offer.grado, offer):
            with self.subTest(model=related._meta.label), self.assertRaises(ProtectedError):
                related.delete()
