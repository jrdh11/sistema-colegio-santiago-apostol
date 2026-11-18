"""Agrupación visual de una recepción histórica; no recalcula sus pagos."""

from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def direccion_sistema(request):
    """Origen configurable y seguro para imprimir en el comprobante familiar."""
    configurada = settings.CSA_SYSTEM_URL
    if not configurada:
        return request.build_absolute_uri("/")
    parsed = urlsplit(configurada)
    if (parsed.scheme not in ({"https"} if not settings.DEBUG else {"http", "https"})
            or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in {"", "/"}):
        raise ImproperlyConfigured("CSA_SYSTEM_URL debe ser el origen HTTPS del sistema, sin credenciales ni parámetros.")
    return configurada.rstrip("/") + "/"


def conceptos_mensuales(detalle):
    grupos = []
    for fila in sorted(detalle.get("mensualidades", []), key=lambda item: int(item["mes"])):
        clave = tuple(str(fila.get(campo, "0.00")) for campo in
                      ("tarifa", "descuento", "principal", "mora", "recibido"))
        if grupos and grupos[-1]["clave"] == clave:
            grupo = grupos[-1]
            grupo["meses"].append((int(fila["mes"]), fila["nombre"]))
            grupo["total"] += Decimal(fila["recibido"])
        else:
            grupos.append({"clave": clave, "meses": [(int(fila["mes"]), fila["nombre"])],
                           "tarifa": Decimal(fila["tarifa"]),
                           "descuento": Decimal(fila["descuento"]),
                           "mora": Decimal(fila["mora"]),
                           "total": Decimal(fila["recibido"])})
    for grupo in grupos:
        meses = grupo["meses"]
        consecutivos = all(actual[0] + 1 == siguiente[0]
                           for actual, siguiente in zip(meses, meses[1:]))
        grupo["periodo"] = (meses[0][1] if len(meses) == 1 else
                            f"{meses[0][1]}–{meses[-1][1]}" if consecutivos else
                            ", ".join(nombre for _, nombre in meses))
        del grupo["clave"]
    return grupos
