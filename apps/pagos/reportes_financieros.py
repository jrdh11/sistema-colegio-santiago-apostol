"""Consultas financieras: cohortes de cobros y saldos vigentes, sin escrituras."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.core.role_catalog import DIRECTION, SECRETARIAT
from apps.inscripciones.forms import FiltrosInscripcionForm
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.reportes import RELACIONES, parametros_reporte

from .mensual_models import Mensualidad, PagoMensualidad
from .mensual_services import _resumen
from .models import PagoInscripcion
from .evento_models import PagoEvento, ParticipanteEvento
from .evento_policy import cobrar as puede_cobrar_evento
from .beca_services import desglose_pago
from .policy import puede_registrar_cobro, puede_registrar_mensualidad
from .services import CERO, resumen_inscripcion


APARTADOS = {
    "recaudacion": "Resumen de recaudación", "inscripciones": "Control de inscripciones",
    "mensualidades": "Control de mensualidades", "cajeros": "Recaudación por cajero",
    "anulaciones": "Anulaciones y conciliación",
}
TIPOS = (("INSCRIPCION", "Inscripción"), ("MENSUALIDAD", "Mensualidad"), ("EVENTO", "Cuotas extraordinarias / eventos"))
ESTADOS_COBROS = (("VIGENTE", "Vigente"), ("ANULADO", "Anulado"))
ESTADOS_SALDOS = (("PAGADO", "Pagado"), ("PARCIAL", "Con abonos"), ("PENDIENTE", "Con saldo"), ("SIN_PAGOS", "Sin pagos vigentes"))
LIMITE = 50000
NOTA_COBROS = "Las fechas filtran la recepción original. Las anulaciones asociadas y el neto son vigentes a la fecha de consulta, aunque la reversión sea posterior al período. No representan salidas de efectivo."
NOTA_SALDOS = "Saldos actuales completos, sin recortarlos por fecha o cajero. Estos filtros seleccionan obligaciones con cobros coincidentes; sin cobros, la fecha corresponde a su creación. No se asigna un saldo pendiente a un cajero."


def es_direccion_financiera(actor):
    return bool(
        is_active_authenticated(actor) and not actor.is_staff and not actor.is_superuser
        and actor.groups.filter(name=DIRECTION).exists()
        and has_institutional_permission(actor, "usuarios.consultar_pagos")
        and has_institutional_permission(actor, "usuarios.consultar_caja_general")
    )


def tipos_autorizados(actor):
    if es_direccion_financiera(actor):
        return tuple(codigo for codigo, _ in TIPOS)
    if not (
        is_active_authenticated(actor) and not actor.is_staff and not actor.is_superuser
        and actor.groups.filter(name=SECRETARIAT).exists()
        and has_institutional_permission(actor, "usuarios.consultar_pagos")
        and has_institutional_permission(actor, "usuarios.consultar_inscripciones")
    ):
        return ()
    return tuple(codigo for codigo, comprobacion in (
        ("INSCRIPCION", puede_registrar_cobro), ("MENSUALIDAD", puede_registrar_mensualidad), ("EVENTO", puede_cobrar_evento),
    ) if comprobacion(actor))


def puede_ver_reportes_financieros(actor):
    return bool(tipos_autorizados(actor))


def exigir_finanzas(actor, apartado=None):
    # Reconsulta la cuenta y permisos también en Excel, impresión y consultas internas.
    actual = get_user_model().objects.filter(pk=getattr(actor, "pk", None)).first()
    if actual is None or not tipos_autorizados(actual):
        raise PermissionDenied
    if apartado and not es_direccion_financiera(actual) and apartado != "cajeros":
        raise PermissionDenied
    return actual


class FiltrosFinancierosForm(FiltrosInscripcionForm):
    desde = forms.DateField(label="Desde", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    hasta = forms.DateField(label="Hasta", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    tipo = forms.ChoiceField(label="Tipo de pago", required=False, choices=(("", "Ambos tipos"), *TIPOS))
    cajero = forms.ModelChoiceField(label="Cajero", required=False, queryset=get_user_model().objects.none(), empty_label="Todos los cajeros")

    def __init__(self, *args, actor, apartado, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop("q")
        estados = ESTADOS_SALDOS if apartado in ("inscripciones", "mensualidades") else ESTADOS_COBROS
        self.fields["estado"].choices = (("", "Todos los estados"), *estados)
        tipos = tipos_autorizados(actor)
        self.fields["tipo"].choices = (("", "Tipos autorizados"), *((c, n) for c, n in TIPOS if c in tipos))
        # Incluye receptores históricos inactivos; no constituye habilitación para cobrar.
        usuarios = get_user_model().objects.filter(Q(cobros_inscripcion_recibidos__isnull=False) | Q(cobros_mensualidades_recibidos__isnull=False) | Q(cobros_eventos__isnull=False)).distinct()
        if not es_direccion_financiera(actor):
            usuarios = usuarios.filter(pk=actor.pk)
        self.fields["cajero"].queryset = usuarios.order_by("first_name", "last_name", "username")
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"

    def clean(self):
        datos = super().clean()
        if datos.get("desde") and datos.get("hasta") and datos["desde"] > datos["hasta"]:
            raise ValidationError("La fecha inicial debe ser anterior o igual a la final.")
        if set(self.data) - set(self.fields) - {"page", "page_1", "page_2"} or any(len(self.data.getlist(n)) != 1 for n in self.data if hasattr(self.data, "getlist")):
            raise ValidationError("Hay parámetros desconocidos o repetidos.")
        return datos


def filtros_aplicados(form):
    if not form.is_valid():
        return []
    result = []
    for nombre, valor in form.cleaned_data.items():
        if valor in (None, ""):
            continue
        campo = form.fields[nombre]
        if isinstance(valor, date):
            valor = valor.strftime("%d/%m/%Y")
        elif nombre == "cajero":
            valor = nombre_cajero(valor)
        elif isinstance(campo, forms.ChoiceField) and not isinstance(campo, forms.ModelChoiceField):
            valor = dict(campo.choices).get(valor, valor)
        result.append({"nombre": campo.label, "valor": str(valor)})
    return result


def nombre_cajero(actor):
    return actor.get_full_name() or actor.get_username()


def _academicas(datos):
    consulta = Inscripcion.objects.select_related(*RELACIONES)
    for campo in ("ciclo_escolar", "jornada", "nivel", "carrera", "grado"):
        if datos.get(campo):
            consulta = consulta.filter(**{campo if campo == "ciclo_escolar" else "oferta__" + campo: datos[campo]})
    return consulta


def _fechas(consulta, datos, campo):
    for nombre, lookup in (("desde", "gte"), ("hasta", "lte")):
        if datos.get(nombre):
            consulta = consulta.filter(**{campo + "__date__" + lookup: datos[nombre]})
    return consulta


def _pagos(actor, inscripciones, datos, *, periodo=True, restringir_cajero=True):
    resultado = []
    for tipo, modelo in (("INSCRIPCION", PagoInscripcion), ("MENSUALIDAD", PagoMensualidad)):
        if tipo not in tipos_autorizados(actor) or datos.get("tipo") not in (None, "", tipo):
            continue
        consulta = modelo.objects.filter(inscripcion__in=inscripciones, estado="CONFIRMADO").select_related(
            "inscripcion__estudiante", "inscripcion__ciclo_escolar", "recibido_por", "reversion", "movimiento_caja",
            *(("mensualidad",) if tipo == "MENSUALIDAD" else ()),
        )
        if periodo:
            consulta = _fechas(consulta, datos, "fecha_confirmacion")
        if restringir_cajero:
            if not es_direccion_financiera(actor):
                consulta = consulta.filter(recibido_por=actor)
            elif datos.get("cajero"):
                consulta = consulta.filter(recibido_por=datos["cajero"])
        if consulta.count() + len(resultado) > LIMITE:
            raise ValidationError("El reporte supera 50 000 cobros. Acota el ciclo o período.")
        resultado.extend((tipo, p) for p in consulta)
    return sorted(resultado, key=lambda item: (item[1].fecha_confirmacion, item[0], item[1].pk), reverse=True)


def _vigente(pago):
    return getattr(pago, "reversion", None) is None


def _fecha(instante):
    return timezone.localtime(instante).strftime("%d/%m/%Y %H:%M")


def _comunes(registro):
    return [registro.estudiante.codigo_expediente, registro.estudiante.nombre_completo, registro.ciclo_escolar.anio]


def _seccion(titulo, columnas, filas):
    return {"titulo": titulo, "columnas": columnas, "filas": filas}


def _sumar(pagos):
    ins = sum((p.monto for t, p in pagos if t == "INSCRIPCION"), CERO)
    mens = sum((p.monto for t, p in pagos if t == "MENSUALIDAD"), CERO)
    reversos = sum((p.monto for t, p in pagos if t != "EVENTO" and not _vigente(p)), CERO)
    eventos = sum((p.monto for t,p in pagos if t == "EVENTO"), CERO)
    eventos_anulados = sum((p.monto for t,p in pagos if t == "EVENTO" and not _vigente(p)), CERO)
    fisico = sum((p.movimiento_caja.monto for _, p in pagos if getattr(p, "movimiento_caja", None)), CERO)
    sin_caja = sum((p.monto for _, p in pagos if getattr(p, "movimiento_caja", None) is None), CERO)
    resumen = componer_recaudacion(ins, mens, reversos, fisico, sin_caja)
    mora = sum((p.monto_mora for t, p in pagos if t == "MENSUALIDAD"), CERO)
    resumen = [(k, v - mora if k == "Mensualidades" else v) for k, v in resumen]
    resumen = [(k, v+eventos_anulados if k == "Por conciliar institucional" else v) for k,v in resumen]
    resumen.extend([
        ("Cuotas extraordinarias / eventos", eventos), ("Eventos anulados", eventos_anulados),
        ("Total recibido", ins+mens+eventos), ("Neto total vigente", ins+mens+eventos-reversos-eventos_anulados),
        ("Mora recibida", mora),
        ("Mora anulada", sum((p.monto_mora for t, p in pagos if t == "MENSUALIDAD" and not _vigente(p)), CERO)),
    ])
    return resumen


def componer_recaudacion(ins, mens, reversos, fisico, sin_caja):
    """Definición común a los listados y a su resumen SQL del dashboard."""
    return [("Inscripciones", ins), ("Mensualidades", mens), ("Bruto académico", ins + mens),
            ("Anulaciones administrativas", reversos), ("Neto académico vigente", ins + mens - reversos),
            ("Entradas físicas registradas", fisico), ("Por conciliar institucional", reversos),
            ("Cobros sin integración de caja", sin_caja)]


def _desglose(pagos, por_cajero):
    grupos = defaultdict(list)
    for tipo, pago in pagos:
        fecha = timezone.localtime(pago.fecha_confirmacion).date()
        grupos[(fecha, pago.recibido_por_id if por_cajero else None)].append((tipo, pago))
    filas = []
    for (fecha, _), movimientos in sorted(grupos.items(), key=lambda item: item[0], reverse=True):
        totales = dict(_sumar(movimientos))
        filas.append([fecha.strftime("%d/%m/%Y"), *([nombre_cajero(movimientos[0][1].recibido_por)] if por_cajero else []), len(movimientos),
                      totales["Inscripciones"], totales["Mensualidades"], totales["Total recibido"], totales["Anulaciones administrativas"]+totales["Eventos anulados"], totales["Neto total vigente"], totales["Mora recibida"], totales["Mora anulada"], totales["Cuotas extraordinarias / eventos"]])
    columnas = ["Fecha", *(["Cajero"] if por_cajero else []), "Cobros", "Inscripción", "Mensualidades", "Recibido", "Anulado", "Neto vigente", "Mora recibida", "Mora anulada", "Cuotas extraordinarias / eventos"]
    return _seccion("Por cajero y fecha" if por_cajero else "Por fecha de recepción", columnas, filas)


def _estado_saldo(total, saldo):
    return "PAGADO" if saldo == CERO and total > CERO else "PARCIAL" if total > CERO else "SIN_PAGOS"


def _coincide_estado(estado, total, saldo):
    return not estado or estado == _estado_saldo(total, saldo) or (estado == "PENDIENTE" and saldo > CERO)


def _seleccionar_obligacion(registro, pagos_todos, pagos_coincidentes, datos, creada):
    # El conjunto del saldo nunca es la suma de los cobros del período seleccionado.
    if not (datos.get("desde") or datos.get("hasta") or datos.get("cajero")):
        return True
    if pagos_coincidentes:
        return True
    if pagos_todos or datos.get("cajero"):
        return False
    fecha = timezone.localtime(creada).date()
    return (not datos.get("desde") or fecha >= datos["desde"]) and (not datos.get("hasta") or fecha <= datos["hasta"])


def construir_reporte(*, actor, apartado, filtros):
    actor = exigir_finanzas(actor, apartado)
    if apartado not in APARTADOS:
        raise ValidationError("El reporte solicitado no existe.")
    resultado = {"titulo": APARTADOS[apartado], "resumen": [], "secciones": [], "nota": NOTA_COBROS}
    if not filtros.is_valid():
        return resultado
    datos = filtros.cleaned_data
    inscripciones = _academicas(datos)
    pagos = _pagos(actor, inscripciones, datos)
    if apartado in ("recaudacion", "cajeros", "anulaciones"):
        pagos += _pagos_eventos(actor, datos)
        estado = datos.get("estado")
        pagos = [(t, p) for t, p in pagos if not estado or (estado == "VIGENTE") == _vigente(p)]
        resultado["resumen"] = _sumar(pagos)
        resultado["resumen"].append(("Cobros vigentes de terceros (incluidos en recaudación)", sum((desglose_pago(p)[1] for t,p in pagos if t == "MENSUALIDAD" and _vigente(p)), CERO)))
        resultado["resumen"].append(("Cobros vigentes familiares (incluidos en recaudación)", sum((desglose_pago(p)[0] for t,p in pagos if t == "MENSUALIDAD" and _vigente(p)), CERO)))
        if apartado == "cajeros":
            resultado["secciones"] = [_desglose(pagos, True)]
        elif apartado == "recaudacion":
            resultado["secciones"] = [_desglose(pagos, False), _desglose(pagos, True)]
        columnas = ["Fecha del cobro", "Comprobante", "Tipo", "Cajero", "Recibido", "Condición", "Reversión", "Fecha de reversión", "Ajuste administrativo", "Neto vigente", "Entrada física", "Por conciliar institucional", "Origen del efectivo", "Tercero financiador", "Principal recibido", "Mora recibida", "Aporte familia", "Aporte tercero"]
        filas = []
        for tipo, pago in pagos:
            reversion = getattr(pago, "reversion", None)
            movimiento = getattr(pago, "movimiento_caja", None)
            filas.append([_fecha(pago.fecha_confirmacion), pago.referencia, dict(TIPOS)[tipo], nombre_cajero(pago.recibido_por), pago.monto,
                          "Anulado" if reversion else "Vigente", reversion.referencia if reversion else "—", _fecha(reversion.fecha_confirmacion) if reversion else "—",
                          reversion.monto if reversion else CERO, CERO if reversion else pago.monto, movimiento.monto if movimiento else CERO,
                          pago.monto if reversion else CERO, pago.get_origen_pago_display() if tipo == "MENSUALIDAD" else dict(TIPOS)[tipo], getattr(pago, "tercero_financiador", ""), getattr(pago,"monto_principal",pago.monto), getattr(pago,"monto_mora",CERO), *(desglose_pago(pago)[:2] if tipo == "MENSUALIDAD" else ("—", "—"))])
        resultado["secciones"].append(_seccion("Cobros originales y ajustes asociados", columnas, filas))
        if not es_direccion_financiera(actor):
            resultado["nota"] = "Solo tus cobros y los tipos actualmente autorizados. " + NOTA_COBROS
        return resultado
    resultado["nota"] = NOTA_SALDOS
    if datos.get("tipo") and datos["tipo"] != ("INSCRIPCION" if apartado == "inscripciones" else "MENSUALIDAD"):
        return resultado
    todos = _pagos(actor, inscripciones, {"tipo": "INSCRIPCION" if apartado == "inscripciones" else "MENSUALIDAD"}, periodo=False, restringir_cajero=False)
    por_inscripcion, por_cuenta, coincidentes_ins, coincidentes_cuenta = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for tipo, pago in todos:
        por_inscripcion[pago.inscripcion_id].append(pago)
        if tipo == "MENSUALIDAD":
            por_cuenta[pago.mensualidad_id].append(pago)
    for tipo, pago in pagos:
        if tipo != ("INSCRIPCION" if apartado == "inscripciones" else "MENSUALIDAD"):
            continue
        coincidentes_ins[pago.inscripcion_id].append(pago)
        if tipo == "MENSUALIDAD":
            coincidentes_cuenta[pago.mensualidad_id].append(pago)
    filas, resumen = [], defaultdict(lambda: CERO)
    if apartado == "inscripciones":
        for clave in ("Saldo pendiente", "Pagadas", "Con saldo", "Registros históricos sin pago", "Cobros vigentes", "Con abonos"):
            resumen[clave] = CERO
        if inscripciones.count() > LIMITE:
            raise ValidationError("Acota los filtros: máximo 50 000 inscripciones.")
        for registro in inscripciones:
            if not _seleccionar_obligacion(registro, por_inscripcion[registro.pk], coincidentes_ins[registro.pk], datos, registro.fecha_registro):
                continue
            balance = resumen_inscripcion(registro)
            if not _coincide_estado(datos.get("estado"), balance["total_pagado"], balance["saldo"]):
                continue
            vigentes = [p for p in por_inscripcion[registro.pk] if _vigente(p)]
            etiqueta = {"PAGADO": "Pagada", "PARCIAL": "Con abonos", "SIN_PAGOS": "Sin pagos vigentes"}[_estado_saldo(balance["total_pagado"], balance["saldo"])]
            matricula = "Revisar matrícula" if registro.estado == "INSCRITO" and balance["total_pagado"] == CERO else "Histórico sin formalizar" if registro.estado == "PREINSCRITO" else registro.get_estado_display()
            filas.append([*_comunes(registro), matricula, balance["costo"], balance["total_pagado"], balance["saldo"], etiqueta, len(vigentes)])
            if registro.estado in ("INSCRITO", "RETIRADO"):
                resumen["Saldo pendiente"] += balance["saldo"]
                resumen["Pagadas"] += int(_estado_saldo(balance["total_pagado"], balance["saldo"]) == "PAGADO")
                resumen["Con saldo"] += int(balance["saldo"] > CERO)
                resumen["Con abonos"] += int(0 < balance["total_pagado"] < balance["costo"])
            resumen["Registros históricos sin pago"] += int(registro.estado == "PREINSCRITO" and balance["total_pagado"] == CERO)
            resumen["Cobros vigentes"] += len(vigentes)
        resultado["nota"] += " Los registros históricos sin formalizar y las matrículas anuladas permanecen en el detalle, fuera del saldo exigible resumido."
        columnas = ["Expediente", "Estudiante", "Ciclo", "Matrícula", "Tarifa histórica", "Abonado vigente", "Saldo actual", "Pago", "Cobros vigentes"]
    else:
        for clave in ("Preparadas", "No habilitadas (sin exigir)", "Habilitadas", "Saldo habilitado pendiente", "Pagadas", "Con abonos", "Sin pagos", "Con pago anticipado vigente"):
            resumen[clave] = CERO
        estudiantes_anticipados = set()
        formalizadas = set(inscripciones.filter(estado__in=("INSCRITO", "RETIRADO"), pagos_inscripcion__estado="CONFIRMADO", pagos_inscripcion__reversion__isnull=True).values_list("pk", flat=True).distinct())
        cuentas = Mensualidad.objects.filter(inscripcion__in=inscripciones).select_related("inscripcion__estudiante", "inscripcion__ciclo_escolar", "ciclo_escolar")
        if cuentas.count() > LIMITE:
            raise ValidationError("Acota los filtros: máximo 50 000 mensualidades.")
        for cuenta in cuentas:
            if not _seleccionar_obligacion(cuenta.inscripcion, por_cuenta[cuenta.pk], coincidentes_cuenta[cuenta.pk], datos, cuenta.fecha_creacion):
                continue
            vigentes = [p for p in por_cuenta[cuenta.pk] if _vigente(p)]
            balance = _resumen(cuenta, vigentes)
            if not _coincide_estado(datos.get("estado"), balance["total_pagado"] + balance["mora_pagada"], balance["total_pendiente"]):
                continue
            anticipado = any(timezone.localtime(p.fecha_confirmacion).date() < date(cuenta.ciclo_escolar.anio, cuenta.mes, 1) for p in vigentes)
            habilitada = balance["habilitada"] and cuenta.inscripcion_id in formalizadas
            filas.append([*_comunes(cuenta.inscripcion), cuenta.get_mes_display(), "Sí" if habilitada else "Suspendida por retiro" if cuenta.suspension_retiro_id else "Suspendida por matrícula" if cuenta.habilitada else "No", (CERO if cuenta.suspension_retiro_id else balance["importe"]), balance["total_pagado"], balance["saldo"], (balance["estado_vencimiento"] if balance["cargo"] else balance["estado_financiero"].capitalize()), "Sí" if anticipado else "No", cuenta.importe_historico, cuenta.descuento_beca, balance["cobertura_externa"], balance["pagos_tercero"], balance["pagos_familia"], balance["pagos_sin_clasificar"], balance["mora_registrada"], balance["mora_pagada"], balance["mora_pendiente"], balance["total_pendiente"]])
            resumen["Preparadas"] += 1
            resumen["No habilitadas (sin exigir)"] += int(not habilitada)
            if cuenta.suspension_retiro_id:
                resumen["Suspendidas por retiro"] += 1
                resumen["Cuotas con pagos previos al retiro (revisión)"] += int(balance["total_pagado"] > CERO)
                resumen["Cuotas con mora previa al retiro (revisión)"] += int(bool(balance["cargo"]))
                resumen["Pagadas"] += int(balance["total_pagado"] > CERO and balance["saldo_historico"] == CERO)
                resumen["Con abonos"] += int(CERO < balance["total_pagado"] < balance["importe"])
                resumen["Con pago anticipado vigente"] += int(anticipado)
                if anticipado:
                    estudiantes_anticipados.add(cuenta.inscripcion.estudiante_id)
            if habilitada:
                resumen["Habilitadas"] += 1
                resumen["Saldo habilitado pendiente"] += balance["saldo"]
                resumen["Mora registrada"] += balance["mora_registrada"]
                resumen["Mora recibida"] += balance["mora_pagada"]
                resumen["Mora pendiente"] += balance["mora_pendiente"]
                resumen["Total pendiente con mora"] += balance["total_pendiente"]
                resumen["Pagadas"] += int(balance["total_pendiente"] == CERO)
                resumen["Con abonos"] += int(CERO < balance["total_pagado"] < balance["importe"])
                resumen["Sin pagos"] += int(balance["total_pagado"] == CERO)
                resumen["Con pago anticipado vigente"] += int(anticipado)
                if anticipado:
                    estudiantes_anticipados.add(cuenta.inscripcion.estudiante_id)
        resumen["Estudiantes con anticipos vigentes"] = len(estudiantes_anticipados)
        columnas = ["Expediente", "Estudiante", "Ciclo", "Mes", "Habilitada", "Neto exigible", "Abonado vigente", "Saldo informativo", "Estado", "Anticipado", "Tarifa oficial", "Descuento institucional", "Cobertura externa acordada", "Tercero recibido", "Familia recibido", "Histórico sin clasificación", "Mora registrada", "Mora recibida", "Mora pendiente", "Total pendiente"]
        resultado["nota"] += " Las cuentas suspendidas por retiro, no habilitadas o sin matrícula respaldada por pago vigente se muestran como evidencia y se excluyen del saldo exigible. Los pagos y mora anteriores a una suspensión se conservan para revisión, sin devolución. Anticipado compara el cobro vigente con el primer día del mes académico."
    resultado["resumen"] = [(k, int(v) if k not in {"Saldo pendiente", "Saldo habilitado pendiente", "Mora registrada", "Mora recibida", "Mora pendiente", "Total pendiente con mora"} else v) for k, v in resumen.items()]
    resultado["secciones"] = [_seccion(resultado["titulo"], columnas, filas)]
    return resultado


def estado_cuenta(*, actor, inscripcion):
    actor = exigir_finanzas(actor)
    if not has_institutional_permission(actor, "usuarios.consultar_inscripciones"):
        raise PermissionDenied
    permitidos = tipos_autorizados(actor)
    inscripcion = Inscripcion.objects.select_related(*RELACIONES).get(pk=inscripcion.pk)
    resultado = {"titulo": "Estado de cuenta", "inscripcion": inscripcion, "resumen": [], "secciones": [],
                 "nota": "Importes históricos y saldos actuales. Documentación y matrícula son independientes. No se generan obligaciones durante esta consulta."}
    if "INSCRIPCION" in permitidos:
        balance = resumen_inscripcion(inscripcion)
        vigente = inscripcion.estado in ("INSCRITO", "RETIRADO")
        resultado["resumen"] = [("Tarifa de inscripción", balance["costo"]), ("Abonado vigente", balance["total_pagado"]),
                                ("Saldo de inscripción", balance["saldo"] if vigente else CERO)]
        if not vigente:
            resultado["nota"] += " La matrícula no está vigente; la diferencia histórica de inscripción no es exigible."
    if "MENSUALIDAD" in permitidos:
        formalizada = inscripcion.estado in ("INSCRITO", "RETIRADO") and PagoInscripcion.objects.filter(inscripcion=inscripcion, estado="CONFIRMADO", reversion__isnull=True).exists()
        cuentas = list(Mensualidad.objects.filter(inscripcion=inscripcion).filter(Q(habilitada=True) | Q(suspension_retiro__isnull=False)).select_related("ciclo_escolar")) if formalizada else []
        resultado["resumen"].append(("Tarifa mensual aplicada", inscripcion.costo_mensualidad))
        pagos = defaultdict(list)
        for p in PagoMensualidad.objects.filter(inscripcion=inscripcion, estado="CONFIRMADO", reversion__isnull=True):
            pagos[p.mensualidad_id].append(p)
        filas = []
        for cuenta in cuentas:
            balance = _resumen(cuenta, pagos[cuenta.pk])
            filas.append([cuenta.get_mes_display(), (CERO if cuenta.suspension_retiro_id else balance["importe"]), balance["total_pagado"], balance["saldo"], (balance["estado_vencimiento"] if balance["cargo"] else balance["estado_financiero"].capitalize()), cuenta.importe_historico, cuenta.descuento_beca, balance["cobertura_externa"], balance["pagos_tercero"], balance["pagos_familia"], balance["pagos_sin_clasificar"], balance["mora_registrada"], balance["mora_pagada"], balance["mora_pendiente"], balance["total_pendiente"]])
        resultado["secciones"].append(_seccion("Mensualidades y suspensiones", ["Mes", "Neto exigible", "Abonado vigente", "Saldo", "Estado", "Tarifa oficial", "Descuento institucional", "Cobertura externa acordada", "Tercero recibido", "Familia recibido", "Histórico sin clasificación", "Mora registrada", "Mora recibida", "Mora pendiente", "Total pendiente"], filas))
        resultado["resumen"].append(("Saldo de mensualidades habilitadas", sum((f[3] for f in filas), CERO)))
        resultado["resumen"].extend([("Mora registrada pendiente",sum((f[-2] for f in filas),CERO)),("Total pendiente con mora registrada",sum((f[-1] for f in filas),CERO))])
    # Un estado de cuenta permite el historial del estudiante, limitado al tipo habilitado;
    # no es un reporte global ni atribuye los cobros ajenos al cajero consultante.
    pagos = _pagos(actor, Inscripcion.objects.filter(pk=inscripcion.pk), {}, periodo=False, restringir_cajero=False)
    eventos = []
    for tipo, p in pagos:
        concepto = "Inscripción" if tipo == "INSCRIPCION" else p.mensualidad.get_mes_display()
        eventos.append((p.fecha_confirmacion, [_fecha(p.fecha_confirmacion), p.referencia, concepto, nombre_cajero(p.recibido_por), "Cobro", p.monto, "Vigente" if _vigente(p) else "Anulado"]))
        r = getattr(p, "reversion", None)
        if r:
            eventos.append((r.fecha_confirmacion, [_fecha(r.fecha_confirmacion), r.referencia, "Original: " + p.referencia, nombre_cajero(p.recibido_por), "Reversión administrativa", r.monto, "Sin devolución física automática"]))
    filas = [fila for _, fila in sorted(eventos, key=lambda evento: (evento[0], evento[1][1]), reverse=True)]
    resultado["secciones"].append(_seccion("Historial financiero", ["Fecha", "Referencia", "Concepto / original", "Cajero del cobro", "Movimiento", "Importe", "Condición"], filas))
    return resultado


def _pagos_eventos(actor,datos):
    if "EVENTO" not in tipos_autorizados(actor) or datos.get("tipo") not in (None,"","EVENTO"):return []
    qs=PagoEvento.objects.select_related("recibido_por","reversion","movimiento_caja","solicitud__evento")
    if datos.get("ciclo_escolar"):qs=qs.filter(solicitud__evento__ciclo=datos["ciclo_escolar"])
    academicas = {
        "oferta_original__" + campo: datos[campo]
        for campo in ("jornada", "nivel", "carrera", "grado") if datos.get(campo)
    }
    if academicas:
        # Todas las condiciones deben cumplirse en un mismo participante publicado.
        # EXISTS conserva una fila por pago, aunque varios hijos coincidan.
        participantes = ParticipanteEvento.objects.filter(
            solicitud_id=OuterRef("solicitud_id"), **academicas,
        )
        qs = qs.filter(Exists(participantes))
    qs=_fechas(qs,datos,"fecha_confirmacion")
    if not es_direccion_financiera(actor):qs=qs.filter(recibido_por=actor)
    elif datos.get("cajero"):qs=qs.filter(recibido_por=datos["cajero"])
    if qs.count()>LIMITE:raise ValidationError("Acota el reporte de eventos.")
    return [("EVENTO",p) for p in qs]
