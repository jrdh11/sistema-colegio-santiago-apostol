"""Filas breves para pantalla; Excel e historial conservan el informe íntegro."""

from decimal import Decimal

from .mensual_models import MESES, PagoMensualidad
from .models import PagoInscripcion


def filas_resumen(datos):
    inscripcion = datos["inscripcion"]
    resumen = dict(datos["resumen"])
    filas = []
    if "Tarifa de inscripción" in resumen:
        saldo = resumen["Saldo de inscripción"]
        abonado = resumen["Abonado vigente"]
        revertido = saldo > 0 and abonado == 0 and PagoInscripcion.objects.filter(
            inscripcion=inscripcion, reversion__isnull=False).exists()
        estado = "Pagado" if saldo == 0 else "Parcial" if abonado > 0 else "Revertido" if revertido else "Pendiente"
        filas.append({"concepto": "Inscripción", "periodo": str(inscripcion.ciclo_escolar.anio),
                      "estado": estado,
                      "clase": "pagado" if saldo == 0 else "revertido" if revertido else "pendiente",
                      "monto": resumen["Tarifa de inscripción"], "saldo": saldo, "detalle": ""})
    meses_revertidos = set(PagoMensualidad.objects.filter(
        inscripcion=inscripcion, reversion__isnull=False).values_list("mensualidad__mes", flat=True))
    for seccion in datos["secciones"]:
        if seccion["titulo"] != "Mensualidades y suspensiones":
            continue
        meses_por_nombre = {nombre: numero for numero, nombre in MESES}
        for fila in seccion["filas"]:
            mes, monto, pagado, saldo, estado = fila[:5]
            if saldo > 0 and pagado == 0 and meses_por_nombre.get(mes) in meses_revertidos:
                estado = "Revertido; saldo pendiente"
            elif estado == "Programada":
                estado = "Pendiente"
            clase = ("pagado" if saldo == 0 and not estado.lower().startswith("suspendida")
                     else "vencido" if estado.lower().startswith("vencida")
                     else "revertido" if estado.lower().startswith("revertido")
                     else "suspendido" if "retiro" in estado.lower() else "pendiente")
            notas = []
            if fila[6] > 0:
                notas.append(f"Beca interna Q{fila[6]:.2f}")
            if fila[7] > 0:
                notas.append(f"Financiamiento externo Q{fila[7]:.2f}")
            filas.append({"concepto": "Mensualidad", "periodo": mes, "estado": estado,
                          "clase": clase, "monto": monto, "saldo": saldo,
                          "detalle": " · ".join(notas)})
            if fila[11] > Decimal("0.00"):
                mora = fila[11]
                pendiente = fila[13]
                filas.append({"concepto": "Mora registrada", "periodo": mes,
                              "estado": "Pagado" if pendiente == 0 else "Pendiente",
                              "clase": "pagado" if pendiente == 0 else "pendiente",
                              "monto": mora, "saldo": pendiente, "detalle": ""})
    return filas
