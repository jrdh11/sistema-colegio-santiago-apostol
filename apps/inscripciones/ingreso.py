"""Procedencia explícita y formalización conforme al ciclo; no modifica historia."""
from zoneinfo import ZoneInfo
from django.core.exceptions import ValidationError
from django.utils import timezone

CAMPOS_INGRESO = (
    "tipo_ingreso", "curso_grado_anterior", "curso_preparatoria", "dispone_codigo_personal",
    "inicio_ciclo_en_origen", "fecha_traslado", "referencia_verificacion_traslado",
)

def fecha_local():
    return timezone.localdate(timezone=ZoneInfo("America/Guatemala"))


def es_prekinder(oferta):
    return bool(oferta and oferta.nivel.codigo == "preprimaria" and oferta.grado.codigo == "prekinder")


def permite_primer_ingreso(oferta):
    if not oferta:
        return False
    return (oferta.nivel.codigo == "preprimaria" and oferta.grado.codigo in ("kinder", "preparatoria")) or (
        oferta.nivel.codigo == "primaria" and oferta.grado.codigo == "primero"
    )

def validar_procedencia(registro):
    tipo = registro.tipo_ingreso
    tipos = registro.TipoIngreso
    errores = {}
    if tipo == tipos.PENDIENTE:
        return  # Históricos sin inferir; no habilita formalizaciones nuevas.
    if tipo not in tipos.values:
        errores["tipo_ingreso"] = "Selecciona una modalidad de ingreso válida."
    if (tipo == tipos.REINGRESO and not registro.estudia_en_colegio) or (
        registro.estudia_en_colegio and tipo not in (tipos.REINGRESO, tipos.TRASLADO)
    ):
        errores["tipo_ingreso"] = "La procedencia no coincide con haber estudiado el año anterior en este colegio."
    if tipo == tipos.PRIMER_INGRESO:
        if registro.estudia_en_colegio or registro.curso_grado_anterior is True or registro.curso_preparatoria is True or registro.establecimiento_origen:
            errores["tipo_ingreso"] = "Primer ingreso sin estudios anteriores no admite estudios ni establecimiento anteriores."
    if tipo in (tipos.NUEVO_ESTUDIOS, tipos.TRASLADO) and (not registro.establecimiento_origen or not registro.tipo_establecimiento):
        errores["establecimiento_origen"] = "Registra el establecimiento de procedencia y su tipo."
    if tipo == tipos.TRASLADO:
        from .models import COLEGIO
        if registro.establecimiento_origen.casefold().strip() == COLEGIO.casefold():
            errores["establecimiento_origen"] = "El traslado debe proceder de otro establecimiento."
        if not registro.inicio_ciclo_en_origen:
            errores["inicio_ciclo_en_origen"] = "Confirma que inició este mismo ciclo en el establecimiento de origen."
        fecha = registro.fecha_traslado
        ciclo = registro.ciclo_escolar
        if not fecha or fecha.year != ciclo.anio or fecha > fecha_local():
            errores["fecha_traslado"] = "Indica la fecha efectiva del traslado dentro del ciclo actual, sin fechas futuras."
        elif ciclo.fecha_inicio and fecha < ciclo.fecha_inicio:
            errores["fecha_traslado"] = "El traslado no puede ser anterior al inicio del ciclo."
    elif registro.inicio_ciclo_en_origen or registro.fecha_traslado or registro.referencia_verificacion_traslado or registro.traslado_verificado_por_id:
        errores["tipo_ingreso"] = "Los datos de traslado solo corresponden a esa modalidad."
    if registro.estudiante_id and registro.dispone_codigo_personal is False and registro.estudiante.codigo_personal:
        errores["dispone_codigo_personal"] = "El expediente ya tiene código personal registrado."
    if errores:
        raise ValidationError(errores)

def validar_formalizacion(registro, *, hoy=None):
    if registro.estado != registro.Estado.PREINSCRITO:
        return  # Los abonos posteriores conservan la formalización histórica.
    validar_procedencia(registro)
    if registro.tipo_ingreso == registro.TipoIngreso.PENDIENTE:
        raise ValidationError("Revisa y clasifica la procedencia antes de formalizar la inscripción.")
    hoy = hoy or fecha_local()
    # Reconsulta la configuración vigente; no confía en una instancia enviada por el cliente.
    from apps.academico.models import CicloEscolar
    ciclo = CicloEscolar.objects.get(pk=registro.ciclo_escolar_id)
    if registro.tipo_ingreso == registro.TipoIngreso.TRASLADO:
        if not registro.traslado_verificado_por_id or not registro.referencia_verificacion_traslado.strip():
            raise ValidationError("El traslado requiere verificación administrativa y referencia del calendario aplicable.")
        if ciclo.fecha_fin and (hoy > ciclo.fecha_fin or registro.fecha_traslado > ciclo.fecha_fin):
            raise ValidationError("El traslado está fuera de las fechas del ciclo escolar.")
        if ciclo.fecha_limite_traslado and (hoy > ciclo.fecha_limite_traslado or registro.fecha_traslado > ciclo.fecha_limite_traslado):
            raise ValidationError("El traslado está fuera del calendario institucional configurado.")
        return
    if ciclo.fecha_limite_ordinaria and hoy > ciclo.fecha_limite_ordinaria:
        raise ValidationError("La fecha límite de inscripción ordinaria ha vencido. Solo puede formalizarse un traslado válido y verificado.")
