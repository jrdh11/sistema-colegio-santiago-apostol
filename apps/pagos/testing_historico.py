"""Fixtures explícitas de evidencia anterior a CSA-PAG-02. Nunca flujo operativo."""
import uuid
from decimal import Decimal
from django.db import connection, models, transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from .mensual_models import PagoMensualidad, SolicitudParcialMensualidad
from .mensual_services import resumen_mensualidad

def _aislada():
    nombre = str(connection.settings_dict["NAME"])
    assert connection.vendor == "sqlite" and (nombre == ":memory:" or "mode=memory" in nombre), "Fixture solo en SQLite aislada"

def solicitud_historica(*, actor, mensualidad, monto, motivo, token_operacion, origen_pago="FAMILIA"):
    _aislada()
    return SolicitudParcialMensualidad.objects.create(mensualidad=mensualidad, monto=Decimal(monto),
        saldo_original=resumen_mensualidad(mensualidad)["saldo"], solicitante=actor,
        motivo=motivo, token_operacion=token_operacion, origen_pago=origen_pago), True

def aprobacion_historica(*, actor, solicitud, vigente_hasta, observaciones=""):
    _aislada()
    solicitud.refresh_from_db()
    if solicitud.estado != "PENDIENTE":
        raise ValidationError("Fixture histórica ya resuelta.")
    models.QuerySet(model=SolicitudParcialMensualidad).filter(pk=solicitud.pk).update(
        estado="APROBADA", resuelto_por=actor, fecha_resolucion=timezone.now(), vigente_hasta=vigente_hasta)
    solicitud.refresh_from_db()
    return solicitud

def abono_historico(*, actor, mensualidad, monto, autorizacion, origen_pago="FAMILIA", token_operacion=None, confirmado=True):
    _aislada()
    from .caja_services import jornada_para_cobro, registrar_movimiento_cobro
    from .beca_services import fuente_cobro
    monto=Decimal(monto)
    balance=resumen_mensualidad(mensualidad)
    assert confirmado and 0 < monto < balance["saldo"]
    autorizacion.refresh_from_db()
    assert autorizacion.estado=="APROBADA" and autorizacion.monto==monto
    if origen_pago=="TERCERO":
        recibido=sum((p.monto_principal for p in mensualidad.pagos.filter(origen_pago="TERCERO",reversion__isnull=True)),Decimal("0"))
        if recibido+monto>mensualidad.cobertura_externa:
            raise ValidationError("La fixture excede su cobertura histórica.")
    with transaction.atomic():
        ahora=timezone.now()
        jornada=jornada_para_cobro(actor=actor,fecha=ahora)
        pago=PagoMensualidad.objects.create(mensualidad=mensualidad,inscripcion=mensualidad.inscripcion,
            tarifa_id=mensualidad.inscripcion.tarifa_id,autorizacion=autorizacion,monto=monto,
            recibido_por=actor,origen_pago=origen_pago,tercero_financiador=fuente_cobro(mensualidad,origen_pago,monto),
            token_operacion=token_operacion or uuid.uuid4(),fecha_confirmacion=ahora,
            importe_mensualidad=mensualidad.importe_neto,total_abonado_anterior=balance["total_pagado"],
            saldo_restante=balance["saldo"]-monto,moneda=mensualidad.moneda)
        registrar_movimiento_cobro(pago=pago,jornada=jornada)
        models.QuerySet(model=SolicitudParcialMensualidad).filter(pk=autorizacion.pk).update(
            estado="UTILIZADA",fecha_uso=ahora,fecha_cierre=ahora,resultado_cierre="Evidencia sintética anterior a CSA-PAG-02")
        return pago,True
