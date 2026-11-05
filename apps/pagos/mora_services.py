"""Días hábiles, estimaciones sin escrituras y materialización explícita."""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, connection, models, OperationalError, IntegrityError
from django.db.models import Q
from django.utils import timezone
from apps.academico.models import CicloEscolar
from apps.core.identidad_policy import puede_configurar_identidad
from .mora_models import ConfiguracionMora, CargoMora, ExcepcionMora
from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import _actor_actual, _transaccion, _inscripcion_formalizada, _texto
from .policy import puede_registrar_mensualidad
from .services import _comprobar_correccion_academica

GT = ZoneInfo("America/Guatemala")
CARGO = Decimal("25.00")
CERO = Decimal("0.00")

def direccion_mora(actor):
    return puede_configurar_identidad(actor)

def configuracion_actual(ciclo):
    return ConfiguracionMora.objects.filter(ciclo=ciclo).order_by("-version").first()

def fechas_habiles(anio, mes, inhabiles=()):
    excluidas = {date.fromisoformat(d["fecha"]) if isinstance(d,dict) else d for d in inhabiles}
    dia = date(anio, mes, 1)
    resultado = []
    while dia.month == mes and len(resultado) < 6:
        if dia.weekday() < 5 and dia not in excluidas:
            resultado.append(dia)
        dia += timedelta(days=1)
    if len(resultado) != 6:
        raise ValidationError("El calendario no contiene seis días hábiles en el mes; requiere revisión.")
    return resultado[4], resultado[5]

@contextmanager
def _transaccion_calendario(ciclo):
    try:
        with transaction.atomic():
            # Primera escritura: mismo patrón de serialización SQLite institucional.
            if connection.vendor == "sqlite":
                CicloEscolar.objects.filter(pk=ciclo.pk).update(anio=models.F("anio"))
            yield
    except OperationalError as error:
        if connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ValidationError("Hay otra actualización en curso. Revisa la configuración y reintenta.") from error
        raise
    except IntegrityError as error:
        raise ValidationError("La configuración cambió. Revisa la versión vigente.") from error

def configurar_mora(*, actor, ciclo, version, habilitada, inhabiles, motivo, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma expresamente la configuración institucional.")
    motivo = _texto(motivo,2000,"Indica el motivo del cambio.",obligatorio=True)
    if not isinstance(habilitada,bool):
        raise ValidationError("Selecciona el estado de la mora.")
    with _transaccion_calendario(ciclo):
        actor = _actor_actual(actor,direccion_mora)
        ciclo = CicloEscolar.objects.select_for_update().get(pk=ciclo.pk)
        anterior = configuracion_actual(ciclo)
        if version != (anterior.version if anterior else 0):
            raise ValidationError("La configuración cambió; revisa la versión vigente.")
        fechas = []
        for dato in inhabiles:
            try:
                dia = date.fromisoformat(dato["fecha"])
                razon = _texto(dato["motivo"],250,"Cada día inhábil necesita motivo.",obligatorio=True)
            except (KeyError,ValueError,TypeError) as error:
                raise ValidationError("Indica fechas inhábiles válidas y su motivo.") from error
            if dia.year != ciclo.anio or dia.isoformat() in {f["fecha"] for f in fechas}:
                raise ValidationError("La fecha debe ser única y pertenecer al ciclo.")
            fechas.append({"fecha":dia.isoformat(),"motivo":razon})
        fechas.sort(key=lambda d:d["fecha"])
        for mes in range(1,11):
            fechas_habiles(ciclo.anio,mes,fechas)
        if anterior and anterior.habilitada and fechas != anterior.inhabiles:
            raise ValidationError("Deshabilita la mora antes de modificar el calendario. Los cargos previos se conservan.")
        if anterior and (habilitada,fechas)==(anterior.habilitada,anterior.inhabiles):
            return anterior
        inicio = anterior.inicio_vigencia if habilitada and anterior and anterior.habilitada else timezone.now() if habilitada else None
        return ConfiguracionMora.objects.create(ciclo=ciclo,version=version+1,habilitada=habilitada,
            inicio_vigencia=inicio,inhabiles=fechas,actor=actor,motivo=motivo)

def _pagos_corte(cuenta,corte):
    return cuenta.pagos.filter(fecha_confirmacion__lt=corte).filter(Q(reversion__isnull=True)|Q(reversion__fecha_confirmacion__gte=corte))

def estimar_mora(cuenta, saldo_principal=None):
    config = configuracion_actual(cuenta.ciclo_escolar_id)
    cargo = CargoMora.objects.filter(mensualidad=cuenta).first()
    vencimiento,inicio = (cargo.vencimiento,cargo.inicio_mora) if cargo else fechas_habiles(cuenta.ciclo_escolar.anio,cuenta.mes,config.inhabiles if config else ())
    pagos = cuenta.pagos.filter(reversion__isnull=True)
    principal_pagado = sum((p.monto_principal for p in pagos),CERO)
    saldo = cuenta.importe_neto-principal_pagado if saldo_principal is None else saldo_principal
    mora_pagada = sum(pagos.values_list("monto_mora",flat=True),CERO)
    registrada = cargo.importe if cargo else CERO
    pendiente = registrada-mora_pagada
    resultado = dict(cargo=cargo,configuracion=config,vencimiento=vencimiento,inicio_mora=inicio,
        mora_registrada=registrada,mora_pagada=mora_pagada,mora_pendiente=pendiente,
        total_pendiente=saldo+pendiente,mora_estimada=CERO,elegible=False,incidencia="",motivo="")
    def no(motivo):
        resultado["motivo"]=motivo
        return resultado
    if cuenta.suspension_retiro_id:
        resultado.update(elegible=False, mora_estimada=CERO, total_pendiente=CERO, mora_pendiente_historica=pendiente, mora_pendiente=CERO, incidencia="Cargo previo conservado para revisión" if cargo else "")
        return no("Suspendida por retiro; no se genera mora nueva.")
    if cargo:
        return no("Cargo registrado; no se genera nuevamente.")
    if not cuenta.habilitada or cuenta.inscripcion.estado not in ("INSCRITO", "RETIRADO") or not cuenta.inscripcion.pagos_inscripcion.filter(reversion__isnull=True).exists():
        return no("Inscripción o cuota no habilitada.")
    if cuenta.mes==1:
        return no("Enero exento.")
    if cuenta.importe_neto<=0:
        return no("Cubierta por beca interna.")
    if ExcepcionMora.objects.filter(mensualidad=cuenta).exists():
        return no("Excepción institucional documentada.")
    corte = datetime.combine(inicio,time.min,tzinfo=GT)
    ahora = timezone.now()
    if ahora < corte:
        return no("Pendiente dentro del plazo.")
    if not config or not config.habilitada:
        return no("Módulo deshabilitado; no se generan cargos.")
    if config.inicio_vigencia > corte or cuenta.fecha_creacion >= corte:
        return no("Sin aplicación retroactiva: activación o cuota posterior al inicio de mora.")
    al_corte = list(_pagos_corte(cuenta,corte))
    saldo_corte = cuenta.importe_neto-sum((p.monto_principal for p in al_corte),CERO)
    if saldo_corte<=0 or saldo<=0:
        return no("Principal cubierto; no procede un cargo nuevo.")
    resultado.update(elegible=True,mora_estimada=CARGO,motivo="Principal pendiente al iniciar el sexto día hábil.")
    return resultado

def materializar_mora(*, actor, cuenta, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma explícitamente el cargo único de mora.")
    with _transaccion(cuenta.inscripcion_id):
        actor = _actor_actual(actor,lambda a: direccion_mora(a) or puede_registrar_mensualidad(a))
        inscripcion = _inscripcion_formalizada(cuenta.inscripcion_id)
        _comprobar_correccion_academica(inscripcion)
        # El mismo orden de bloqueo serializa cambios de configuración y liquidación.
        CicloEscolar.objects.select_for_update().get(pk=cuenta.ciclo_escolar_id)
        cuenta = Mensualidad.objects.select_for_update().get(pk=cuenta.pk)
        estado = estimar_mora(cuenta)
        if estado["cargo"]:
            return estado["cargo"]
        if not estado["elegible"]:
            raise ValidationError(estado["incidencia"] or estado["motivo"])
        return CargoMora.objects.create(mensualidad=cuenta,configuracion=estado["configuracion"],
            vencimiento=estado["vencimiento"],inicio_mora=estado["inicio_mora"],confirmado_por=actor,
            fundamento={"regla":"Cinco días hábiles; cargo único desde el sexto; enero exento",
                "importe":"25.00","saldo_principal":str(estado["total_pendiente"]),
                "calendario":estado["configuracion"].inhabiles,"activacion":estado["configuracion"].inicio_vigencia.isoformat()})

def excepcionar(*, actor, cuenta, motivo, confirmado):
    if confirmado is not True:
        raise ValidationError("Confirma la excepción.")
    motivo=_texto(motivo,2000,"Indica el fundamento institucional.",obligatorio=True)
    with _transaccion(cuenta.inscripcion_id):
        actor=_actor_actual(actor,direccion_mora)
        cuenta=Mensualidad.objects.select_for_update().get(pk=cuenta.pk)
        if CargoMora.objects.filter(mensualidad=cuenta).exists() or ExcepcionMora.objects.filter(mensualidad=cuenta).exists():
            raise ValidationError("La cuota ya tiene cargo o excepción; se conserva su historial.")
        return ExcepcionMora.objects.create(mensualidad=cuenta,actor=actor,motivo=motivo)

def estado_vencimiento(cuenta,saldo,detalle):
    if cuenta.suspension_retiro_id:
        return "Suspendida por retiro; conservar pagos y mora previos para revisión"
    if cuenta.importe_neto==0:
        return "Cubierta por beca interna"
    if saldo==0 and detalle["mora_pendiente"]==0:
        return "Pagada con mora liquidada" if detalle["cargo"] else "Al día"
    if detalle["mora_pendiente"]>0:
        return "Vencida con mora pendiente"
    if timezone.localtime(timezone.now(),GT).date()<=detalle["vencimiento"]:
        return "Pendiente dentro del plazo"
    return "Vencida sin mora registrada" if detalle["elegible"] else "Vencida sin mora aplicable"
