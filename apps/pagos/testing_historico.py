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


def beca_externa_historica(*, actor, inscripcion, porcentaje=None, monto_fijo=None,
        mes_inicial=1, mes_final=10, tercero_financiador, motivo):
    """Evidencia anterior a la clasificación simple; solo para bases de prueba en memoria."""
    _aislada()
    from .beca_models import BecaEstudiante, HistorialBeca
    with transaction.atomic():
        beca = BecaEstudiante(inscripcion=inscripcion, tipo="EXTERNA", porcentaje=porcentaje,
            monto_fijo=monto_fijo, mes_inicial=mes_inicial, mes_final=mes_final,
            tercero_financiador=tercero_financiador, motivo=motivo,
            estado="REGISTRADA", registrado_por=actor, token_operacion=uuid.uuid4())
        beca.save()
        HistorialBeca.objects.create(beca=beca, actor=actor, accion="REGISTRADA", motivo=motivo,
            evidencia={"porcentaje": str(porcentaje) if porcentaje is not None else None,
                "monto_fijo": str(monto_fijo) if monto_fijo is not None else None,
                "tercero": tercero_financiador})
        return beca


def preinscripcion_historica(*, actor, datos, token_registro):
    """Preparación explícita de expedientes anteriores a CSA-INS-03B."""
    _aislada()
    from apps.inscripciones.services import _registrar_expediente
    with transaction.atomic():
        return _registrar_expediente(actor=actor, datos=datos, token_registro=token_registro,
                                     historico_pruebas=True)


def inscripcion_historica_de_modelo(**datos):
    """Fila histórica ficticia para escenarios que no usan el formulario anterior."""
    _aislada()
    from apps.inscripciones.models import Inscripcion
    with transaction.atomic():
        registro = Inscripcion(**datos)
        registro._fixture_historica = True
        registro.save()
        return registro


def pago_inscripcion_historico(*, actor, inscripcion, monto, token_operacion, confirmado, observaciones=''):
    """Conserva escenarios de abonos anteriores; pagos completos usan producción."""
    _aislada()
    from .services import (confirmar_pago, importe_validado, resumen_inscripcion, _token_validado,
        _id_inscripcion, _bloquear_escritura_sqlite, _actor_actual, _operacion_coherente,
        _comprobar_correccion_academica)
    from .models import PagoInscripcion
    from apps.inscripciones.models import Inscripcion
    from apps.inscripciones.ingreso import validar_formalizacion
    from .caja_services import jornada_para_cobro, registrar_movimiento_cobro
    from .mensual_services import _generar_mensualidades_confirmadas
    importe=importe_validado(monto)
    token=_token_validado(token_operacion)
    ident=_id_inscripcion(inscripcion)
    anterior=PagoInscripcion.objects.filter(token_operacion=token).first()
    if anterior or importe>=resumen_inscripcion(inscripcion)['saldo'] or confirmado is not True:
        return confirmar_pago(actor=actor,inscripcion=inscripcion,monto=monto,token_operacion=token,
            confirmado=confirmado,observaciones=observaciones)
    with transaction.atomic():
        _bloquear_escritura_sqlite(ident)
        actor=_actor_actual(actor)
        actual=Inscripcion.objects.get(pk=ident)
        anterior=PagoInscripcion.objects.filter(token_operacion=token).first()
        if anterior:
            return _operacion_coherente(anterior,actor=actor,inscripcion_id=ident,monto=importe,observaciones=observaciones)
        _comprobar_correccion_academica(actual)
        validar_formalizacion(actual)
        if actual.estado=='ANULADO': raise ValidationError('Inscripción anulada')
        resumen=resumen_inscripcion(actual)
        if importe>resumen['saldo']: raise ValidationError('Saldo insuficiente')
        fecha=timezone.now()
        jornada=jornada_para_cobro(actor=actor,fecha=fecha)
        pago=PagoInscripcion.objects.create(inscripcion=actual,tarifa=actual.tarifa,monto=importe,
            recibido_por=actor,token_operacion=token,observaciones=observaciones,fecha_confirmacion=fecha,
            costo_inscripcion=resumen['costo'],total_abonado_anterior=resumen['total_pagado'],saldo_restante=resumen['saldo']-importe)
        if actual.estado=='PREINSCRITO':
            models.QuerySet(model=Inscripcion).filter(pk=ident).update(estado='INSCRITO',fecha_formalizacion=fecha,formalizado_por=actor)
            actual.refresh_from_db()
            _generar_mensualidades_confirmadas(actual)
        registrar_movimiento_cobro(pago=pago,jornada=jornada)
        return pago,True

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
