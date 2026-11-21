"""Salidas físicas, cortes opcionales y excepciones de fondo de Caja General."""

import hashlib
import json
import uuid
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from .caja_control_models import AutorizacionFondoCaja, CorteCaja, EvidenciaDepositoCaja
from .caja_models import JornadaCaja, MovimientoCaja
from .caja_policy import es_direccion_caja, puede_abrir_caja
from .denominaciones import normalizar_desglose, total_desglose
from .caja_services import (
    CERO, _actor_actual, _id_jornada, _importe_no_negativo, _jornada_bloqueada,
    _movimientos_completos, _resumen_actual, _texto, _transaccion_caja,
    fondo_apertura_propuesto,
)
from .services import _token_validado

FONDO_MINIMO = Decimal("500.00")
ENTIDADES_DEPOSITO_CORTE = ("Acredicom R.L.",)


def _texto_corto(valor, etiqueta, obligatorio=True):
    if not isinstance(valor, str) or len(valor.strip()) > 200 or (obligatorio and not valor.strip()):
        raise ValidationError(f"{etiqueta} debe tener entre 1 y 200 caracteres.")
    return valor.strip()


def registrar_retiro(*, actor, jornada, tipo, monto, destinatario, referencia, motivo,
                    observaciones="", token_operacion, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma la salida física de efectivo.")
    if tipo != MovimientoCaja.TipoRetiro.DEPOSITO:
        raise ValidationError("Los nuevos retiros solo pueden destinarse a depósito bancario.")
    importe = _importe_no_negativo(monto)
    if importe <= CERO:
        raise ValidationError("El retiro debe ser mayor que cero.")
    destinatario = _texto_corto(destinatario, "El banco")
    referencia = _texto_corto(referencia, "La referencia", obligatorio=False)
    motivo = _texto(motivo, obligatorio=True)
    observaciones = _texto(observaciones)
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_abrir_caja)
        actual = _jornada_bloqueada(jornada)
        anterior = MovimientoCaja.objects.filter(token_retiro=token).first()
        if anterior:
            if (anterior.recibido_por_id, anterior.jornada_id, anterior.tipo_retiro, anterior.monto,
                anterior.destinatario_retiro, anterior.referencia_retiro, anterior.motivo_retiro,
                anterior.observaciones_retiro) != (actor.pk, actual.pk, tipo, importe, destinatario, referencia, motivo, observaciones):
                raise ValidationError("El token de retiro ya se utilizó con datos diferentes.")
            return anterior, False
        if actual.estado != JornadaCaja.Estado.ABIERTA or actual.fecha_operativa != timezone.localdate():
            raise ValidationError("El retiro requiere una jornada abierta y vigente.")
        from .custodia_services import custodia_actual, verificar_disponibilidad_operativa
        verificar_disponibilidad_operativa(actual, actor)
        custodia = custodia_actual(actual)
        if custodia and custodia.responsable_id != actor.pk:
            raise PermissionDenied("Solo el custodio vigente puede registrar una salida física de caja.")
        resumen = _resumen_actual(actual, _movimientos_completos().filter(jornada=actual))
        disponible = max(resumen["efectivo_esperado"] - FONDO_MINIMO, CERO)
        if importe > disponible:
            raise ValidationError(f"El retiro máximo es Q{disponible:.2f}; deben permanecer Q500.00 en caja.")
        ahora = timezone.now()
        return MovimientoCaja.objects.create(
            jornada=actual, tipo_retiro=tipo, token_retiro=token,
            destinatario_retiro=destinatario, referencia_retiro=referencia,
            motivo_retiro=motivo, observaciones_retiro=observaciones,
            monto=importe, fecha=ahora, recibido_por=actor,
        ), True


def registrar_evidencia_deposito(*, actor, movimiento, numero_boleta, fecha_deposito,
                                monto_depositado, referencia_bancaria="", observaciones="",
                                token_operacion, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma la evidencia bancaria.")
    numero_boleta = _texto_corto(numero_boleta, "El número de boleta").upper()
    if len(numero_boleta) > 120:
        raise ValidationError("El número de boleta no puede superar 120 caracteres.")
    monto_depositado = _importe_no_negativo(monto_depositado)
    if monto_depositado <= CERO:
        raise ValidationError("El monto depositado debe ser mayor que cero.")
    referencia_bancaria = _texto_corto(referencia_bancaria, "La referencia bancaria", obligatorio=False)
    observaciones = _texto(observaciones)
    if type(fecha_deposito) is not date or fecha_deposito > timezone.localdate():
        raise ValidationError("Indica una fecha de depósito válida, no futura.")
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actor = _actor_actual(actor, lambda usuario: puede_abrir_caja(usuario) or es_direccion_caja(usuario))
        retiro = MovimientoCaja.objects.select_for_update().filter(identificador=movimiento, tipo_retiro="DEPOSITO").first()
        if retiro is None:
            raise ValidationError("El retiro bancario no existe.")
        if monto_depositado != retiro.monto:
            raise ValidationError("El monto depositado debe coincidir exactamente con el retiro registrado.")
        if fecha_deposito < timezone.localtime(retiro.fecha).date():
            raise ValidationError("La fecha de depósito no puede preceder la salida de caja.")
        if retiro.recibido_por_id != actor.pk and not es_direccion_caja(actor):
            raise PermissionDenied
        anterior = EvidenciaDepositoCaja.objects.filter(movimiento=retiro).first()
        if anterior:
            if (anterior.token_operacion, anterior.numero_boleta, anterior.monto_depositado,
                anterior.referencia_bancaria, anterior.fecha_deposito, anterior.observaciones) != (
                token, numero_boleta, monto_depositado, referencia_bancaria, fecha_deposito, observaciones,
            ):
                raise ValidationError("El depósito ya tiene evidencia registrada.")
            return anterior, False
        if EvidenciaDepositoCaja.objects.filter(numero_boleta=numero_boleta).exists():
            raise ValidationError("La boleta bancaria ya está vinculada a otro retiro.")
        try:
            with transaction.atomic():
                evidencia = EvidenciaDepositoCaja.objects.create(
                    token_operacion=token, movimiento=retiro, numero_boleta=numero_boleta,
                    monto_depositado=monto_depositado, referencia_bancaria=referencia_bancaria,
                    fecha_deposito=fecha_deposito, registrado_por=actor, observaciones=observaciones,
                )
        except IntegrityError as error:
            raise ValidationError("La boleta o el retiro ya tiene evidencia bancaria registrada.") from error
        return evidencia, True


def datos_corte(jornada):
    """Resumen de solo lectura; el POST vuelve a calcularlo bajo el mutex de Caja."""
    actual = JornadaCaja.objects.filter(pk=getattr(jornada, "pk", jornada), caja_id=1).first()
    if actual is None:
        raise ValidationError("La jornada seleccionada no existe.")
    return _datos_corte(actual)


def _datos_corte(actual):
    ultimo = CorteCaja.objects.filter(jornada=actual).order_by("-pk").first()
    inicial = ultimo.movimiento_final_id if ultimo else 0
    filas = list(MovimientoCaja.objects.filter(jornada=actual, pk__gt=inicial).order_by("pk"))
    ingresos = sum((fila.monto for fila in filas if not fila.tipo_retiro), CERO)
    retiros = sum((fila.monto for fila in filas if fila.tipo_retiro), CERO)
    resumen = _resumen_actual(actual, _movimientos_completos().filter(jornada=actual))
    actual_esperado = resumen["efectivo_esperado"]
    return {
        "filas": filas,
        "puede_cortar": bool(filas or ultimo is None),
        "inicial": inicial,
        "final": filas[-1].pk if filas else inicial,
        "ingresos": ingresos,
        "retiros": retiros,
        "saldo_anterior": actual_esperado - ingresos + retiros,
        "saldo_actual": actual_esperado,
    }


def registrar_corte(*, actor, jornada, token_operacion, observaciones="", confirmado, desglose=None):
    if confirmado is not True:
        raise ValidationError("Confirma el registro del corte de caja.")
    token = _token_validado(token_operacion)
    observaciones = _texto(observaciones)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_abrir_caja)
        actual = _jornada_bloqueada(jornada)
        ahora = timezone.now()
        fecha_local = timezone.localtime(ahora)
        anterior = CorteCaja.objects.filter(token_operacion=token).first()
        if anterior:
            if anterior.jornada_id != actual.pk or anterior.registrado_por_id != actor.pk or anterior.observaciones != observaciones:
                raise ValidationError("El token de corte ya se utilizó con otros datos.")
            if anterior.desglose is None:
                if desglose is not None:
                    raise ValidationError("El corte histórico no tiene un conteo físico registrado.")
            elif normalizar_desglose(desglose) != anterior.desglose:
                raise ValidationError("El token de corte ya se utilizó con otro conteo.")
            return anterior, False
        if desglose is None:
            raise ValidationError("Registra el conteo físico por denominaciones para el corte.")
        cantidades = normalizar_desglose(desglose)
        contado = total_desglose(cantidades)
        if actual.estado != JornadaCaja.Estado.ABIERTA or actual.fecha_operativa != fecha_local.date():
            raise ValidationError("El corte requiere una jornada abierta y vigente.")
        if fecha_local.hour < 16:
            raise ValidationError("El corte diario puede registrarse desde las 16:00, hora de Guatemala.")
        from .custodia_services import verificar_disponibilidad_operativa
        verificar_disponibilidad_operativa(actual, actor)
        datos = _datos_corte(actual)
        filas = datos["filas"]
        if not datos["puede_cortar"]:
            raise ValidationError("No hay movimientos nuevos desde el último corte.")
        diferencia = contado - datos["saldo_actual"]
        if diferencia and not observaciones:
            raise ValidationError("Justifica la diferencia entre el efectivo contado y el esperado.")
        huella = hashlib.sha256(json.dumps([
            (fila.pk, str(fila.identificador), str(fila.monto), fila.tipo_retiro) for fila in filas
        ], separators=(",", ":")).encode()).hexdigest()
        return CorteCaja.objects.create(
            token_operacion=token, jornada=actual, registrado_por=actor, fecha=ahora,
            movimiento_inicial_id=datos["inicial"], movimiento_final_id=datos["final"],
            ingresos_periodo=datos["ingresos"], retiros_periodo=datos["retiros"],
            efectivo_esperado=datos["saldo_actual"], huella_movimientos=huella,
            desglose=cantidades, total_contado=contado, diferencia=diferencia,
            observaciones=observaciones,
        ), True


def registrar_corte_con_retiro(*, actor, jornada, token_operacion, observaciones="", confirmado,
                              desglose, retirar_deposito=False, monto_retiro=None,
                              entidad_financiera="", observaciones_retiro=""):
    """Conserva el corte previo al retiro y confirma ambas operaciones juntas."""
    if type(retirar_deposito) is not bool:
        raise ValidationError("Indica si realizarás un retiro bancario.")
    token = _token_validado(token_operacion)
    token_retiro = uuid.uuid5(uuid.NAMESPACE_URL, f"csa:corte:retiro:{token}")
    if retirar_deposito:
        importe = _importe_no_negativo(monto_retiro)
        if importe <= CERO:
            raise ValidationError("El retiro debe ser mayor que cero.")
        banco = _texto_corto(entidad_financiera, "El banco")
        if banco not in ENTIDADES_DEPOSITO_CORTE:
            raise ValidationError("Selecciona una entidad financiera permitida para el corte.")
        nota_retiro = _texto(observaciones_retiro)
    elif monto_retiro is not None or entidad_financiera or observaciones_retiro:
        raise ValidationError("Selecciona el retiro bancario para registrar sus datos.")

    with transaction.atomic():
        corte, creado = registrar_corte(
            actor=actor, jornada=jornada, token_operacion=token,
            observaciones=observaciones, confirmado=confirmado, desglose=desglose,
        )
        anterior = MovimientoCaja.objects.filter(token_retiro=token_retiro).first()
        if not creado and bool(anterior) != retirar_deposito:
            raise ValidationError("El corte ya se registró con otra selección de retiro bancario.")
        if not retirar_deposito:
            return corte, None, creado
        if corte.total_contado - importe < FONDO_MINIMO:
            raise ValidationError("El retiro dejaría menos de Q500.00 del efectivo contado en caja.")
        retiro, _ = registrar_retiro(
            actor=actor, jornada=jornada, tipo=MovimientoCaja.TipoRetiro.DEPOSITO,
            monto=importe, destinatario=banco, referencia="",
            motivo=f"Depósito bancario posterior al corte {corte.identificador}",
            observaciones=nota_retiro, token_operacion=token_retiro, confirmado=True,
        )
        return corte, retiro, creado


def autorizar_fondo_excepcional(*, actor, fondo, motivo, token_operacion, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma la excepción de fondo.")
    importe = _importe_no_negativo(fondo)
    motivo = _texto(motivo, obligatorio=True)
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actor = _actor_actual(actor, es_direccion_caja)
        anterior = AutorizacionFondoCaja.objects.filter(token_operacion=token).first()
        if anterior:
            if (anterior.autorizado_por_id, anterior.fondo_autorizado, anterior.motivo) != (actor.pk, importe, motivo):
                raise ValidationError("El token de excepción ya se utilizó con otros datos.")
            return anterior, False
        if JornadaCaja.objects.filter(estado__in=("ABIERTA", "EN_ARQUEO")).exists():
            raise ValidationError("Cierra la jornada activa antes de autorizar otro fondo.")
        ultima, propuesto = fondo_apertura_propuesto()
        if ultima is None or importe == propuesto:
            raise ValidationError("La excepción solo procede si el fondo difiere del último conteo cerrado.")
        return AutorizacionFondoCaja.objects.create(
            token_operacion=token, jornada_anterior=ultima, fondo_autorizado=importe,
            motivo=motivo, autorizado_por=actor,
        ), True
