"""Preparación explícita de caja mediante servicios reales en pruebas aisladas.

Este módulo no lo importa ningún flujo operativo. No desactiva comprobaciones
de fecha, autoridad, permisos o cierre para los escenarios financieros previos.
"""

from decimal import Decimal
import uuid

from django.utils import timezone


def verificar_base_aislada_pruebas():
    from django.db import connection
    nombre = str(connection.settings_dict["NAME"])
    sqlite_aislada = connection.vendor == "sqlite" and nombre in (
        ":memory:", f"file:memorydb_{connection.alias}?mode=memory&cache=shared",
    )
    postgres_aislada = connection.vendor == "postgresql" and nombre == "test_csa_test"
    if not (sqlite_aislada or postgres_aislada):
        raise RuntimeError("La preparación de Caja General solo admite SQLite en memoria o PostgreSQL test_csa_test.")


def asegurar_caja_general_pruebas():
    """Restaura el singleton solo en bases aisladas, incluso tras un --keepdb vacío."""
    from django.db import models
    from .caja_models import CajaInstitucional, NOMBRE_CAJA_GENERAL

    verificar_base_aislada_pruebas()
    caja = CajaInstitucional.objects.filter(pk=1).first()
    if caja is None:
        # La evidencia financiera protege save() y su manager; la migración
        # también inserta este singleton sin pasar por esos métodos operativos.
        models.QuerySet(model=CajaInstitucional).bulk_create([
            CajaInstitucional(pk=1, nombre=NOMBRE_CAJA_GENERAL, moneda="GTQ", activa=True),
        ])
        caja = CajaInstitucional.objects.get(pk=1)
    if CajaInstitucional.objects.count() != 1 or caja.nombre != NOMBRE_CAJA_GENERAL or caja.moneda != "GTQ" or not caja.activa:
        raise AssertionError("La base de pruebas requiere una Caja General activa y única.")
    return caja


def cantidades_para_arqueo_pruebas(monto):
    """Descomponer un importe ficticio en unidades físicas, sin floats.

    Solo prepara entradas de pruebas. Un monto negativo conserva una cantidad
    negativa para que el servicio real rechace el escenario anterior de error.
    """
    from .denominaciones import DENOMINACIONES

    centavos = int(Decimal(monto) * 100)
    if centavos < 0:
        return {"moneda_001": centavos}
    cantidades = {}
    for denominacion in DENOMINACIONES:
        cantidad, centavos = divmod(centavos, denominacion.centavos)
        cantidades[denominacion.campo] = cantidad
    return cantidades


def asegurar_jornada_pruebas(*, actor):
    from django.contrib.auth import get_user_model
    from .caja_policy import puede_abrir_caja
    from .caja_models import JornadaCaja
    from .caja_services import abrir_caja, fondo_apertura_propuesto

    jornada = JornadaCaja.objects.filter(estado__in=("ABIERTA", "EN_ARQUEO")).first()
    if jornada is not None:
        if jornada.fecha_operativa != timezone.localdate() or jornada.estado != "ABIERTA":
            raise AssertionError("La prueba debe cerrar explícitamente la jornada anterior.")
        return jornada
    if not puede_abrir_caja(actor):
        actor = next((cuenta for cuenta in get_user_model().objects.order_by("pk") if puede_abrir_caja(cuenta)), None)
        if actor is None:
            raise AssertionError("La preparación debe disponer de un cajero habilitado; no se conceden permisos automáticamente.")
    _, propuesto = fondo_apertura_propuesto()
    jornada, _ = abrir_caja(
        actor=actor, fondo_inicial=propuesto if propuesto is not None else Decimal("0.00"),
        token_operacion=uuid.uuid4(), confirmado=True,
    )
    return jornada


def cerrar_jornada_vacia_pruebas(*, jornada, contador, autoridad):
    """Cambiar el reloj de una prueba exige antes un cierre por el cajero habilitado."""
    from .caja_services import cerrar_caja, registrar_arqueo, resumen_jornada, solicitar_cierre_caja
    from .caja_policy import puede_aprobar_cierre
    from django.contrib.auth import get_user_model

    if autoridad.pk == contador.pk or not puede_aprobar_cierre(autoridad):
        autoridad = next((cuenta for cuenta in get_user_model().objects.order_by("pk")
                          if cuenta.pk != contador.pk and puede_aprobar_cierre(cuenta)), None)
        if autoridad is None:
            raise AssertionError("La preparación requiere un supervisor autorizado y distinto del cajero.")

    if resumen_jornada(actor=autoridad, jornada=jornada)["efectivo_esperado"] != Decimal("0.00"):
        raise AssertionError("Esta preparación solo permite cerrar una jornada vacía.")
    arqueo, _ = registrar_arqueo(
        actor=contador, jornada=jornada, desglose=cantidades_para_arqueo_pruebas("0.00"),
        token_operacion=uuid.uuid4(), confirmado=True,
        observaciones="Arqueo ficticio de jornada vacía para cambiar la fecha de la prueba.",
    )
    solicitud, _ = solicitar_cierre_caja(actor=contador, jornada=jornada, confirmado=True,
        arqueo_revisado=arqueo.identificador, token_operacion=uuid.uuid4())
    return cerrar_caja(actor=autoridad, jornada=jornada, confirmado=True,
        arqueo_revisado=arqueo.identificador, solicitud=solicitud.identificador)
