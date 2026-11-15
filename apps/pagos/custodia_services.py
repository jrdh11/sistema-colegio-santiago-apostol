"""Conteos con corte verificable y entrega bilateral de la custodia física."""

import hashlib
import json
import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth import SESSION_KEY, HASH_SESSION_KEY, get_user_model
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .caja_models import MovimientoCaja
from .caja_policy import es_direccion_caja, puede_consultar_caja
from .caja_services import _actor_actual, _id_jornada, _importe_no_negativo, _jornada_bloqueada, _texto, _transaccion_caja
from .custodia_models import ConciliacionEntregaCaja, DetalleDenominacionConteo, EventoCustodiaCaja, HistorialOperacionCaja, OperacionConteoCaja, _alta_custodia, _detalle_conteo
from .custodia_policy import puede_cancelar_entrega, puede_control_caja, puede_inicializar_custodia, puede_operar_custodia, puede_ver_operacion
from .denominaciones import DENOMINACIONES, catalogo_registrado_por_campos, normalizar_desglose, total_desglose
from .services import CERO, _token_validado


def _confirmar(valor):
    if valor is not True:
        raise ValidationError("Confirma expresamente la operación de efectivo.")


def _minutos_reserva():
    valor = getattr(settings, "CSA_CAJA_ENTREGA_MINUTOS", 5)
    if isinstance(valor, bool) or not isinstance(valor, int) or not 1 <= valor <= 60:
        raise ValidationError("La reserva técnica de entrega debe configurarse entre 1 y 60 minutos.")
    return valor


def _sesion_validada(actor, clave):
    if not isinstance(clave, str) or not clave or len(clave) > 100:
        raise PermissionDenied("Confirma desde tu propia sesión autenticada.")
    sesion = Session.objects.filter(session_key=clave, expire_date__gt=timezone.now()).first()
    datos = sesion.get_decoded() if sesion is not None else {}
    if str(datos.get(SESSION_KEY, "")) != str(actor.pk) or not constant_time_compare(str(datos.get(HASH_SESSION_KEY, "")), actor.get_session_auth_hash()):
        raise PermissionDenied("La sesión de confirmación no corresponde a tu cuenta activa.")
    return salted_hmac("csa.caja.custodia.sesion", clave, algorithm="sha256").hexdigest()


def custodia_actual(jornada):
    return EventoCustodiaCaja.objects.filter(jornada_id=_id_jornada(jornada)).select_related("responsable", "registrado_por").order_by("-pk").first()


def receptores_custodia():
    usuarios = get_user_model()
    ids = [cuenta.pk for cuenta in usuarios.objects.filter(is_active=True) if puede_operar_custodia(cuenta)]
    return usuarios.objects.filter(pk__in=ids).order_by("first_name", "last_name", "pk")


def operaciones_visibles(actor, jornada=None):
    if not puede_consultar_caja(actor):
        raise PermissionDenied
    operaciones = OperacionConteoCaja.objects.select_related("jornada", "iniciado_por", "receptor", "cerrada_por").prefetch_related("denominaciones", "historial__actor")
    if jornada is not None:
        operaciones = operaciones.filter(jornada_id=_id_jornada(jornada))
    if not es_direccion_caja(actor):
        operaciones = operaciones.filter(models.Q(iniciado_por_id=actor.pk) | models.Q(receptor_id=actor.pk))
    return operaciones


def _historial(operacion, actor, anterior, nuevo, motivo, token):
    with _alta_custodia():
        return HistorialOperacionCaja.objects.create(operacion=operacion, actor=actor, estado_anterior=anterior, estado_nuevo=nuevo, motivo=motivo, token_operacion=token)


def _transicionar(operacion, actor, estado, token, motivo="", **campos):
    anterior = operacion.estado
    actualizados = models.QuerySet(model=OperacionConteoCaja).filter(pk=operacion.pk, estado=anterior).update(estado=estado, **campos)
    if actualizados != 1:
        raise ValidationError("La operación cambió. Actualiza la pantalla antes de continuar.")
    _historial(operacion, actor, anterior, estado, motivo, token)
    operacion.refresh_from_db()


def _caducar(operacion, actor=None):
    if operacion.tipo == "ENTREGA" and operacion.estado in ("BORRADOR", "PENDIENTE") and operacion.vence_en <= timezone.now():
        token = uuid.uuid5(uuid.NAMESPACE_URL, f"csa-custodia-caducidad:{operacion.identificador}")
        _transicionar(operacion, actor, "CADUCADA", token, "La reserva técnica venció sin completar ambas confirmaciones.", fecha_cierre=timezone.now(), cerrada_por_id=getattr(actor, "pk", None), motivo_cierre="Reserva técnica caducada; la custodia anterior no cambia.")
        return True
    return False


def verificar_disponibilidad_operativa(jornada, actor=None, *, cobro=False):
    """Invocada dentro del mutex existente, nunca desde una consulta GET."""
    for entrega in OperacionConteoCaja.objects.select_for_update().filter(jornada_id=_id_jornada(jornada), tipo="ENTREGA", estado__in=("BORRADOR", "PENDIENTE")):
        if not _caducar(entrega, actor) and not cobro:
            raise ValidationError("Hay una entrega de custodia pendiente. Confírmala o cancélala antes de realizar otro conteo o el arqueo de cierre. Los cobros continúan habilitados.")


def _jornada_operativa(jornada):
    actual = _jornada_bloqueada(jornada)
    if actual.estado != actual.Estado.ABIERTA:
        raise ValidationError("El control o la entrega requieren una jornada abierta, sin arqueo de cierre.")
    if actual.fecha_operativa != timezone.localdate():
        raise ValidationError("La jornada corresponde a otra fecha. Resuélvela institucionalmente antes de iniciar un conteo operativo.")
    return actual


def _corte_actual(jornada):
    movimientos = [{"id": fila.pk, "identificador": str(fila.identificador), "referencia": fila.referencia, "monto": format(fila.monto, ".2f")} for fila in MovimientoCaja.objects.filter(jornada=jornada, tipo_retiro="").order_by("pk")]
    retiros = [{"id": fila.pk, "identificador": str(fila.identificador), "referencia": fila.referencia, "monto": format(fila.monto, ".2f")} for fila in MovimientoCaja.objects.filter(jornada=jornada).exclude(tipo_retiro="").order_by("pk")]
    custodia = custodia_actual(jornada)
    corte = {"movimientos": movimientos, "custodia_id": str(custodia.identificador) if custodia else None, "fondo_inicial": format(jornada.fondo_inicial, ".2f")}
    if retiros:
        corte["retiros"] = retiros  # Mantiene idéntica la huella de cortes históricos sin retiros.
    huella = hashlib.sha256(json.dumps(corte, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    from decimal import Decimal
    bruto = sum((Decimal(fila["monto"]) for fila in movimientos), CERO)
    return corte, huella, bruto, jornada.fondo_inicial + bruto - sum((Decimal(fila["monto"]) for fila in retiros), CERO)


def _operacion_bloqueada(operacion):
    valor = getattr(operacion, "identificador", operacion)
    try:
        identificador = uuid.UUID(str(valor))
    except (ValueError, TypeError, AttributeError) as error:
        raise ValidationError("Selecciona un control o entrega válido.") from error
    actual = OperacionConteoCaja.objects.select_for_update().filter(identificador=identificador).first()
    if actual is None:
        raise ValidationError("La operación no existe.")
    return actual


def _replay_inicio(actor, jornada, token, tipo, receptor=None):
    anterior = OperacionConteoCaja.objects.filter(token_operacion=token).first()
    if anterior is None:
        return None
    if anterior.iniciado_por_id != actor.pk:
        raise PermissionDenied
    if (anterior.jornada_id, anterior.tipo, anterior.receptor_id) != (_id_jornada(jornada), tipo, getattr(receptor, "pk", receptor)):
        raise ValidationError("El token de inicio ya se utilizó para otra operación.")
    return anterior


def _replay_accion(operacion, actor, token, estados):
    anterior = HistorialOperacionCaja.objects.filter(token_operacion=token).first()
    if anterior is None:
        return False
    if anterior.actor_id != actor.pk:
        raise PermissionDenied
    if anterior.operacion_id != operacion.pk or anterior.estado_nuevo not in estados:
        raise ValidationError("El token de confirmación ya se utilizó para otra operación.")
    return True


def _nuevo_corte(actor, jornada, tipo, token, receptor=None):
    corte, huella, bruto, esperado = _corte_actual(jornada)
    # Metadato de finalidad, separado de la huella de entradas físicas/custodia.
    if tipo == "CONTROL" and es_direccion_caja(actor):
        corte["finalidad"] = "SORPRESIVO"
    with _alta_custodia():
            operacion = OperacionConteoCaja.objects.create(jornada=jornada, tipo=tipo, iniciado_por=actor, receptor=receptor, token_operacion=token, corte=corte, corte_huella=huella, fondo_inicial=jornada.fondo_inicial, ingresos_brutos=bruto, retiros_total=sum((Decimal(fila["monto"]) for fila in corte.get("retiros", [])), CERO), efectivo_esperado=esperado, vence_en=timezone.now() + timedelta(minutes=_minutos_reserva()) if tipo == "ENTREGA" else None)
    _historial(operacion, actor, "", "BORRADOR", "Corte de entradas físicas y custodia registrado.", token)
    return operacion


def inicializar_custodia(*, actor, jornada, responsable, motivo, token_operacion, confirmado):
    _confirmar(confirmado)
    motivo = _texto(motivo, obligatorio=True)
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_inicializar_custodia)
        responsable = _actor_actual(responsable, puede_operar_custodia)
        actual = _jornada_bloqueada(jornada)
        previo = EventoCustodiaCaja.objects.filter(token_operacion=token).first()
        if previo is not None:
            if previo.registrado_por_id != actor.pk:
                raise PermissionDenied
            if (previo.jornada_id, previo.responsable_id, previo.motivo, previo.tipo) != (actual.pk, responsable.pk, motivo, "INICIALIZACION"):
                raise ValidationError("La inicialización ya se utilizó con datos distintos.")
            return previo, False
        actual = _jornada_operativa(actual)
        verificar_disponibilidad_operativa(actual, actor)
        if custodia_actual(actual) is not None:
            raise ValidationError("La custodia ya está inicializada. Usa una entrega bilateral para cambiar de responsable.")
        with _alta_custodia():
            evento = EventoCustodiaCaja.objects.create(jornada=actual, tipo="INICIALIZACION", responsable=responsable, registrado_por=actor, token_operacion=token, motivo=motivo)
        return evento, True


def iniciar_control(*, actor, jornada, token_operacion):
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_control_caja)
        anterior = _replay_inicio(actor, jornada, token, "CONTROL")
        if anterior is not None:
            return anterior, False
        actual = _jornada_operativa(jornada)
        verificar_disponibilidad_operativa(actual, actor, cobro=es_direccion_caja(actor))
        return _nuevo_corte(actor, actual, "CONTROL", token), True


def iniciar_entrega(*, actor, jornada, receptor, token_operacion, confirmado, sesion_clave):
    _confirmar(confirmado)
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_operar_custodia)
        _sesion_validada(actor, sesion_clave)
        receptor = _actor_actual(receptor, puede_operar_custodia)
        if receptor.pk == actor.pk:
            raise PermissionDenied("Entrega y recepción requieren personas distintas.")
        anterior = _replay_inicio(actor, jornada, token, "ENTREGA", receptor)
        if anterior is not None:
            return anterior, False
        actual = _jornada_operativa(jornada)
        verificar_disponibilidad_operativa(actual, actor)
        custodio = custodia_actual(actual)
        if custodio is None:
            raise ValidationError("Dirección debe inicializar expresamente la custodia antes de realizar una entrega.")
        if custodio.responsable_id != actor.pk:
            raise PermissionDenied("Solo el custodio vigente puede iniciar la entrega de todo el efectivo.")
        return _nuevo_corte(actor, actual, "ENTREGA", token, receptor), True


def _invalidar_si_desactualizado(operacion, jornada, actor, token):
    if _corte_actual(jornada)[1] != operacion.corte_huella:
        motivo = "Cambió el corte de entradas físicas o la custodia. Inicia un nuevo corte y recuento."
        _transicionar(operacion, actor, "INVALIDADA", token, motivo, fecha_cierre=timezone.now(), cerrada_por=actor, motivo_cierre=motivo)
        return motivo
    return None


def _situacion_entrega(operacion, jornada):
    corte, huella, _, _ = _corte_actual(jornada)
    originales = operacion.corte["movimientos"]
    coherente = (
        corte["custodia_id"] == operacion.corte["custodia_id"]
        and corte["fondo_inicial"] == operacion.corte["fondo_inicial"]
        and corte.get("retiros", []) == operacion.corte.get("retiros", [])
        and corte["movimientos"][:len(originales)] == originales
    )
    posteriores = corte["movimientos"][len(originales):] if coherente else []
    return {"coherente": coherente, "corte": corte, "huella": huella,
            "posteriores": posteriores, "total": sum((Decimal(m["monto"]) for m in posteriores), CERO)}


def situacion_entrega(*, actor, operacion):
    """Consulta privada sin crear cortes, propuestas o transiciones."""
    if not puede_ver_operacion(actor, operacion):
        raise PermissionDenied
    situacion = _situacion_entrega(operacion, operacion.jornada)
    movimientos = MovimientoCaja.objects.filter(pk__in=[m["id"] for m in situacion["posteriores"]]).select_related("recibido_por").order_by("pk")
    if not es_direccion_caja(actor):
        movimientos = movimientos.filter(recibido_por_id=actor.pk)
    situacion["movimientos"] = list(movimientos)
    propuesta = operacion.conciliaciones.select_related("registrado_por", "operacion").first()
    situacion["propuesta"] = propuesta
    situacion["propuesta_vigente"] = bool(propuesta and situacion["coherente"] and propuesta.corte_huella == situacion["huella"] and propuesta.corte == situacion["corte"])
    if not es_direccion_caja(actor):
        situacion["posteriores"] = [None] * len(situacion["posteriores"])
        situacion.pop("corte")
        situacion.pop("huella")
        situacion["propuesta"] = SimpleNamespace(pk=propuesta.pk, identificador=propuesta.identificador) if propuesta else None
    return situacion


def conciliar_entrega(*, actor, operacion, desglose, separados, observaciones, confirmado, token_operacion, sesion_clave):
    _confirmar(confirmado)
    _confirmar(separados)
    motivo = _texto(observaciones, obligatorio=True)
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_operar_custodia)
        huella_sesion = _sesion_validada(actor, sesion_clave)
        actual = _operacion_bloqueada(operacion)
        if actual.tipo != "ENTREGA" or actual.iniciado_por_id != actor.pk:
            raise PermissionDenied
        anterior = ConciliacionEntregaCaja.objects.filter(token_operacion=token).first()
        if anterior is not None:
            if anterior.registrado_por_id != actor.pk:
                raise PermissionDenied
            cantidades = normalizar_desglose(desglose, catalogo=catalogo_registrado_por_campos(anterior.cantidades))
            if (anterior.operacion_id, anterior.cantidades, anterior.motivo) != (actual.pk, cantidades, motivo):
                raise ValidationError("La propuesta ya se registró con otros datos.")
            return anterior, False
        cantidades = normalizar_desglose(desglose)
        if actual.estado != "PENDIENTE" or not actual.reserva_vigente:
            raise ValidationError("La entrega debe tener un conteo confirmado y estar vigente.")
        jornada = _jornada_operativa(actual.jornada)
        situacion = _situacion_entrega(actual, jornada)
        if not situacion["coherente"] or not situacion["posteriores"]:
            raise ValidationError("No hay ingresos posteriores conciliables. Revisa el corte.")
        if total_desglose(cantidades) != situacion["total"]:
            raise ValidationError("El efectivo posterior contado no coincide con sus ingresos. Si se mezcló o hay diferencia, cancela e inicia un nuevo corte y recuento completo.")
        _actor_actual(actual.receptor, puede_operar_custodia)
        actual.validar_desglose(exigir=True)
        with _alta_custodia():
            propuesta = ConciliacionEntregaCaja.objects.create(
                operacion=actual, registrado_por=actor, corte=situacion["corte"], corte_huella=situacion["huella"],
                movimientos_posteriores=situacion["posteriores"], cantidades=cantidades, total_posterior=situacion["total"],
                separados=True, motivo=motivo, huella_sesion=huella_sesion, token_operacion=token,
            )
        _historial(actual, actor, actual.estado, actual.estado, "Ingresos posteriores separados y contados; propuesta pendiente de la recepción personal.", token)
        return propuesta, True


def _registrar_detalles(operacion, cantidades):
    with _alta_custodia(), _detalle_conteo(operacion, cantidades):
        for denominacion in DENOMINACIONES:
            DetalleDenominacionConteo.objects.create(operacion=operacion, tipo=denominacion.tipo, denominacion=denominacion.valor, cantidad=cantidades[denominacion.campo])


def _confirmar_conteo(*, actor, operacion, desglose, token_operacion, observaciones, confirmado, tipo, sesion_clave=None, fondos_separados=False):
    _confirmar(confirmado)
    token = _token_validado(token_operacion)
    observaciones = _texto(observaciones)
    if not isinstance(fondos_separados, bool):
        raise ValidationError("Confirma si el efectivo posterior permaneció separado.")
    error = None
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_control_caja if tipo == "CONTROL" else puede_operar_custodia)
        actual = _operacion_bloqueada(operacion)
        if actual.tipo != tipo or actual.iniciado_por_id != actor.pk:
            raise PermissionDenied
        huella_sesion = _sesion_validada(actor, sesion_clave) if tipo == "ENTREGA" else ""
        if ConciliacionEntregaCaja.objects.filter(token_operacion=token).exists():
            raise ValidationError("El token corresponde a una conciliación, no al conteo original.")
        if _replay_accion(actual, actor, token, ("CONFIRMADA",) if tipo == "CONTROL" else ("PENDIENTE",)):
            registrado = actual.validar_desglose(exigir=True)
            catalogo = catalogo_registrado_por_campos(registrado)
            cantidades = normalizar_desglose(desglose, catalogo=catalogo)
            contado = _importe_no_negativo(total_desglose(cantidades, catalogo=catalogo))
            if actual.total_contado != contado or actual.observaciones != observaciones or registrado != cantidades or actual.separados_en_salida != fondos_separados:
                raise ValidationError("La confirmación ya se utilizó con un conteo distinto.")
            return actual, False
        cantidades = normalizar_desglose(desglose)
        contado = _importe_no_negativo(total_desglose(cantidades))
        if actual.estado == "CADUCADA" or _caducar(actual, actor):
            error = "La entrega caducó. Inicia una nueva entrega y recuenta el efectivo."
        elif actual.estado != "BORRADOR":
            raise ValidationError("Esta operación ya no admite un conteo nuevo.")
        else:
            jornada = _jornada_operativa(actual.jornada)
            if tipo == "CONTROL":
                verificar_disponibilidad_operativa(jornada, actor, cobro=es_direccion_caja(actor))
            situacion = _situacion_entrega(actual, jornada) if tipo == "ENTREGA" else None
            if situacion and situacion["coherente"]:
                if situacion["posteriores"] and not fondos_separados:
                    raise ValidationError("Hay ingresos posteriores. Confirma que permanecieron separados del conteo original, o cancela e inicia un nuevo corte y recuento completo.")
            else:
                error = _invalidar_si_desactualizado(actual, jornada, actor, token)
            if not error:
                if tipo == "ENTREGA":
                    _actor_actual(actual.receptor, puede_operar_custodia)
                    custodio = custodia_actual(jornada)
                    if custodio is None or custodio.responsable_id != actor.pk:
                        raise PermissionDenied
                diferencia = contado - actual.efectivo_esperado
                if diferencia != CERO and not observaciones:
                    raise ValidationError("Justifica la diferencia entre el efectivo contado y el esperado.")
                estado = "CONFIRMADA" if tipo == "CONTROL" else "PENDIENTE"
                fecha = timezone.now()
                cierre = {"fecha_cierre": fecha, "cerrada_por": actor} if tipo == "CONTROL" else {}
                _transicionar(actual, actor, estado, token, "Conteo físico confirmado por su responsable.", total_contado=contado, diferencia=diferencia, observaciones=observaciones, fecha_salida=fecha, huella_sesion_salida=huella_sesion, separados_en_salida=fondos_separados, **cierre)
                _registrar_detalles(actual, cantidades)
    if error:
        raise ValidationError(error)
    return actual, True


def confirmar_control(*, actor, operacion, desglose, token_operacion, observaciones="", confirmado):
    return _confirmar_conteo(actor=actor, operacion=operacion, desglose=desglose, token_operacion=token_operacion, observaciones=observaciones, confirmado=confirmado, tipo="CONTROL")


def confirmar_salida_entrega(*, actor, operacion, desglose, token_operacion, observaciones="", confirmado, sesion_clave, fondos_separados=False):
    return _confirmar_conteo(actor=actor, operacion=operacion, desglose=desglose, token_operacion=token_operacion, observaciones=observaciones, confirmado=confirmado, tipo="ENTREGA", sesion_clave=sesion_clave, fondos_separados=fondos_separados)


def confirmar_recepcion(*, actor, operacion, token_operacion, confirmado, sesion_clave, conciliacion=None, confirmar_separados=False):
    _confirmar(confirmado)
    token = _token_validado(token_operacion)
    error = None
    with _transaccion_caja():
        actor = _actor_actual(actor, puede_operar_custodia)
        huella = _sesion_validada(actor, sesion_clave)
        actual = _operacion_bloqueada(operacion)
        if actual.tipo != "ENTREGA" or actual.receptor_id != actor.pk or actual.iniciado_por_id == actor.pk:
            raise PermissionDenied
        if _replay_accion(actual, actor, token, ("CONFIRMADA",)):
            aceptada = actual.evento_custodia.conciliacion
            if str(aceptada.identificador if aceptada else "") != str(conciliacion or "") or confirmar_separados is not bool(aceptada):
                raise ValidationError("La recepción ya se confirmó con otra conciliación.")
            return actual, False
        if actual.estado == "CADUCADA" or _caducar(actual, actor):
            error = "La entrega caducó sin recepción válida. Debe iniciarse un nuevo corte y recuento."
        elif actual.estado != "PENDIENTE":
            raise ValidationError("La entrega requiere primero el conteo confirmado por quien entrega.")
        else:
            jornada = _jornada_operativa(actual.jornada)
            emisor = _actor_actual(actual.iniciado_por, puede_operar_custodia)
            if not actual.huella_sesion_salida or constant_time_compare(huella, actual.huella_sesion_salida):
                raise PermissionDenied("Las confirmaciones requieren sesiones propias e independientes.")
            situacion = _situacion_entrega(actual, jornada)
            propuesta = None
            if not situacion["coherente"]:
                error = _invalidar_si_desactualizado(actual, jornada, actor, token)
            elif situacion["posteriores"]:
                propuesta = actual.conciliaciones.filter(identificador=conciliacion).first() if conciliacion else None
                ultima = actual.conciliaciones.first()
                if propuesta is None or ultima.pk != propuesta.pk or propuesta.corte_huella != situacion["huella"] or propuesta.corte != situacion["corte"] or propuesta.movimientos_posteriores != situacion["posteriores"]:
                    raise ValidationError("Hay ingresos posteriores sin conciliación vigente. El emisor debe recontar lo separado o iniciar otro corte; los cobros continúan.")
                _confirmar(confirmar_separados)
                if constant_time_compare(huella, propuesta.huella_sesion) or total_desglose(
                    propuesta.cantidades, catalogo=catalogo_registrado_por_campos(propuesta.cantidades)
                ) != situacion["total"]:
                    raise PermissionDenied("La conciliación requiere confirmaciones propias e independientes.")
            elif conciliacion or confirmar_separados:
                raise ValidationError("Esta entrega no tiene ingresos posteriores que conciliar.")
            if not error:
                custodio = custodia_actual(jornada)
                if custodio is None or custodio.responsable_id != emisor.pk:
                    raise PermissionDenied("La custodia vigente cambió antes de recibir el efectivo.")
                actual.validar_desglose(exigir=True)
                fecha = timezone.now()
                _transicionar(actual, actor, "CONFIRMADA", token, "Recepción de la totalidad del efectivo confirmada desde una sesión independiente.", fecha_recepcion=fecha, huella_sesion_recepcion=huella, fecha_cierre=fecha, cerrada_por=actor)
                with _alta_custodia():
                    EventoCustodiaCaja.objects.create(jornada=jornada, tipo="ENTREGA", responsable=actor, registrado_por=actor, operacion=actual, conciliacion=propuesta, anterior=custodio, token_operacion=token, fecha=fecha, motivo=actual.observaciones)
    if error:
        raise ValidationError(error)
    return actual, True


def cancelar_entrega(*, actor, operacion, motivo, token_operacion, confirmado):
    _confirmar(confirmado)
    motivo = _texto(motivo, obligatorio=True)
    token = _token_validado(token_operacion)
    with _transaccion_caja():
        actual = _operacion_bloqueada(operacion)
        actor = _actor_actual(actor, lambda cuenta: puede_cancelar_entrega(cuenta, actual))
        if actual.tipo != "ENTREGA":
            raise ValidationError("La cancelación corresponde a una entrega de custodia.")
        if _replay_accion(actual, actor, token, ("CANCELADA",)):
            if actual.motivo_cierre != motivo:
                raise ValidationError("La cancelación ya se utilizó con otro motivo.")
            return actual, False
        if _caducar(actual, actor):
            return actual, False
        if actual.estado not in ("BORRADOR", "PENDIENTE"):
            raise ValidationError("La entrega ya fue confirmada o cerrada y no puede cancelarse.")
        _transicionar(actual, actor, "CANCELADA", token, motivo, fecha_cierre=timezone.now(), cerrada_por=actor, motivo_cierre=motivo)
        return actual, True
