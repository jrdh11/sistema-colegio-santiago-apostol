"""Resúmenes SQL de lectura; mismas definiciones del reporte y saldos históricos."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import BigIntegerField, Count, Exists, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce, Round

from apps.inscripciones.models import Inscripcion

from .mensual_models import Mensualidad, PagoMensualidad
from .models import PagoInscripcion
from .reportes_financieros import componer_recaudacion, exigir_finanzas, tipos_autorizados
from .services import CENTAVO, CERO


def centavos(campo):
    # SQLite conserva DECIMAL con afinidad numérica. Redondear antes de convertir
    # evita truncar 28.999... como 28 centavos. La suma posterior es entera exacta.
    return Cast(Round(F(campo) * Value(100), precision=0), BigIntegerField())


def importe(centavos_totales):
    return (Decimal(centavos_totales or 0) / Decimal(100)).quantize(CENTAVO)


def _saldo_total(obligaciones, campo, modelo_pago, relacion, *, validar=False):
    abonados = modelo_pago.objects.filter(**{relacion: OuterRef("pk")}, estado="CONFIRMADO", reversion__isnull=True).order_by().values(relacion).annotate(total=Sum(centavos("monto"))).values("total")
    if modelo_pago is PagoMensualidad:
        abonados = modelo_pago.objects.filter(**{relacion: OuterRef("pk")}, estado="CONFIRMADO", reversion__isnull=True).order_by().values(relacion).annotate(total=Sum(centavos("monto")-centavos("monto_mora"))).values("total")
    cuentas = obligaciones.annotate(_abonado=Coalesce(Subquery(abonados, output_field=BigIntegerField()), Value(0))).annotate(_saldo=centavos(campo) - F("_abonado"))
    totales = cuentas.aggregate(saldo=Sum("_saldo"), negativos=Count("pk", filter=Q(_saldo__lt=0)))
    if validar and totales["negativos"]:
        raise ValidationError("Hay mensualidades cuyo saldo requiere revisión técnica.")
    return importe(totales["saldo"])


def mensualidades_operativas(inscripciones):
    """Obligaciones existentes habilitadas con matrícula respaldada por pago vigente."""
    respaldo = PagoInscripcion.objects.filter(inscripcion_id=OuterRef("pk"), estado="CONFIRMADO", reversion__isnull=True)
    formales = inscripciones.filter(estado__in=("INSCRITO", "RETIRADO")).annotate(_respaldo=Exists(respaldo)).filter(_respaldo=True)
    return Mensualidad.objects.filter(inscripcion__in=formales, habilitada=True, suspension_retiro__isnull=True)


def resumen_financiero_ciclo(*, actor, ciclo, propio=False):
    actor = exigir_finanzas(actor, "cajeros" if propio else "recaudacion")
    inscripciones = Inscripcion.objects.filter(ciclo_escolar=ciclo)
    tipos = tipos_autorizados(actor)
    ins, mens, reversos, fisico, sin_caja, cantidad = CERO, CERO, CERO, CERO, CERO, 0
    for tipo, modelo in (("INSCRIPCION", PagoInscripcion), ("MENSUALIDAD", PagoMensualidad)):
        if tipo not in tipos:
            continue
        pagos = modelo.objects.filter(inscripcion__in=inscripciones, estado="CONFIRMADO")
        if propio:
            pagos = pagos.filter(recibido_por=actor)
        resumen = pagos.aggregate(
            bruto=Sum(centavos("monto")), anulado=Sum(centavos("monto"), filter=Q(reversion__isnull=False)),
            fisico=Sum(centavos("movimiento_caja__monto")), sin_caja=Sum(centavos("monto"), filter=Q(movimiento_caja__isnull=True)), cantidad=Count("pk"),
        )
        if tipo == "INSCRIPCION":
            ins = importe(resumen["bruto"])
        else:
            mens = importe(resumen["bruto"])
        reversos += importe(resumen["anulado"]); fisico += importe(resumen["fisico"]); sin_caja += importe(resumen["sin_caja"])
        cantidad += resumen["cantidad"]
    resultado = {"recaudacion": dict(componer_recaudacion(ins, mens, reversos, fisico, sin_caja)), "cantidad": cantidad, "tipos": tipos}
    if not propio:
        resultado["saldo_inscripcion"] = _saldo_total(
            inscripciones.filter(estado__in=(Inscripcion.Estado.INSCRITO, Inscripcion.Estado.RETIRADO)),
            "costo_inscripcion", PagoInscripcion, "inscripcion_id",
        )
        resultado["saldo_mensualidades"] = _saldo_total(mensualidades_operativas(inscripciones).annotate(_neto=F("importe_historico") - F("descuento_beca")), "_neto", PagoMensualidad, "mensualidad_id", validar=True)
    if "MENSUALIDAD" in tipos:
        from .mora_models import CargoMora
        pagos_mora=PagoMensualidad.objects.filter(inscripcion__in=inscripciones)
        if propio:
            pagos_mora=pagos_mora.filter(recibido_por=actor)
        mora=importe(pagos_mora.aggregate(total=Sum(centavos("monto_mora")))["total"])
        resultado["recaudacion"]["Mensualidades"]-=mora
        resultado["recaudacion"]["Mora"]=mora
        if not propio:
            cargos=CargoMora.objects.filter(mensualidad__in=mensualidades_operativas(inscripciones))
            registrado=importe(cargos.aggregate(total=Sum(centavos("importe")))["total"])
            recibido=importe(PagoMensualidad.objects.filter(cargo_mora__in=cargos,reversion__isnull=True).aggregate(total=Sum(centavos("monto_mora")))["total"])
            resultado["saldo_mora"]=registrado-recibido
            resultado["saldo_mensualidades"]+=registrado-recibido
    if "EVENTO" in tipos:
        from .evento_models import PagoEvento
        eventos=PagoEvento.objects.filter(solicitud__evento__ciclo=ciclo)
        if propio:eventos=eventos.filter(recibido_por=actor)
        ev=eventos.aggregate(bruto=Sum(centavos("monto")),anulado=Sum(centavos("monto"),filter=Q(reversion__isnull=False)),fisico=Sum(centavos("movimiento_caja__monto")),cantidad=Count("pk"))
        bruto=importe(ev["bruto"]);anulado=importe(ev["anulado"])
        resultado["recaudacion"].update({"Cuotas extraordinarias / eventos":bruto,"Eventos anulados":anulado})
        resultado["recaudacion"]["Entradas físicas registradas"]+=importe(ev["fisico"])
        resultado["recaudacion"]["Por conciliar institucional"]+=anulado
        resultado["cantidad"]+=ev["cantidad"]
    return resultado
