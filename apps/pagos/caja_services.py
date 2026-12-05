"""Mutex institucional y ciclo de apertura, conteo y cierre de la caja compartida."""

from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, models, transaction
from django.db.models import F, Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .caja_models import (
    ArqueoCaja, CajaInstitucional, DetalleDenominacionArqueo, JornadaCaja,
    MovimientoCaja, _registro_desglose,
)
from .caja_control_models import AutorizacionFondoCaja, SolicitudCierreCaja
from .denominaciones import DENOMINACIONES, catalogo_registrado_por_campos, normalizar_desglose, total_desglose
from .caja_policy import es_direccion_caja, puede_abrir_caja, puede_cerrar_caja, puede_arqueo, puede_consultar_caja, puede_aprobar_cierre
from .mensual_models import PagoMensualidad
from .models import PagoInscripcion
from .evento_models import PagoEvento
from .evento_policy import cobrar as puede_cobrar_evento
from .policy import puede_registrar_cobro, puede_registrar_mensualidad
from .services import CENTAVO, CERO, _token_validado


MONTOS_RESUMEN = (
    "fondo_inicial", "ingresos_inscripcion", "ingresos_mensualidad", "ingresos_evento", "ingresos_brutos",
    "retiros_deposito", "retiros_proveedor", "retiros_total", "importe_reversiones", "neto_academico", "por_conciliar", "efectivo_esperado",
)


def _importe_no_negativo(valor):
    """Fondo y conteo aceptan cero; nunca floats ni fracciones de centavo."""
    if isinstance(valor, (bool, float)) or not isinstance(valor, (Decimal, str, int)):
        raise ValidationError("Indica un importe válido con dos decimales.")
    try:
        importe = Decimal(valor)
        if not importe.is_finite() or importe < CERO or importe > Decimal("999999999999.99"):
            raise ValidationError("El importe debe ser no negativo y estar dentro del límite permitido.")
        resultado = importe.quantize(CENTAVO)
        if importe != resultado:
            raise ValidationError("El importe admite como máximo dos decimales.")
        return resultado
    except (InvalidOperation, ValueError, TypeError) as error:
        raise ValidationError("Indica un importe válido con dos decimales.") from error


def _texto(valor, *, obligatorio=False):
    if not isinstance(valor, str) or len(valor.strip()) > 2000 or (obligatorio and not valor.strip()):
        raise ValidationError("Indica la justificación requerida, con un máximo de 2000 caracteres.")
    return valor.strip()


def _id_jornada(jornada):
    identificador = getattr(jornada, "pk", jornada)
    if isinstance(identificador, bool) or not isinstance(identificador, int) or identificador <= 0:
        raise ValidationError("Selecciona una jornada de caja válida.")
    return identificador


def bloquear_caja_institucional():
    """Primer bloqueo de todas las operaciones financieras; no crea la caja.

    SQLite necesita una escritura antes de leer saldos; en motores con bloqueo
    por fila se bloquea el singleton. Nunca llama al bloqueo de inscripciones.
    """
    if not connection.in_atomic_block:
        raise ValidationError("El control de caja requiere una transacción.")
    if connection.vendor == "sqlite":
        models.QuerySet(model=CajaInstitucional).filter(pk=1).update(activa=F("activa"))
        caja = CajaInstitucional.objects.filter(pk=1).first()
    else:
        caja = CajaInstitucional.objects.select_for_update().filter(pk=1).first()
    if caja is None:
        raise ValidationError("La Caja General requiere su configuración inicial antes de operar.")
    return caja


@contextmanager
def _transaccion_caja():
    try:
        with transaction.atomic():
            caja = bloquear_caja_institucional()
            yield caja
    except OperationalError as error:
        if connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ValidationError("Hay otra operación de caja en curso. Espera unos segundos y reenvía la misma solicitud.") from error
        raise
    except IntegrityError as error:
        raise ValidationError("La operación de caja no pudo confirmarse. Actualiza la pantalla y reenvía la misma solicitud.") from error


def _actor_actual(actor, permiso):
    actual = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
    if actual is None or not permiso(actual):
        raise PermissionDenied
    return actual


def _jornada_bloqueada(jornada):
    actual = JornadaCaja.objects.select_for_update().filter(pk=_id_jornada(jornada), caja_id=1).first()
    if actual is None:
        raise ValidationError("La jornada seleccionada no existe.")
    return actual


def fondo_apertura_propuesto():
    ultima = JornadaCaja.objects.filter(caja_id=1, estado=JornadaCaja.Estado.CERRADA).select_related("arqueo_cierre").order_by("-fecha_cierre", "-pk").first()
    return ultima, ultima.arqueo_cierre.total_contado if ultima else None


def abrir_caja(*, actor, fondo_inicial, token_operacion, confirmado, motivo_excepcional="", confirmar_excepcional=False, autorizacion_fondo=None):
    if confirmado is not True:
        raise ValidationError("Confirma la apertura de la Caja General.")
    fondo = _importe_no_negativo(fondo_inicial)
    token = _token_validado(token_operacion)
    motivo = _texto(motivo_excepcional)
    if not isinstance(confirmar_excepcional, bool):
        raise ValidationError("La confirmación de apertura excepcional no es válida.")
    with _transaccion_caja() as caja:
        actor = _actor_actual(actor, puede_abrir_caja)
        anterior = JornadaCaja.objects.filter(token_operacion=token).first()
        if anterior is not None:
            if anterior.abierta_por_id != actor.pk:
                raise PermissionDenied
            if (anterior.fondo_inicial, anterior.motivo_excepcional, anterior.confirmar_excepcional) != (fondo, motivo, confirmar_excepcional):
                raise ValidationError("Esta operación de apertura ya se utilizó con datos distintos.")
            return anterior, False
        if not caja.activa:
            raise ValidationError("La Caja General no está activa para abrir una jornada.")
        if JornadaCaja.objects.filter(caja=caja, estado__in=("ABIERTA", "EN_ARQUEO")).exists():
            raise ValidationError("Ya existe una jornada abierta o en arqueo; debe cerrarse antes de abrir otra.")
        cerrada, propuesto = fondo_apertura_propuesto()
        autorizacion = None
        if propuesto is not None and fondo != propuesto:
            autorizacion = AutorizacionFondoCaja.objects.select_for_update().filter(identificador=autorizacion_fondo, jornada_anterior=cerrada, fondo_autorizado=fondo, jornada_apertura__isnull=True).first()
            if autorizacion is None:
                raise ValidationError("El fondo difiere del último conteo cerrado. Solicita una excepción autorizada antes de abrir.")
        elif autorizacion_fondo:
            raise ValidationError("No se requiere una excepción para el fondo propuesto.")
        fecha = timezone.now()
        dia = timezone.localtime(fecha).date()
        ultima = JornadaCaja.objects.filter(caja=caja, fecha_operativa=dia).aggregate(ultima=Max("secuencia"))["ultima"] or 0
        secuencia = ultima + 1
        if secuencia > 1:
            if confirmar_excepcional is not True or not motivo:
                raise ValidationError("Confirma y justifica expresamente la apertura excepcional en esta fecha.")
        elif motivo or confirmar_excepcional:
            raise ValidationError("La primera apertura del día no requiere una excepción.")
        jornada = JornadaCaja.objects.create(
            caja=caja, fecha_operativa=dia, secuencia=secuencia,
            fondo_inicial=fondo, abierta_por=actor, fecha_apertura=fecha,
            token_operacion=token, confirmar_excepcional=confirmar_excepcional,
            motivo_excepcional=motivo, autorizado_por=actor if secuencia > 1 else None,
        )
        if autorizacion:
            models.QuerySet(model=AutorizacionFondoCaja).filter(pk=autorizacion.pk, jornada_apertura__isnull=True).update(jornada_apertura=jornada)
        return jornada, True


def jornada_para_cobro(*, actor, fecha):
    caja = bloquear_caja_institucional()
    if not caja.activa:
        raise ValidationError("La Caja General no está activa para recibir efectivo.")
    actor = _actor_actual(actor, lambda usuario: puede_registrar_cobro(usuario) or puede_registrar_mensualidad(usuario) or puede_cobrar_evento(usuario))
    if not isinstance(fecha, datetime) or timezone.is_naive(fecha):
        raise ValidationError("La fecha del cobro debe proceder del servidor.")
    dia = timezone.localtime(fecha).date()
    if dia != timezone.localdate():
        raise ValidationError("El cobro debe registrarse en la fecha local actual.")
    jornada = JornadaCaja.objects.select_for_update().filter(caja=caja, estado=JornadaCaja.Estado.ABIERTA).first()
    if jornada is None:
        raise ValidationError("Abre la Caja General antes de registrar efectivo; una jornada en arqueo no admite cobros.")
    if jornada.fecha_operativa != dia:
        raise ValidationError("La jornada pertenece a otra fecha. Debe cerrarse antes de recibir efectivo del día actual.")
    from .custodia_services import verificar_disponibilidad_operativa

    verificar_disponibilidad_operativa(jornada, actor, cobro=True)
    return jornada


def registrar_movimiento_cobro(*, pago, jornada):
    if not connection.in_atomic_block:
        raise ValidationError("La entrada de caja debe confirmarse junto al pago.")
    bloquear_caja_institucional()
    if isinstance(pago, PagoInscripcion):
        original = PagoInscripcion.objects.filter(pk=pago.pk).first()
        campos = {"pago_inscripcion_id": pago.pk}
    elif isinstance(pago, PagoMensualidad):
        original = PagoMensualidad.objects.filter(pk=pago.pk).first()
        campos = {"pago_mensualidad_id": pago.pk}
    elif isinstance(pago, PagoEvento):
        original = PagoEvento.objects.filter(pk=pago.pk).first()
        campos = {"pago_evento_id": pago.pk}
    else:
        raise ValidationError("La entrada de caja requiere un cobro confirmado real.")
    if original is None:
        raise ValidationError("El cobro original no se ha confirmado en la transacción.")
    anterior = MovimientoCaja.objects.filter(**campos).first()
    if anterior is not None:
        if (anterior.jornada_id, anterior.monto, anterior.recibido_por_id) != (_id_jornada(jornada), original.monto, original.recibido_por_id):
            raise ValidationError("El cobro ya pertenece a otra entrada histórica de caja.")
        return anterior, False
    permiso_cobro = puede_registrar_cobro if isinstance(original, PagoInscripcion) else (puede_cobrar_evento if isinstance(original, PagoEvento) else puede_registrar_mensualidad)
    actor = _actor_actual(original.recibido_por, permiso_cobro)
    actual = jornada_para_cobro(actor=actor, fecha=original.fecha_confirmacion)
    if actual.pk != _id_jornada(jornada):
        raise ValidationError("La jornada de caja cambió durante el cobro.")
    movimiento = MovimientoCaja.objects.create(
        jornada=actual, **campos, monto=original.monto, moneda=original.moneda,
        fecha=original.fecha_confirmacion, recibido_por_id=original.recibido_por_id,
    )
    return movimiento, True


def jornadas_visibles(actor):
    if not puede_consultar_caja(actor):
        raise PermissionDenied
    return JornadaCaja.objects.select_related("abierta_por", "cerrada_por", "arqueo_cierre__contado_por")


def _movimientos_completos():
    return MovimientoCaja.objects.select_related(
        "jornada", "recibido_por", "pago_inscripcion__reversion", "pago_mensualidad__reversion",
        "pago_mensualidad__mensualidad", "pago_evento__reversion",
    )


def movimientos_visibles(actor, jornada=None):
    if not puede_consultar_caja(actor):
        raise PermissionDenied
    registros = _movimientos_completos()
    if jornada is not None:
        registros = registros.filter(jornada_id=_id_jornada(jornada))
    if es_direccion_caja(actor):
        return registros
    return registros.filter(recibido_por_id=actor.pk, jornada__fecha_operativa=timezone.localdate())


def _nombre(usuario):
    return usuario.get_full_name().strip() or usuario.get_username()


def _resumen_actual(jornada, movimientos):
    importes = {campo: CERO for campo in MONTOS_RESUMEN}
    importes["fondo_inicial"] = jornada.fondo_inicial
    desglose = {}
    filas = []
    posteriores = []
    ultima_operacion = None
    reversiones_al_cierre = {
        fila.get("referencia_reversion")
        for fila in jornada.resumen_cierre.get("movimientos", ())
        if fila.get("referencia_reversion")
    }
    for movimiento in movimientos:
        if ultima_operacion is None or movimiento.fecha > ultima_operacion:
            ultima_operacion = movimiento.fecha
        if movimiento.tipo_retiro:
            campo_retiro = "retiros_deposito" if movimiento.tipo_retiro == "DEPOSITO" else "retiros_proveedor"
            importes[campo_retiro] += movimiento.monto
            filas.append({"identificador": str(movimiento.identificador), "referencia": movimiento.referencia,
                         "tipo_pago": movimiento.tipo_retiro, "monto": movimiento.monto, "fecha": movimiento.fecha.isoformat(),
                         "recibido_por_id": movimiento.recibido_por_id, "recibido_por": _nombre(movimiento.recibido_por),
                         "referencia_pago": movimiento.referencia_retiro, "importe_revertido": CERO,
                         "referencia_reversion": ""})
            continue
        pago = movimiento.pago_original
        reversion = getattr(pago, "reversion", None)
        monto_revertido = reversion.monto if reversion is not None else CERO
        campo = "ingresos_inscripcion" if movimiento.pago_inscripcion_id else ("ingresos_evento" if movimiento.pago_evento_id else "ingresos_mensualidad")
        importes[campo] += movimiento.monto
        importes["importe_reversiones"] += monto_revertido
        receptor = desglose.setdefault(movimiento.recibido_por_id, {
            "user_id": movimiento.recibido_por_id, "nombre": _nombre(movimiento.recibido_por),
            "ingresos_inscripcion": CERO, "ingresos_mensualidad": CERO, "ingresos_evento": CERO,
            "total": CERO, "reversiones": CERO, "neto_academico": CERO, "cantidad": 0,
        })
        receptor["cantidad"] += 1
        receptor[campo] += movimiento.monto
        receptor["total"] += movimiento.monto
        receptor["reversiones"] += monto_revertido
        receptor["neto_academico"] += movimiento.monto - monto_revertido
        fila = {
            "identificador": str(movimiento.identificador), "referencia": movimiento.referencia,
            "referencia_pago": pago.referencia, "tipo_pago": movimiento.tipo_pago,
            "monto": movimiento.monto, "fecha": movimiento.fecha.isoformat(),
            "recibido_por_id": movimiento.recibido_por_id, "recibido_por": receptor["nombre"],
            "importe_revertido": monto_revertido,
            "referencia_reversion": reversion.referencia if reversion is not None else "",
        }
        filas.append(fila)
        # La evidencia congelada determina qué ocurrió después del cierre,
        # incluso si el reloj registra dos operaciones con idéntica precisión.
        if reversion is not None and jornada.fecha_cierre is not None and reversion.referencia not in reversiones_al_cierre:
            posteriores.append({
                "referencia_pago": pago.referencia, "referencia_reversion": reversion.referencia,
                "monto": reversion.monto, "fecha": reversion.fecha_confirmacion.isoformat(),
                "recibido_por_id": movimiento.recibido_por_id,
            })
    importes["ingresos_brutos"] = importes["ingresos_inscripcion"] + importes["ingresos_mensualidad"] + importes["ingresos_evento"]
    importes["retiros_total"] = importes["retiros_deposito"] + importes["retiros_proveedor"]
    importes["neto_academico"] = importes["ingresos_brutos"] - importes["importe_reversiones"]
    importes["por_conciliar"] = importes["importe_reversiones"]
    importes["efectivo_esperado"] = importes["fondo_inicial"] + importes["ingresos_brutos"] - importes["retiros_total"]
    return {
        **{campo: importe.quantize(CENTAVO) for campo, importe in importes.items()},
        "movimientos_count": len(filas), "movimientos": filas, "ultima_operacion": ultima_operacion,
        "desglose_cajeros": list(desglose.values()), "incidencias_posteriores": posteriores,
        "total_reversiones_posteriores": sum((fila["monto"] for fila in posteriores), CERO),
    }


def _serializar(valor):
    if isinstance(valor, Decimal):
        return format(valor, ".2f")
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, dict):
        return {clave: _serializar(elemento) for clave, elemento in valor.items()}
    if isinstance(valor, (tuple, list)):
        return [_serializar(elemento) for elemento in valor]
    return valor


def _fechas_publicas(valor):
    """Las plantillas reciben fechas localizables, sin alterar el JSON guardado."""
    if isinstance(valor, list):
        return [_fechas_publicas(elemento) for elemento in valor]
    if isinstance(valor, dict):
        return {
            clave: (parse_datetime(elemento) or elemento)
            if clave in ("fecha", "fecha_cierre", "ultima_operacion") and isinstance(elemento, str)
            else _fechas_publicas(elemento)
            for clave, elemento in valor.items()
        }
    return valor


def _snapshot_visible(snapshot, actor):
    if not snapshot or not es_direccion_caja(actor):
        return {}
    visible = dict(snapshot)
    direccion = True
    visible["es_direccion"] = True
    for clave in MONTOS_RESUMEN:
        visible[clave] = Decimal(visible.get(clave, "0.00"))
    visible["desglose_cajeros"] = [
        {clave: Decimal(valor) if clave in ("ingresos_inscripcion", "ingresos_mensualidad", "ingresos_evento", "total", "reversiones", "neto_academico") else valor for clave, valor in fila.items()}
        for fila in snapshot.get("desglose_cajeros", ())
        if direccion or fila["user_id"] == actor.pk
    ]
    visible["movimientos"] = [
        {**fila, "monto": Decimal(fila["monto"]), "importe_revertido": Decimal(fila["importe_revertido"])}
        for fila in snapshot.get("movimientos", ())
        if direccion or fila["recibido_por_id"] == actor.pk
    ]
    # También se filtran incidencias históricas: sus referencias revelan la
    # actividad de otros cajeros aunque no incluyan identidades estudiantiles.
    visible["incidencias_posteriores"] = [
        {**fila, "monto": Decimal(fila["monto"])}
        for fila in snapshot.get("incidencias_posteriores", ())
        if direccion or fila["recibido_por_id"] == actor.pk
    ]
    if "total_reversiones_posteriores" in visible:
        visible["total_reversiones_posteriores"] = Decimal(visible["total_reversiones_posteriores"])
    if "arqueo" in visible:
        visible["arqueo"] = {
            clave: Decimal(valor) if clave in ("total_contado", "efectivo_esperado", "diferencia") else valor
            for clave, valor in visible["arqueo"].items()
        }
    return _fechas_publicas(visible)


def _resumen_visible(actor, jornada, movimientos, ultimo_arqueo, *, supervision=False):
    resumen = _resumen_actual(jornada, movimientos)
    resumen["hay_incidencias_reversion"] = resumen["por_conciliar"] != CERO
    direccion = es_direccion_caja(actor) or (supervision and puede_aprobar_cierre(actor))
    if not direccion:
        propios = [movimiento for movimiento in movimientos
                   if jornada.fecha_operativa == timezone.localdate() and movimiento.recibido_por_id == actor.pk]
        ingresos_propios = _resumen_actual(jornada, propios)
        for clave in ("ingresos_inscripcion", "ingresos_mensualidad", "ingresos_evento", "ingresos_brutos",
                      "importe_reversiones", "neto_academico", "por_conciliar", "movimientos_count", "movimientos",
                      "desglose_cajeros", "incidencias_posteriores", "total_reversiones_posteriores", "ultima_operacion"):
            resumen[clave] = ingresos_propios[clave]
        resumen["mis_ingresos_dia"] = ingresos_propios["ingresos_brutos"]
    return {
        **_fechas_publicas(resumen), "jornada": jornada, "es_direccion": direccion,
        "ultimo_arqueo": ultimo_arqueo,
        "snapshot_cierre": _snapshot_visible(jornada.resumen_cierre, actor) if not supervision else {},
    }


def resumen_jornada(*, actor, jornada, supervision=False):
    if not puede_consultar_caja(actor):
        raise PermissionDenied
    actual = jornadas_visibles(actor).filter(pk=_id_jornada(jornada)).first()
    if actual is None:
        raise ValidationError("La jornada seleccionada no existe.")
    movimientos = list(_movimientos_completos().filter(jornada=actual).order_by("fecha", "pk"))
    ultimo = ArqueoCaja.objects.select_related("contado_por").prefetch_related("denominaciones").filter(jornada=actual).order_by("-version").first()
    return _resumen_visible(actor, actual, movimientos, ultimo, supervision=supervision)


def iniciar_arqueo_cierre(*, actor, jornada, confirmado):
    """POST previo al conteo humano: detiene cobros sin mantener un bloqueo abierto."""
    if confirmado is not True:
        raise ValidationError("Confirma el inicio del arqueo final; se detendrán los cobros.")
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_arqueo)
        actual = _jornada_bloqueada(jornada)
        if actual.estado == actual.Estado.CERRADA:
            raise ValidationError("La jornada ya está cerrada.")
        from .custodia_services import verificar_disponibilidad_operativa
        verificar_disponibilidad_operativa(actual, actor)
        if actual.estado == actual.Estado.ABIERTA:
            models.QuerySet(model=JornadaCaja).filter(pk=actual.pk, estado="ABIERTA").update(estado="EN_ARQUEO")
            actual.refresh_from_db()
        return actual


def registrar_arqueo(*, actor, jornada, desglose, token_operacion, observaciones="", confirmado, corte_revisado=None):
    if confirmado is not True:
        raise ValidationError("Confirma el conteo físico realizado en la Caja General.")
    token = _token_validado(token_operacion)
    observaciones = _texto(observaciones)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_arqueo)
        actual = _jornada_bloqueada(jornada)
        anterior = ArqueoCaja.objects.filter(token_operacion=token).first()
        if anterior is not None:
            if anterior.contado_por_id != actor.pk:
                raise PermissionDenied
            registrado = anterior.validar_desglose(exigir=True)
            catalogo = catalogo_registrado_por_campos(registrado)
            cantidades = normalizar_desglose(desglose, catalogo=catalogo)
            contado = _importe_no_negativo(total_desglose(cantidades, catalogo=catalogo))
            if ((anterior.jornada_id, anterior.total_contado, anterior.observaciones) != (actual.pk, contado, observaciones)
                    or registrado != cantidades):
                raise ValidationError("La operación de conteo ya se utilizó con datos distintos.")
            return anterior, False
        cantidades = normalizar_desglose(desglose)
        contado = _importe_no_negativo(total_desglose(cantidades))
        if actual.estado not in (actual.Estado.ABIERTA, actual.Estado.EN_ARQUEO):
            raise ValidationError("La jornada ya está cerrada y no admite nuevos conteos.")
        if SolicitudCierreCaja.objects.filter(jornada=actual, estado="PENDIENTE").exists():
            raise ValidationError("El cierre está pendiente de supervisión. Cancela la solicitud antes de recontar.")
        from .custodia_services import verificar_disponibilidad_operativa

        verificar_disponibilidad_operativa(actual, actor)
        if corte_revisado is not None:
            from .custodia_services import _corte_actual
            if corte_revisado != _corte_actual(actual)[1]:
                raise ValidationError("El corte cambió. Actualiza el formulario y realiza un nuevo recuento.")
        resumen = _resumen_actual(actual, _movimientos_completos().filter(jornada=actual))
        diferencia = contado - resumen["efectivo_esperado"]
        if diferencia != CERO and not observaciones:
            raise ValidationError("Justifica la diferencia entre el efectivo contado y el esperado.")
        version = (ArqueoCaja.objects.filter(jornada=actual).aggregate(ultima=Max("version"))["ultima"] or 0) + 1
        with _registro_desglose(cantidades):
            arqueo = ArqueoCaja.objects.create(
                jornada=actual, version=version, token_operacion=token, contado_por=actor,
                total_contado=contado, fondo_inicial=resumen["fondo_inicial"],
                ingresos_brutos=resumen["ingresos_brutos"], retiros_total=resumen["retiros_total"], importe_reversiones=resumen["importe_reversiones"],
                neto_academico=resumen["neto_academico"], por_conciliar=resumen["por_conciliar"],
                efectivo_esperado=resumen["efectivo_esperado"], diferencia=diferencia,
                observaciones=observaciones, fecha=timezone.now(),
            )
            for denominacion in DENOMINACIONES:
                DetalleDenominacionArqueo.objects.create(
                    arqueo=arqueo, tipo=denominacion.tipo, denominacion=denominacion.valor,
                    cantidad=cantidades[denominacion.campo],
                )
        if actual.estado == actual.Estado.ABIERTA:
            cantidad = models.QuerySet(model=JornadaCaja).filter(pk=actual.pk, estado="ABIERTA").update(estado=actual.Estado.EN_ARQUEO)
            if cantidad != 1:
                raise ValidationError("La jornada cambió durante el conteo.")
        return arqueo, True


def solicitar_cierre_caja(*, actor, jornada, confirmado, confirmar_incidencias=False, observaciones="", motivo_fuera_fecha="", arqueo_revisado=None, token_operacion):
    if confirmado is not True or not isinstance(confirmar_incidencias, bool):
        raise ValidationError("Confirma la solicitud de cierre para supervisión.")
    token = _token_validado(token_operacion)
    revision = _token_validado(arqueo_revisado)
    observaciones = _texto(observaciones)
    motivo_fuera_fecha = _texto(motivo_fuera_fecha)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_cerrar_caja)
        actual = _jornada_bloqueada(jornada)
        anterior = SolicitudCierreCaja.objects.filter(token_operacion=token).first()
        if anterior:
            if anterior.solicitado_por_id != actor.pk or anterior.jornada_id != actual.pk or anterior.arqueo.identificador != revision:
                raise ValidationError("El token de cierre corresponde a otra operación.")
            return anterior, False
        if actual.estado != actual.Estado.EN_ARQUEO:
            raise ValidationError("Realiza primero el arqueo final.")
        ultimo = ArqueoCaja.objects.filter(jornada=actual).order_by("-version").first()
        if ultimo is None or ultimo.identificador != revision:
            raise ValidationError("Revisa el último arqueo antes de solicitar el cierre.")
        if SolicitudCierreCaja.objects.filter(jornada=actual, estado="PENDIENTE").exists():
            raise ValidationError("Ya hay una solicitud de cierre pendiente.")
        resumen = _resumen_actual(actual, _movimientos_completos().filter(jornada=actual))
        if any(getattr(ultimo, campo) != resumen[campo] for campo in (
                "fondo_inicial", "ingresos_brutos", "retiros_total", "importe_reversiones",
                "neto_academico", "por_conciliar", "efectivo_esperado")):
            raise ValidationError("El efectivo cambió; realiza otro arqueo.")
        if (ultimo.diferencia or resumen["por_conciliar"]) and (not confirmar_incidencias or not observaciones):
            raise ValidationError("Confirma y justifica las incidencias antes de solicitar el cierre.")
        if actual.fecha_operativa != timezone.localdate() and not motivo_fuera_fecha:
            raise ValidationError("Justifica el cierre fuera de fecha.")
        from .custodia_services import _corte_actual
        return SolicitudCierreCaja.objects.create(
            token_operacion=token, jornada=actual, arqueo=ultimo, solicitado_por=actor,
            confirmar_incidencias=confirmar_incidencias, observaciones=observaciones,
            motivo_fuera_fecha=motivo_fuera_fecha,
            resumen_revisado=_serializar({campo: resumen[campo] for campo in MONTOS_RESUMEN}),
            corte_huella=_corte_actual(actual)[1],
        ), True


def registrar_arqueo_y_solicitar_cierre(*, actor, jornada, desglose, token_operacion,
                                       observaciones="", motivo_fuera_fecha="", corte_revisado):
    """Un solo envío conserva el mutex y revierte el conteo si falla la solicitud."""
    with _transaccion_caja():
        arqueo, _ = registrar_arqueo(
            actor=actor, jornada=jornada, desglose=desglose,
            token_operacion=token_operacion, observaciones=observaciones,
            confirmado=True, corte_revisado=corte_revisado,
        )
        solicitud, _ = solicitar_cierre_caja(
            actor=actor, jornada=jornada, confirmado=True,
            confirmar_incidencias=bool(arqueo.diferencia or arqueo.por_conciliar),
            observaciones=observaciones, motivo_fuera_fecha=motivo_fuera_fecha,
            arqueo_revisado=arqueo.identificador, token_operacion=token_operacion,
        )
        return arqueo, solicitud


def cancelar_procedimiento_cierre(*, actor, jornada, motivo, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma la cancelación del cierre.")
    motivo = _texto(motivo, obligatorio=True)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_cerrar_caja)
        actual = _jornada_bloqueada(jornada)
        if actual.estado != actual.Estado.EN_ARQUEO:
            raise ValidationError("Solo se puede cancelar un cierre en arqueo.")
        pendiente = SolicitudCierreCaja.objects.select_for_update().filter(jornada=actual, estado="PENDIENTE").first()
        if pendiente:
            if pendiente.solicitado_por_id != actor.pk:
                raise PermissionDenied
            models.QuerySet(model=SolicitudCierreCaja).filter(pk=pendiente.pk, estado="PENDIENTE").update(
                estado="CANCELADA", decidido_por=actor, fecha_decision=timezone.now(), motivo_decision=motivo,
            )
        models.QuerySet(model=JornadaCaja).filter(pk=actual.pk, estado="EN_ARQUEO").update(estado="ABIERTA")
        return actual


def rechazar_cierre_caja(*, actor, solicitud, motivo, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma el rechazo de la solicitud.")
    motivo = _texto(motivo, obligatorio=True)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_aprobar_cierre)
        actual = SolicitudCierreCaja.objects.select_for_update().filter(identificador=solicitud).first()
        if actual is None or actual.estado != "PENDIENTE":
            raise ValidationError("La solicitud ya no está pendiente.")
        if actual.solicitado_por_id == actor.pk or actual.arqueo.contado_por_id == actor.pk:
            raise PermissionDenied("El cajero no puede supervisar su propio cierre.")
        models.QuerySet(model=SolicitudCierreCaja).filter(pk=actual.pk, estado="PENDIENTE").update(
            estado="RECHAZADA", decidido_por=actor, fecha_decision=timezone.now(), motivo_decision=motivo,
        )
        return actual


def cerrar_caja(*, actor, jornada, confirmado, confirmar_incidencias=False, observaciones="", motivo_fuera_fecha="", arqueo_revisado=None, solicitud=None, motivo_aprobacion_fuera_fecha=""):
    if confirmado is not True or not isinstance(confirmar_incidencias, bool):
        raise ValidationError("Confirma expresamente el cierre de la Caja General.")
    observaciones = _texto(observaciones)
    motivo_fuera_fecha = _texto(motivo_fuera_fecha)
    motivo_aprobacion_fuera_fecha = _texto(motivo_aprobacion_fuera_fecha)
    if len(motivo_aprobacion_fuera_fecha) > 2000:
        raise ValidationError("La justificacion supera los 2000 caracteres.")
    revision = None if arqueo_revisado is None else _token_validado(arqueo_revisado)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_aprobar_cierre)
        actual = _jornada_bloqueada(jornada)
        if actual.estado == actual.Estado.CERRADA:
            if actual.cerrada_por_id != actor.pk:
                raise PermissionDenied("Esta jornada ya fue cerrada por otra persona.")
            if revision is not None and actual.arqueo_cierre.identificador != revision:
                raise ValidationError("El arqueo indicado no es el utilizado en este cierre.")
            return actual
        peticion = SolicitudCierreCaja.objects.select_for_update().filter(identificador=solicitud, jornada=actual, estado="PENDIENTE").select_related("arqueo", "solicitado_por").first()
        if peticion is None:
            raise ValidationError("El cierre requiere una solicitud pendiente revisada por un supervisor.")
        if peticion.solicitado_por_id == actor.pk or peticion.arqueo.contado_por_id == actor.pk:
            raise PermissionDenied("El cajero no puede aprobar su propio cierre.")
        if (peticion.confirmar_incidencias, peticion.observaciones, peticion.motivo_fuera_fecha) != (confirmar_incidencias, observaciones, motivo_fuera_fecha):
            raise ValidationError("La aprobación no coincide con la solicitud revisada.")
        from .custodia_services import verificar_disponibilidad_operativa

        verificar_disponibilidad_operativa(actual, actor)
        if actual.estado != actual.Estado.EN_ARQUEO:
            raise ValidationError("Registra primero el conteo físico antes de confirmar el cierre.")
        ultimo = ArqueoCaja.objects.select_for_update().prefetch_related("denominaciones").filter(jornada=actual).order_by("-version").first()
        if ultimo is None:
            raise ValidationError("La jornada no tiene un conteo físico para revisar.")
        if revision is None or ultimo.identificador != revision or peticion.arqueo_id != ultimo.pk:
            raise ValidationError("Revisa y confirma la última versión del arqueo antes de cerrar.")
        ultimo.validar_desglose()
        movimientos = list(_movimientos_completos().filter(jornada=actual).order_by("fecha", "pk"))
        resumen = _resumen_actual(actual, movimientos)
        from .custodia_services import _corte_actual
        if (ultimo.efectivo_esperado != resumen["efectivo_esperado"]
                or peticion.resumen_revisado != _serializar({campo: resumen[campo] for campo in MONTOS_RESUMEN})
                or peticion.corte_huella != _corte_actual(actual)[1]):
            raise ValidationError("El efectivo esperado cambió; registra un nuevo conteo antes de cerrar.")
        if (ultimo.diferencia != CERO or resumen["por_conciliar"] > CERO) and (confirmar_incidencias is not True or not observaciones):
            raise ValidationError("Confirma y justifica las diferencias o importes pendientes de conciliación antes de cerrar.")
        fecha = timezone.now()
        fuera_fecha = actual.fecha_operativa != timezone.localtime(fecha).date()
        if fuera_fecha and not motivo_aprobacion_fuera_fecha:
            raise ValidationError("Justifica el cierre de una jornada correspondiente a otra fecha.")
        if not fuera_fecha:
            motivo_aprobacion_fuera_fecha = ""
        snapshot = {
            **resumen, "version": 3, "modalidad_cierre": "SUPERVISADO", "fecha_cierre": fecha.isoformat(),
            "solicitado_por_id": peticion.solicitado_por_id, "solicitado_por": _nombre(peticion.solicitado_por),
            "solicitud_id": str(peticion.identificador),
            "cerrada_por_id": actor.pk, "cerrada_por": _nombre(actor),
            "arqueo": {
                "identificador": str(ultimo.identificador), "version": ultimo.version,
                "total_contado": ultimo.total_contado, "efectivo_esperado": ultimo.efectivo_esperado,
                "diferencia": ultimo.diferencia, "contado_por_id": ultimo.contado_por_id,
                "contado_por": _nombre(ultimo.contado_por), "fecha": ultimo.fecha.isoformat(),
                "observaciones": ultimo.observaciones,
                "denominaciones": [{
                    "tipo": detalle.tipo, "denominacion": detalle.denominacion,
                    "cantidad": detalle.cantidad, "subtotal": detalle.subtotal,
                } for detalle in ultimo.denominaciones.all()],
            },
        }
        cantidad = models.QuerySet(model=JornadaCaja).filter(pk=actual.pk, estado="EN_ARQUEO").update(
            estado=actual.Estado.CERRADA, cerrada_por_id=actor.pk, fecha_cierre=fecha,
            arqueo_cierre_id=ultimo.pk, confirmar_incidencias=confirmar_incidencias,
            observaciones_cierre=observaciones, motivo_fuera_fecha=motivo_fuera_fecha or motivo_aprobacion_fuera_fecha,
            resumen_cierre=_serializar(snapshot),
        )
        if cantidad != 1:
            raise ValidationError("La jornada cambió durante el cierre.")
        models.QuerySet(model=SolicitudCierreCaja).filter(pk=peticion.pk, estado="PENDIENTE").update(
            estado="APROBADA", decidido_por=actor, fecha_decision=fecha,
            motivo_decision=motivo_aprobacion_fuera_fecha or "Cierre revisado y aprobado por supervisor autorizado.",
        )
        actual.refresh_from_db()
        return actual


def reportes_rango(*, actor, desde, hasta):
    if not es_direccion_caja(actor):
        raise PermissionDenied
    if any(not isinstance(valor, date) or isinstance(valor, datetime) for valor in (desde, hasta)) or desde > hasta:
        raise ValidationError("Indica un intervalo de fechas válido.")
    jornadas = list(jornadas_visibles(actor).filter(fecha_operativa__range=(desde, hasta)).select_related("autorizacion_fondo").order_by("fecha_operativa", "secuencia"))
    movimientos = {}
    for movimiento in _movimientos_completos().filter(jornada__fecha_operativa__range=(desde, hasta)).order_by("fecha", "pk"):
        movimientos.setdefault(movimiento.jornada_id, []).append(movimiento)
    ultimos = {}
    for arqueo in ArqueoCaja.objects.select_related("contado_por").prefetch_related("denominaciones").filter(jornada__fecha_operativa__range=(desde, hasta)).order_by("jornada_id", "-version"):
        ultimos.setdefault(arqueo.jornada_id, arqueo)
    filas = [_resumen_visible(actor, jornada, movimientos.get(jornada.pk, ()), ultimos.get(jornada.pk)) for jornada in jornadas]
    totales = {campo: sum((fila[campo] for fila in filas), CERO) for campo in MONTOS_RESUMEN}
    # El fondo de una jornada puede ser el cierre de la anterior: no se acumula
    # varias veces como si cada traslado fuera una nueva entrada física.
    if filas:
        totales["fondo_inicial"] = filas[0]["fondo_inicial"]
        totales["efectivo_esperado"] = filas[-1]["efectivo_esperado"]
    diferencias_trasladadas = CERO
    ajustes_fondo_autorizados = CERO
    cantidad_diferencias_trasladadas = 0
    cantidad_ajustes_fondo_autorizados = 0
    traslados_sin_evidencia = 0
    for anterior, siguiente in zip(filas, filas[1:]):
        arqueo = anterior["jornada"].arqueo_cierre
        if arqueo is None or arqueo.efectivo_esperado != anterior["efectivo_esperado"]:
            traslados_sin_evidencia += 1
            continue
        ajuste = siguiente["fondo_inicial"] - arqueo.total_contado
        if ajuste:
            autorizacion = getattr(siguiente["jornada"], "autorizacion_fondo", None)
            if (autorizacion is None or autorizacion.jornada_anterior_id != anterior["jornada"].pk
                    or autorizacion.fondo_autorizado != siguiente["fondo_inicial"]):
                traslados_sin_evidencia += 1
                continue
        diferencias_trasladadas += arqueo.diferencia
        ajustes_fondo_autorizados += ajuste
        cantidad_diferencias_trasladadas += bool(arqueo.diferencia)
        cantidad_ajustes_fondo_autorizados += bool(ajuste)
    saldo_conciliado = (totales["fondo_inicial"] + totales["ingresos_brutos"]
                       - totales["retiros_total"] + diferencias_trasladadas + ajustes_fondo_autorizados)
    totales["diferencias_trasladadas"] = diferencias_trasladadas
    totales["ajustes_fondo_autorizados"] = ajustes_fondo_autorizados
    totales["cantidad_diferencias_trasladadas"] = cantidad_diferencias_trasladadas
    totales["cantidad_ajustes_fondo_autorizados"] = cantidad_ajustes_fondo_autorizados
    totales["conciliacion_completa"] = not traslados_sin_evidencia and saldo_conciliado == totales["efectivo_esperado"]
    totales["traslados_sin_evidencia"] = traslados_sin_evidencia
    totales["movimientos_count"] = sum(fila["movimientos_count"] for fila in filas)
    totales["es_direccion"] = True
    totales["es_periodo"] = True
    return {"jornadas": filas, "totales": totales, "desde": desde, "hasta": hasta}
