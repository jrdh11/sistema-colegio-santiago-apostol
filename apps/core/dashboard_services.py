"""Indicadores del panel existente; autorización antes de consultar cada ámbito."""

from urllib.parse import urlencode
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Count, Q, Sum
from django.http import QueryDict
from django.urls import reverse
from django.utils import timezone

from apps.academico.models import CicloEscolar
from apps.inscripciones.reportes import FiltrosReporteForm, consulta_reporte, graficos_inscritos, puede_consultar_reportes, resumen_reporte
from apps.pagos.anulacion_models import ReversionPago
from apps.pagos.caja_models import ArqueoCaja, JornadaCaja, MovimientoCaja
from apps.pagos.caja_policy import puede_consultar_caja
from apps.pagos.caja_services import jornadas_visibles
from apps.pagos.custodia_models import OperacionConteoCaja
from apps.pagos.indicadores import centavos, importe, resumen_financiero_ciclo
from apps.pagos.reportes_financieros import es_direccion_financiera, puede_ver_reportes_financieros

from .constants import SCHOOL_YEAR
from .identidad_policy import puede_configurar_identidad


class CicloDashboardForm(forms.Form):
    ciclo_escolar = forms.ModelChoiceField(label="Ciclo escolar", queryset=CicloEscolar.objects.none(), empty_label=None)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ciclo_escolar"].queryset = CicloEscolar.objects.order_by("-anio")
        self.fields["ciclo_escolar"].widget.attrs["class"] = "form-select"

    def clean(self):
        datos = super().clean()
        if set(self.data) - {"ciclo_escolar"} or any(len(self.data.getlist(n)) != 1 for n in self.data if hasattr(self.data, "getlist")):
            raise ValidationError("Selecciona únicamente un ciclo escolar válido.")
        return datos


def _caja(actor):
    if not puede_consultar_caja(actor):
        return None
    visibles = jornadas_visibles(actor)
    jornada = visibles.filter(estado__in=("ABIERTA", "EN_ARQUEO")).order_by("-fecha_apertura", "-pk").first()
    activa = jornada is not None
    financiero = es_direccion_financiera(actor)
    if not activa:
        jornada = visibles.order_by("-fecha_apertura", "-pk").first()
    resultado = {"estado": jornada.get_estado_display() if jornada else "Sin jornada", "activa": activa, "jornada": jornada}
    if jornada:
        arqueo = ArqueoCaja.objects.filter(jornada=jornada).order_by("-version").values("fecha", "diferencia").first()
        control = OperacionConteoCaja.objects.filter(jornada=jornada, tipo="CONTROL", estado="CONFIRMADA").order_by("-fecha_cierre", "-pk").values("fecha_cierre", "diferencia", "corte").first()
        ultimos = ([{"tipo": "Arqueo de cierre", "fecha": arqueo["fecha"]}] if arqueo else []) + ([{"tipo": "Arqueo sorpresivo" if control["corte"].get("finalidad") == "SORPRESIVO" else "Control intermedio", "fecha": control["fecha_cierre"]}] if control else [])
        resultado["ultimo"] = max(ultimos, key=lambda item: item["fecha"]) if ultimos else None
        resultado["fuera_fecha"] = activa and jornada.fecha_operativa != timezone.localdate()
        if financiero:
            resultado["cierre_con_incidencias"] = bool(jornada.estado == "CERRADA" and (jornada.confirmar_incidencias or jornada.arqueo_cierre.diferencia != 0))
            resultado["arqueo_con_diferencia"] = bool(jornada.estado == "EN_ARQUEO" and arqueo and arqueo["diferencia"] != 0)
            resultado["control_con_diferencia"] = bool(activa and control and control["diferencia"] != 0)
    if financiero:
        resultado["cierres_con_incidencias"] = JornadaCaja.objects.filter(
            estado="CERRADA", resumen_cierre__modalidad_cierre="AUTONOMO",
        ).filter(Q(confirmar_incidencias=True) | ~Q(arqueo_cierre__diferencia=0)).count()
        # Todas las reversiones siguen sin tratamiento físico en la política actual.
        # No filtrar por ciclo: es una incidencia institucional, no ingreso del ciclo.
        reversiones = ReversionPago.objects.aggregate(cantidad=Count("pk"), monto=Sum(centavos("monto")))
        from apps.pagos.evento_models import ReversionEvento
        eventos = ReversionEvento.objects.aggregate(cantidad=Count("pk"), monto=Sum(centavos("monto")))
        resultado["anulaciones"] = {"cantidad": reversiones["cantidad"]+eventos["cantidad"], "monto": importe(reversiones["monto"])+importe(eventos["monto"])}
    return resultado


def _academico(actor, ciclo):
    parametros = QueryDict(mutable=True); parametros["ciclo_escolar"] = str(ciclo.pk)
    registros = consulta_reporte(actor=actor, filtros=FiltrosReporteForm(parametros))
    resumen = resumen_reporte(registros, distribuir=("jornada", "nivel"))
    documentacion = registros.aggregate(
        completos=Count("pk", filter=Q(estado_documental="COMPLETA")),
        pendientes=Count("pk", filter=Q(estado_documental="PENDIENTE")),
        sin_configurar=Count("pk", filter=Q(estado_documental="SIN_CONFIGURAR")),
    )
    graficos = {grafico["titulo"]: grafico["filas"] for grafico in graficos_inscritos(registros)["graficos"]}

    def filas_visibles(titulo, nombres):
        filas = graficos.get(titulo, [])
        por_nombre = {fila["nombre"]: fila for fila in filas}
        return [por_nombre.get(nombre, {"nombre": nombre, "total": 0, "porcentaje": 0}) for nombre in nombres] + [
            fila for fila in filas if fila["nombre"] not in nombres
        ]

    return resumen, documentacion, {
        "niveles": filas_visibles("Nivel", ("Preprimaria", "Primaria", "Básico", "Diversificado")),
        "jornadas": filas_visibles("Jornada", ("Matutina", "Vespertina")),
    }


def _accesos(actor, ciclo, financiero, finanzas_visibles, caja_visible):
    parametros = {"ciclo_escolar": str(ciclo.pk)} if ciclo else {}
    query = "?" + urlencode(parametros) if parametros else ""
    # El llamador ya comprobó acceso académico y cada ámbito contra la cuenta actual.
    accesos = [("Inscripciones", reverse("inscripciones:listado") + query), ("Reportes de inscripciones", reverse("inscripciones:reportes") + query)]
    if finanzas_visibles:
        accesos += [("Pagos por expediente", reverse("inscripciones:listado") + query),
                    ("Reportes financieros" if financiero else "Mis cobros", reverse("pagos:finanzas", kwargs={"apartado": "recaudacion" if financiero else "cajeros"}) + query)]
    if caja_visible:
        accesos.append(("Caja General", reverse("pagos:caja_estado")))
    if puede_configurar_identidad(actor):
        accesos.append(("Configuración institucional", reverse("core:configuracion_institucional")))
    return accesos


def _recaudacion_propia_hoy(actor):
    # La reversión administrativa no retira efectivo: las entradas físicas
    # siguen siendo cobros recibidos, sin sumar retiros ni fondo inicial.
    return MovimientoCaja.objects.filter(
        recibido_por_id=actor.pk, jornada__fecha_operativa=timezone.localdate(), tipo_retiro="",
    ).aggregate(total=Sum("monto"))["total"] or Decimal("0.00")


def indicadores_dashboard(*, actor, parametros):
    actual = get_user_model().objects.filter(pk=getattr(actor, "pk", None)).first()
    # El docente, la cuenta técnica y cuentas sin alcance conservan su panel previo.
    if actual is None or not puede_consultar_reportes(actual):
        return None
    ciclos = list(CicloEscolar.objects.order_by("-anio"))
    datos = parametros.copy()
    if "ciclo_escolar" not in datos and ciclos:
        inicial = next((c for c in ciclos if c.anio == SCHOOL_YEAR), ciclos[0])
        datos["ciclo_escolar"] = str(inicial.pk)
    form = CicloDashboardForm(datos)
    ciclo = form.cleaned_data["ciclo_escolar"] if form.is_valid() else None
    financiero = es_direccion_financiera(actual)
    finanzas_visibles = financiero or puede_ver_reportes_financieros(actual)
    caja = _caja(actual)
    resultado = {"form": form, "ciclo": ciclo, "sin_ciclos": not ciclos, "caja": caja,
                 "accesos": _accesos(actual, ciclo, financiero, finanzas_visibles, caja is not None)}
    if finanzas_visibles and not financiero:
        resultado["finanzas"] = {
            "propia": True, "resumen": [("Mi recaudación de hoy", _recaudacion_propia_hoy(actual))],
        }
    if ciclo is None:
        return resultado
    resultado["academico"], resultado["documentacion"], resultado["graficos"] = _academico(actual, ciclo)
    if financiero:
        try:
            finanzas = resumen_financiero_ciclo(actor=actual, ciclo=ciclo, propio=not financiero)
        except ValidationError as error:
            resultado["error_financiero"] = " ".join(error.messages)
        else:
            recaudacion = finanzas["recaudacion"]
            resultado["finanzas"] = {
                "propia": not financiero, "cantidad": finanzas["cantidad"],
                "resumen": [("Neto académico propio" if not financiero else "Neto académico vigente", recaudacion["Neto académico vigente"])],
                "tarjetas": [(etiqueta, recaudacion[clave]) for tipo, etiqueta, clave in (
                    ("INSCRIPCION", "Inscripciones recibidas", "Inscripciones"),
                    ("MENSUALIDAD", "Mensualidades recibidas", "Mensualidades"),
                    ("EVENTO", "Cuotas extraordinarias / eventos", "Cuotas extraordinarias / eventos"),
                ) if tipo in finanzas["tipos"]] + [("Neto académico propio" if not financiero else "Neto académico vigente", recaudacion["Neto académico vigente"])],
            }
            if recaudacion.get("Mora"):
                resultado["finanzas"]["tarjetas"].append(("Mora recibida",recaudacion["Mora"]))
            if financiero:
                resultado["finanzas"]["tarjetas"].append(("Mensualidades pendientes", finanzas["saldo_mensualidades"]))
                resultado["finanzas"]["resumen"].append(("Mensualidades pendientes", finanzas["saldo_mensualidades"]))
    return resultado
