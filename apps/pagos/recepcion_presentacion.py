"""Agrupación visual de una recepción histórica; no recalcula sus pagos."""

from decimal import Decimal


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
