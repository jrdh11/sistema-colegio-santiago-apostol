"""Catálogo cerrado de efectivo guatemalteco y cálculo exacto del conteo."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError


MAX_CANTIDAD = 1_000_000_000
CERO = Decimal("0.00")


@dataclass(frozen=True)
class Denominacion:
    campo: str
    tipo: str
    centavos: int

    @property
    def valor(self):
        return (Decimal(self.centavos) / Decimal(100)).quantize(Decimal("0.01"))

    @property
    def etiqueta(self):
        return f"Q{self.centavos // 100}" if self.centavos % 100 == 0 else f"Q{self.valor:.2f}"


DENOMINACIONES = (
    Denominacion("billete_200", "BILLETE", 20000),
    Denominacion("billete_100", "BILLETE", 10000),
    Denominacion("billete_50", "BILLETE", 5000),
    Denominacion("billete_20", "BILLETE", 2000),
    Denominacion("billete_10", "BILLETE", 1000),
    Denominacion("billete_5", "BILLETE", 500),
    Denominacion("billete_1", "BILLETE", 100),
    Denominacion("moneda_1", "MONEDA", 100),
    Denominacion("moneda_050", "MONEDA", 50),
    Denominacion("moneda_025", "MONEDA", 25),
    Denominacion("moneda_010", "MONEDA", 10),
    Denominacion("moneda_005", "MONEDA", 5),
    Denominacion("moneda_001", "MONEDA", 1),
)
POR_CAMPO = {denominacion.campo: denominacion for denominacion in DENOMINACIONES}
POR_TIPO_VALOR = {(denominacion.tipo, denominacion.valor): denominacion for denominacion in DENOMINACIONES}


def cantidad_validada(valor):
    if valor is None or valor == "":
        return 0
    if isinstance(valor, str):
        valor = valor.strip()
        if not valor:
            return 0
        if len(valor) > 10 or re.fullmatch(r"[0-9]+", valor) is None:
            raise ValidationError("Indica una cantidad entera no negativa.")
        valor = int(valor)
    if isinstance(valor, bool) or not isinstance(valor, int) or not 0 <= valor <= MAX_CANTIDAD:
        raise ValidationError(f"La cantidad debe ser un entero entre 0 y {MAX_CANTIDAD}.")
    return valor


def normalizar_desglose(desglose):
    if not isinstance(desglose, Mapping) or set(desglose) - set(POR_CAMPO):
        raise ValidationError("El conteo contiene denominaciones o campos no permitidos.")
    if hasattr(desglose, "getlist") and any(len(desglose.getlist(clave)) > 1 for clave in desglose):
        raise ValidationError("El conteo contiene cantidades repetidas.")
    return {denominacion.campo: cantidad_validada(desglose.get(denominacion.campo)) for denominacion in DENOMINACIONES}


def total_desglose(cantidades):
    cantidades = normalizar_desglose(cantidades)
    centavos = sum(denominacion.centavos * cantidades[denominacion.campo] for denominacion in DENOMINACIONES)
    return (Decimal(centavos) / Decimal(100)).quantize(Decimal("0.01"))


def totales_desglose(cantidades):
    cantidades = normalizar_desglose(cantidades)
    return {
        tipo.lower() + "s": sum((denominacion.valor * cantidades[denominacion.campo] for denominacion in DENOMINACIONES if denominacion.tipo == tipo), CERO)
        for tipo in ("BILLETE", "MONEDA")
    } | {"total": total_desglose(cantidades)}
