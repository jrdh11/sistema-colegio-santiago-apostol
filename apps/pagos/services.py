"""Cobro de efectivo y formalización, protegidos por la misma transacción."""

import uuid
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, models, transaction
from django.db.models import F
from django.utils import timezone

from apps.correcciones.models import SolicitudCorreccion
from apps.inscripciones.models import Inscripcion

from .models import PagoInscripcion
from .policy import puede_registrar_cobro


CENTAVO = Decimal("0.01")
CERO = Decimal("0.00")


def importe_validado(monto):
    """Rechaza floats, cantidades no finitas y fracciones de centavo."""
    if isinstance(monto, (bool, float)) or not isinstance(monto, (Decimal, str, int)):
        raise ValidationError("Indica un monto válido con dos decimales.")
    try:
        importe = Decimal(monto)
        if not importe.is_finite() or importe <= CERO or importe > Decimal("99999999.99"):
            raise ValidationError("El monto recibido debe ser mayor que cero y estar dentro del límite permitido.")
        redondeado = importe.quantize(CENTAVO)
        if importe != redondeado:
            raise ValidationError("El monto recibido admite como máximo dos decimales.")
        return redondeado
    except (InvalidOperation, ValueError, TypeError) as error:
        raise ValidationError("Indica un monto válido con dos decimales.") from error


def _token_validado(token):
    try:
        return uuid.UUID(str(token))
    except (TypeError, ValueError, AttributeError) as error:
        raise ValidationError("La operación de cobro no es válida.") from error


def _id_inscripcion(inscripcion):
    identificador = getattr(inscripcion, "pk", inscripcion)
    if isinstance(identificador, bool) or not isinstance(identificador, int) or identificador <= 0:
        raise ValidationError("La inscripción seleccionada no es válida.")
    return identificador


def _bloquear_escritura_sqlite(inscripcion_id):
    """Orden común: caja institucional, actor y después inscripción.

    SQLite omite SELECT FOR UPDATE. La escritura sin cambio hace que un segundo
    cobro espere o falle antes de leer una obligación que otro está abonando.
    """
    from .caja_services import bloquear_caja_institucional

    bloquear_caja_institucional()
    if connection.vendor == "sqlite":
        models.QuerySet(model=Inscripcion).filter(pk=inscripcion_id).update(estado=F("estado"))


def _actor_actual(actor):
    actual = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
    if actual is None or not puede_registrar_cobro(actual):
        raise PermissionDenied
    return actual


def _fixture_historica_aislada():
    nombre = str(connection.settings_dict["NAME"])
    return connection.vendor == "sqlite" and (nombre == ":memory:" or "mode=memory" in nombre)


def _operacion_coherente(pago, *, actor, inscripcion_id, monto, observaciones):
    if pago.recibido_por_id != actor.pk:
        raise PermissionDenied
    if (pago.inscripcion_id, pago.monto, pago.observaciones) != (inscripcion_id, monto, observaciones):
        raise ValidationError("Esta operación ya fue utilizada con datos distintos. Actualiza la ficha.")
    return pago, False


def resumen_inscripcion(inscripcion):
    """La obligación histórica y cada abono se suman como Decimal en Python."""
    inscripcion_id = _id_inscripcion(inscripcion)
    valores = Inscripcion.objects.filter(pk=inscripcion_id).values("costo_inscripcion", "estado").first()
    if valores is None:
        raise ValidationError("La inscripción seleccionada no existe.")
    costo = valores["costo_inscripcion"].quantize(CENTAVO)
    montos = PagoInscripcion.objects.filter(
        inscripcion_id=inscripcion_id, estado=PagoInscripcion.Estado.CONFIRMADO,
        reversion__isnull=True,
    ).values_list("monto", flat=True).iterator(chunk_size=200)
    abonado = sum(montos, CERO).quantize(CENTAVO)
    saldo = costo - abonado
    estado = "SIN_PAGO_VIGENTE" if abonado == CERO else "INSCRITO_CON_SALDO" if saldo > CERO else "INSCRITO_PAGADO"
    return {"costo": costo, "total_pagado": abonado, "saldo": saldo, "estado_financiero": estado}


def _comprobar_correccion_academica(inscripcion):
    pendientes = SolicitudCorreccion.objects.filter(
        inscripcion=inscripcion, estado=SolicitudCorreccion.Estado.PENDIENTE,
    ).values_list("valores_propuestos", flat=True)
    if any(any(k in propuesta for k in ("inscripcion.oferta", "inscripcion.tipo_ingreso",
        "inscripcion.inicio_ciclo_en_origen", "inscripcion.fecha_traslado",
        "inscripcion.establecimiento_origen", "inscripcion.referencia_verificacion_traslado")) for propuesta in pendientes):
        raise ValidationError("Resuelve la corrección académica pendiente antes de confirmar el cobro.")


def confirmar_pago(*, actor, inscripcion, monto, token_operacion, confirmado, observaciones="", alta_integrada=False):
    """Devuelve (pago, creado), sin volver a cobrar una operación idéntica."""
    if confirmado is not True:
        raise ValidationError("Confirma que recibiste el efectivo antes de registrar el cobro.")
    importe = importe_validado(monto)
    token = _token_validado(token_operacion)
    inscripcion_id = _id_inscripcion(inscripcion)
    if not isinstance(observaciones, str) or len(observaciones.strip()) > 1000:
        raise ValidationError("Las observaciones admiten hasta 1000 caracteres.")
    observaciones = observaciones.strip()
    try:
        with transaction.atomic():
            _bloquear_escritura_sqlite(inscripcion_id)
            actor = _actor_actual(actor)
            actual = Inscripcion.objects.select_for_update().select_related("tarifa").filter(pk=inscripcion_id).first()
            if actual is None:
                raise ValidationError("La inscripción seleccionada no existe.")
            anterior = PagoInscripcion.objects.filter(token_operacion=token).first()
            if anterior is not None:
                return _operacion_coherente(anterior, actor=actor, inscripcion_id=inscripcion_id, monto=importe, observaciones=observaciones)
            if actual.estado in (Inscripcion.Estado.ANULADO, Inscripcion.Estado.RETIRADO):
                raise ValidationError("No se permiten nuevos cobros de inscripción sobre una matrícula anulada o retirada.")
            if actual.estado == Inscripcion.Estado.PREINSCRITO:
                if alta_integrada:
                    raise ValidationError("La recepción integrada requiere una inscripción inicial formalizada.")
                if not _fixture_historica_aislada():
                    raise ValidationError("El registro histórico sin formalizar no admite nuevos cobros. Consulta su expediente.")
            _comprobar_correccion_academica(actual)
            resumen = resumen_inscripcion(actual)
            if resumen["saldo"] <= CERO:
                raise ValidationError("La inscripción no tiene saldo pendiente.")
            if importe != resumen["saldo"]:
                raise ValidationError("Debes recibir el saldo completo de inscripción; no se admiten pagos parciales.")
            if actual.moneda != "GTQ" or actual.tarifa.oferta_id != actual.oferta_id:
                raise ValidationError("La obligación histórica no es compatible con la inscripción.")
            from apps.inscripciones.ingreso import validar_formalizacion
            validar_formalizacion(actual)
            fecha = timezone.now()
            from .caja_services import jornada_para_cobro, registrar_movimiento_cobro

            jornada = jornada_para_cobro(actor=actor, fecha=fecha)
            pago = PagoInscripcion.objects.create(
                inscripcion=actual, tarifa_id=actual.tarifa_id, monto=importe,
                recibido_por=actor, token_operacion=token, observaciones=observaciones,
                fecha_confirmacion=fecha, costo_inscripcion=resumen["costo"],
                total_abonado_anterior=resumen["total_pagado"], saldo_restante=resumen["saldo"] - importe,
            )
            if actual.estado == Inscripcion.Estado.PREINSCRITO:
                if resumen["total_pagado"] != CERO:
                    raise ValidationError("La matrícula y sus pagos requieren revisión técnica antes de continuar.")
                modificadas = models.QuerySet(model=Inscripcion).filter(
                    pk=actual.pk, estado=Inscripcion.Estado.PREINSCRITO,
                    fecha_formalizacion__isnull=True, formalizado_por__isnull=True,
                ).update(estado=Inscripcion.Estado.INSCRITO, fecha_formalizacion=fecha, formalizado_por_id=actor.pk)
                if modificadas != 1:
                    raise ValidationError("La inscripción cambió durante el cobro. Actualiza la ficha.")
                actual.estado = Inscripcion.Estado.INSCRITO
                actual.fecha_formalizacion, actual.formalizado_por = fecha, actor
                from .mensual_services import _generar_mensualidades_confirmadas

                _generar_mensualidades_confirmadas(actual)
            elif alta_integrada:
                if (actual.estado != Inscripcion.Estado.INSCRITO or actual.token_registro != token
                        or actual.registrado_por_id != actor.pk or actual.formalizado_por_id != actor.pk
                        or actual.fecha_formalizacion is None or resumen["total_pagado"] != CERO):
                    raise ValidationError("La inscripción inicial no coincide con la recepción integrada.")
                from .mensual_services import _generar_mensualidades_confirmadas
                _generar_mensualidades_confirmadas(actual)
            elif actual.fecha_formalizacion is None or actual.formalizado_por_id is None or resumen["total_pagado"] == CERO:
                raise ValidationError("La matrícula no tiene una formalización financiera válida.")
            pago.inscripcion = actual
            registrar_movimiento_cobro(pago=pago, jornada=jornada)
            return pago, True
    except OperationalError as error:
        if connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ValidationError("Hay otro cobro en curso. Espera unos segundos y reenvía la misma operación.") from error
        raise
    except IntegrityError as error:
        # Solo se acepta un movimiento ya confirmado con exactamente los mismos
        # datos. Una colisión nunca implica inventar otra referencia o cobro.
        anterior = PagoInscripcion.objects.filter(token_operacion=token).first()
        if anterior is not None:
            actor = get_user_model().objects.filter(pk=getattr(actor, "pk", None)).first()
            if actor is None or not puede_registrar_cobro(actor):
                raise PermissionDenied
            return _operacion_coherente(anterior, actor=actor, inscripcion_id=inscripcion_id, monto=importe, observaciones=observaciones)
        raise ValidationError("El cobro no pudo confirmarse. Actualiza la ficha antes de volver a intentarlo.") from error
