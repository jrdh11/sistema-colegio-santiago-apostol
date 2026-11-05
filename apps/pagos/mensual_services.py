"""Obligaciones y efectivo mensual; toda autorización se revalida al cobrar."""

from contextlib import contextmanager
from datetime import datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, models, transaction
from django.utils import timezone

from apps.inscripciones.models import Inscripcion

from .mensual_models import MESES, Mensualidad, PagoMensualidad, SolicitudParcialMensualidad
from .mensual_policy import puede_autorizar_parcialidad, puede_generar_mensualidades
from .models import PagoInscripcion
from .policy import puede_registrar_mensualidad, puede_solicitar_parcialidad
from .services import CENTAVO, CERO, _bloquear_escritura_sqlite, _comprobar_correccion_academica, _id_inscripcion, _token_validado, importe_validado


def _id_registro(registro, mensaje):
    identificador = getattr(registro, "pk", registro)
    if isinstance(identificador, bool) or not isinstance(identificador, int) or identificador <= 0:
        raise ValidationError(mensaje)
    return identificador


@contextmanager
def _transaccion(inscripcion_id):
    try:
        with transaction.atomic():
            _bloquear_escritura_sqlite(inscripcion_id)
            yield
    except OperationalError as error:
        if connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ValidationError("Hay otra operación en curso. Espera unos segundos y reenvía la misma solicitud.") from error
        raise
    except IntegrityError as error:
        raise ValidationError("La operación no pudo confirmarse. Actualiza la ficha y reenvía la misma solicitud.") from error


def _actor_actual(actor, comprobacion):
    actual = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
    if actual is None or not comprobacion(actual):
        raise PermissionDenied
    return actual


def _inscripcion_formalizada(inscripcion_id, *, bloquear=True):
    registros = Inscripcion.objects.select_related("ciclo_escolar", "tarifa")
    if bloquear:
        registros = registros.select_for_update()
    actual = registros.filter(pk=inscripcion_id).first()
    if actual is None:
        raise ValidationError("La inscripción seleccionada no existe.")
    if (
        actual.estado not in (Inscripcion.Estado.INSCRITO, Inscripcion.Estado.RETIRADO) or not actual.fecha_formalizacion
        or not actual.formalizado_por_id
        or not PagoInscripcion.objects.filter(
            inscripcion=actual, estado=PagoInscripcion.Estado.CONFIRMADO, reversion__isnull=True,
        ).exists()
    ):
        raise ValidationError("Las mensualidades requieren una inscripción formalizada con pago confirmado.")
    if actual.moneda != "GTQ" or actual.tarifa.oferta_id != actual.oferta_id:
        raise ValidationError("La obligación histórica requiere revisión antes de registrar mensualidades.")
    return actual


def _mes_habilitado(inscripcion, mes):
    fecha = timezone.localtime(inscripcion.fecha_formalizacion).date()
    anio = inscripcion.ciclo_escolar.anio
    return fecha.year < anio or (fecha.year == anio and mes >= fecha.month)


def _generar_mensualidades_confirmadas(inscripcion):
    """Escritor interno: exige transacción y matrícula previamente bloqueada.

    Se invoca junto al primer pago de inscripción; no recibe efectivo mensual.
    Los meses anteriores al ingreso no se habilitan hasta definir esa política.
    """
    if not connection.in_atomic_block:
        raise ValidationError("La preparación de mensualidades requiere una transacción.")
    actual = _inscripcion_formalizada(_id_inscripcion(inscripcion))
    if actual.estado == Inscripcion.Estado.RETIRADO:
        raise ValidationError("No se preparan obligaciones después del retiro.")
    meses = tuple(actual.ciclo_escolar.meses_mensualidad)
    if meses != tuple(numero for numero, _ in MESES):
        raise ValidationError("El ciclo debe configurar mensualidades de enero a octubre.")
    importe = importe_validado(actual.costo_mensualidad)
    existentes = {mensualidad.mes: mensualidad for mensualidad in Mensualidad.objects.filter(inscripcion=actual)}
    if any(mes not in meses for mes in existentes):
        raise ValidationError("El calendario histórico de mensualidades requiere revisión.")
    resultado = []
    for mes in meses:
        mensualidad = existentes.get(mes)
        if mensualidad is None:
            from .beca_services import beca_para_cuota
            beneficio = beca_para_cuota(actual, mes, importe) if _mes_habilitado(actual, mes) else {}
            mensualidad = Mensualidad.objects.create(**beneficio,
                inscripcion=actual, ciclo_escolar_id=actual.ciclo_escolar_id, mes=mes,
                importe_historico=importe, moneda=actual.moneda,
                habilitada=_mes_habilitado(actual, mes), fecha_vencimiento=None,
            )
        elif (mensualidad.ciclo_escolar_id, mensualidad.importe_historico, mensualidad.moneda) != (actual.ciclo_escolar_id, importe, actual.moneda):
            raise ValidationError("Las mensualidades registradas no coinciden con la obligación histórica.")
        resultado.append(mensualidad)
    return resultado


def generar_mensualidades(*, actor, inscripcion):
    inscripcion_id = _id_inscripcion(inscripcion)
    with _transaccion(inscripcion_id):
        _actor_actual(actor, puede_generar_mensualidades)
        return _generar_mensualidades_confirmadas(inscripcion_id)


def _resumen(cuenta, montos):
    importe = cuenta.importe_neto.quantize(CENTAVO)
    movimientos = list(montos)
    pagado = sum((p.monto_principal for p in movimientos), CERO).quantize(CENTAVO)
    saldo = importe - pagado
    if saldo < CERO:
        raise ValidationError("El saldo mensual requiere revisión técnica antes de continuar.")
    estado = "PAGADA" if saldo == CERO else "PARCIAL" if pagado > CERO else (
        "PENDIENTE" if cuenta.fecha_vencimiento and cuenta.fecha_vencimiento <= timezone.localdate() else "PROGRAMADA"
    )
    from .beca_services import desglose_pago, financiamiento_cuota, valores_beca
    desgloses = [desglose_pago(p) for p in movimientos]
    familia = sum((d[0] for d in desgloses), CERO)
    tercero = sum((d[1] for d in desgloses), CERO)
    sin_clasificar = sum((d[2] for d in desgloses), CERO)
    financiamiento = financiamiento_cuota(cuenta)
    cobertura = valores_beca(financiamiento, cuenta.importe_historico)["cobertura_externa"] if financiamiento else CERO
    resultado = {
        "pagos_tercero": tercero, "pagos_familia": familia, "pagos_sin_clasificar": sin_clasificar,
        "mensualidad": cuenta, "mes": cuenta.mes, "nombre_mes": cuenta.get_mes_display(),
        "nombre": cuenta.get_mes_display(), "importe": importe, "total_pagado": pagado,
        "tarifa_oficial": cuenta.importe_historico, "descuento_beca": cuenta.descuento_beca,
        "cobertura_externa": cobertura,
        "saldo": saldo, "estado_financiero": "CUBIERTA POR BECA" if importe == CERO else estado, "habilitada": cuenta.habilitada,
    }
    from .mora_services import estimar_mora, estado_vencimiento
    detalle = estimar_mora(cuenta,saldo)
    resultado.update(detalle)
    resultado["estado_vencimiento"] = estado_vencimiento(cuenta,saldo,detalle)
    resultado["suspendida"] = bool(cuenta.suspension_retiro_id)
    if cuenta.suspension_retiro_id:
        resultado.update(saldo_historico=saldo, saldo=CERO, total_pendiente=CERO, habilitada=False,
            mora_pendiente=CERO, estado_financiero="PAGADA ANTES DEL RETIRO — REVISIÓN" if pagado > CERO and saldo == CERO else "ABONOS ANTERIORES — REVISIÓN" if pagado > CERO else "SUSPENDIDA POR RETIRO",
            estado_vencimiento="Suspendida por retiro; revisar pagos o mora anteriores" if pagado or detalle["cargo"] else "Suspendida por retiro")
    return resultado


def resumen_mensualidad(mensualidad):
    cuenta_id = _id_registro(mensualidad, "Selecciona una mensualidad válida.")
    cuenta = Mensualidad.objects.filter(pk=cuenta_id).first()
    if cuenta is None:
        raise ValidationError("La mensualidad seleccionada no existe.")
    montos = PagoMensualidad.objects.filter(
        mensualidad=cuenta, estado=PagoMensualidad.Estado.CONFIRMADO, reversion__isnull=True,
    ).iterator(chunk_size=200)
    return _resumen(cuenta, montos)


def resumenes_inscripcion(inscripcion):
    """Diez filas reales o programadas; consultar nunca crea obligaciones."""
    if not isinstance(inscripcion, Inscripcion):
        inscripcion = Inscripcion.objects.select_related("ciclo_escolar").get(pk=_id_inscripcion(inscripcion))
    cuentas = {cuenta.mes: cuenta for cuenta in Mensualidad.objects.filter(inscripcion=inscripcion)}
    montos = {}
    for pago in PagoMensualidad.objects.filter(
        inscripcion=inscripcion, estado=PagoMensualidad.Estado.CONFIRMADO, reversion__isnull=True,
    ).iterator(chunk_size=200):
        montos.setdefault(pago.mensualidad_id, []).append(pago)
    filas = []
    for mes, nombre in MESES:
        cuenta = cuentas.get(mes)
        if cuenta is not None:
            filas.append(_resumen(cuenta, montos.get(cuenta.pk, ())))
        else:
            filas.append({
                "mensualidad": None, "mes": mes, "nombre_mes": nombre, "nombre": nombre,
                "importe": inscripcion.costo_mensualidad, "total_pagado": CERO,
                "saldo": inscripcion.costo_mensualidad, "estado_financiero": "PROGRAMADA", "habilitada": False,
            })
    return filas


def _cuenta_y_inscripcion(mensualidad):
    cuenta_id = _id_registro(mensualidad, "Selecciona una mensualidad válida.")
    try:
        inscripcion_id = Mensualidad.objects.filter(pk=cuenta_id).values_list("inscripcion_id", flat=True).first()
    except OperationalError as error:
        if connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ValidationError("Hay otra operación en curso. Reenvía la misma solicitud para comprobar el resultado.") from error
        raise
    if inscripcion_id is None:
        raise ValidationError("La mensualidad seleccionada no existe.")
    return cuenta_id, inscripcion_id


def _cuenta_actual(cuenta_id, inscripcion):
    cuenta = Mensualidad.objects.select_for_update().filter(pk=cuenta_id, inscripcion=inscripcion).first()
    if cuenta is None or not cuenta.habilitada or cuenta.suspension_retiro_id:
        raise ValidationError("Esta mensualidad no está habilitada para recibir pagos.")
    if (cuenta.ciclo_escolar_id, cuenta.importe_historico, cuenta.moneda) != (
        inscripcion.ciclo_escolar_id, inscripcion.costo_mensualidad, inscripcion.moneda,
    ):
        raise ValidationError("La mensualidad no coincide con la obligación histórica.")
    return cuenta


def _texto(texto, longitud, mensaje, *, obligatorio=False):
    if not isinstance(texto, str) or len(texto.strip()) > longitud or (obligatorio and not texto.strip()):
        raise ValidationError(mensaje)
    return texto.strip()


def _notificar(solicitud, *, resolucion=False):
    from .mensual_notifications import crear_notificaciones_resolucion, crear_notificaciones_solicitud
    callback = crear_notificaciones_resolucion if resolucion else crear_notificaciones_solicitud
    transaction.on_commit(lambda: callback(solicitud))


def _cerrar_inutilizables(cuenta, saldo, *, forzar=False):
    ahora = timezone.now()
    for solicitud in SolicitudParcialMensualidad.objects.select_for_update().filter(
        mensualidad=cuenta, estado__in=(SolicitudParcialMensualidad.Estado.PENDIENTE, SolicitudParcialMensualidad.Estado.APROBADA),
    ):
        caducada = solicitud.estado == solicitud.Estado.APROBADA and solicitud.vigente_hasta <= ahora
        if not (forzar or caducada or solicitud.saldo_original != saldo):
            continue
        estado = solicitud.Estado.CADUCADA if caducada else solicitud.Estado.INVALIDADA
        resultado = "La autorización alcanzó su fecha de caducidad." if caducada else "El saldo o la condición de la mensualidad cambió antes de utilizar la solicitud."
        models.QuerySet(model=SolicitudParcialMensualidad).filter(pk=solicitud.pk, estado=solicitud.estado).update(
            estado=estado, fecha_cierre=ahora, resultado_cierre=resultado,
        )
        solicitud.refresh_from_db()
        _notificar(solicitud, resolucion=True)


def solicitar_parcialidad(*, actor, mensualidad, monto, motivo, token_operacion, origen_pago="FAMILIA"):
    with transaction.atomic():
        _actor_actual(actor, puede_registrar_mensualidad)
    raise ValidationError("Solo se admiten pagos completos de mensualidades. No se crean parcialidades.")


def _solicitud_e_inscripcion(solicitud):
    solicitud_id = _id_registro(solicitud, "Selecciona una solicitud válida.")
    datos = SolicitudParcialMensualidad.objects.filter(pk=solicitud_id).values("mensualidad_id", "mensualidad__inscripcion_id").first()
    if datos is None:
        raise ValidationError("La solicitud seleccionada no existe.")
    return solicitud_id, datos["mensualidad_id"], datos["mensualidad__inscripcion_id"]


def _pendiente(solicitud_id, actor):
    solicitud = SolicitudParcialMensualidad.objects.select_for_update().get(pk=solicitud_id)
    if solicitud.solicitante_id == actor.pk:
        raise PermissionDenied("No puedes resolver tu propia solicitud.")
    if solicitud.estado != solicitud.Estado.PENDIENTE:
        raise ValidationError("La solicitud ya tiene una resolución y no puede resolverse de nuevo.")
    return solicitud


def aprobar_parcialidad(*, actor, solicitud, vigente_hasta, observaciones=""):
    with transaction.atomic():
        _actor_actual(actor, puede_autorizar_parcialidad)
    raise ValidationError("La política vigente no permite autorizar parcialidades de mensualidades.")


def rechazar_parcialidad(*, actor, solicitud, observaciones):
    observaciones = _texto(observaciones, 2000, "Indica el motivo del rechazo, con un máximo de 2000 caracteres.", obligatorio=True)
    solicitud_id, _, inscripcion_id = _solicitud_e_inscripcion(solicitud)
    with _transaccion(inscripcion_id):
        actor = _actor_actual(actor, puede_autorizar_parcialidad)
        Inscripcion.objects.select_for_update().get(pk=inscripcion_id)
        actual = _pendiente(solicitud_id, actor)
        ahora = timezone.now()
        cantidad = models.QuerySet(model=SolicitudParcialMensualidad).filter(pk=actual.pk, estado="PENDIENTE").update(
            estado=actual.Estado.RECHAZADA, resuelto_por_id=actor.pk,
            fecha_resolucion=ahora, fecha_cierre=ahora, observaciones_resolucion=observaciones,
        )
        if cantidad != 1:
            raise ValidationError("La solicitud cambió durante la resolución.")
        actual.refresh_from_db()
        _notificar(actual, resolucion=True)
        return actual


def _pago_repetido(pago, *, actor, cuenta_id, importe, autorizacion_id, observaciones, origen_pago, mora, aportes, identificacion=""):
    if pago.recibido_por_id != actor.pk:
        raise PermissionDenied
    if (pago.mensualidad_id, pago.monto_principal, pago.autorizacion_id, pago.observaciones, pago.origen_pago, pago.monto_mora) != (cuenta_id, importe, autorizacion_id, observaciones, origen_pago, mora):
        raise ValidationError("Esta operación ya fue utilizada con datos distintos.")
    if pago.aporte_familia is not None and (pago.aporte_familia, pago.aporte_tercero) != aportes:
        raise ValidationError("El desglose del reintento no coincide con el pago original.")
    if identificacion and identificacion != pago.tercero_financiador:
        raise ValidationError("El financiador del reintento no coincide con el pago original.")
    return pago, False


def confirmar_pago_mensualidad(*, actor, mensualidad, monto, token_operacion, confirmado, autorizacion=None, observaciones="", origen_pago="FAMILIA", monto_mora="0.00", confirmar_mora=False, aporte_familia=None, aporte_tercero=None, tercero_financiador=""):
    if confirmado is not True:
        raise ValidationError("Confirma que recibiste el efectivo antes de registrar el cobro.")
    def importe_o_cero(valor):
        if not isinstance(valor,(bool,float)) and valor in (0,"0","0.00"):
            return CERO
        return importe_validado(valor)
    importe = importe_o_cero(monto)
    mora = importe_o_cero(monto_mora)
    if importe+mora <= CERO:
        raise ValidationError("Confirma un importe real de efectivo mayor que cero.")
    from .beca_services import aportes_pago
    identificacion = _texto(tercero_financiador, 180, "La identificación del tercero admite hasta 180 caracteres.")
    aportes = aportes_pago(origen_pago, importe+mora, aporte_familia, aporte_tercero)
    token = _token_validado(token_operacion)
    observaciones = _texto(observaciones, 1000, "Las observaciones admiten hasta 1000 caracteres.")
    autorizacion_id = None if autorizacion is None else _id_registro(autorizacion, "Selecciona una autorización válida.")
    cuenta_id, inscripcion_id = _cuenta_y_inscripcion(mensualidad)
    with _transaccion(inscripcion_id):
        actor = _actor_actual(actor, puede_registrar_mensualidad)
        inscripcion = _inscripcion_formalizada(inscripcion_id)
        anterior = PagoMensualidad.objects.filter(token_operacion=token).first()
        if anterior is not None:
            return _pago_repetido(anterior, actor=actor, cuenta_id=cuenta_id, importe=importe, autorizacion_id=autorizacion_id, observaciones=observaciones, origen_pago=origen_pago, mora=mora, aportes=aportes, identificacion=identificacion)
        cuenta = _cuenta_actual(cuenta_id, inscripcion)
        _comprobar_correccion_academica(inscripcion)
        from .beca_services import fuente_cobro
        tercero = fuente_cobro(cuenta, origen_pago, importe, identificacion)
        resumen = resumen_mensualidad(cuenta)
        saldo = resumen["saldo"]
        if importe != saldo or autorizacion_id is not None:
            raise ValidationError("Debes liquidar el saldo principal completo. Las autorizaciones antiguas no permiten nuevos abonos.")
        if resumen["elegible"] and confirmar_mora is not True:
            raise ValidationError("Revisa y confirma el cargo único de mora antes de liquidar esta cuota.")
        disponible = resumen["mora_pendiente"] + resumen["mora_estimada"]
        if mora != disponible:
            raise ValidationError("Debes liquidar toda la mora exigible junto con el saldo principal.")
        fecha = timezone.now()
        from .caja_services import jornada_para_cobro, registrar_movimiento_cobro

        jornada = jornada_para_cobro(actor=actor, fecha=fecha)
        cargo = resumen["cargo"]
        if resumen["elegible"]:
            from .mora_services import materializar_mora
            cargo = materializar_mora(actor=actor,cuenta=cuenta,confirmado=confirmar_mora)
        pago = PagoMensualidad.objects.create(
            mensualidad=cuenta, inscripcion=inscripcion, tarifa_id=inscripcion.tarifa_id,
            autorizacion=None, monto=importe+mora, recibido_por=actor,
            monto_mora=mora, cargo_mora=cargo if mora else None,
            aporte_familia=aportes[0], aporte_tercero=aportes[1],
            origen_pago=origen_pago, tercero_financiador=tercero,
            token_operacion=token, observaciones=observaciones, fecha_confirmacion=fecha,
            importe_mensualidad=resumen["importe"], total_abonado_anterior=resumen["total_pagado"],
            saldo_restante=saldo - importe, moneda=cuenta.moneda,
        )
        registrar_movimiento_cobro(pago=pago, jornada=jornada)
    return pago, True
