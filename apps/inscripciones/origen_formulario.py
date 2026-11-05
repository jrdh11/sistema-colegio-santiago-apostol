"""Adapta las casillas visibles sin inventar antecedentes escolares."""

from apps.academico.models import OfertaAcademica
from .ingreso import es_prekinder, permite_primer_ingreso


def marcado(valor):
    return str(valor or "").lower() not in ("", "false", "0", "none")


def simplificar_origen(datos, estudiante=None):
    datos = datos.copy()
    try:
        oferta_id = int(datos.get('oferta') or 0)
    except (TypeError, ValueError):
        oferta_id = 0
    oferta = OfertaAcademica.objects.select_related('nivel', 'grado').filter(pk=oferta_id).first()
    prekinder = es_prekinder(oferta)
    primer_ingreso = marcado(datos.get('primer_ingreso_escolar'))
    traslado = marcado(datos.get('es_traslado')) or bool(datos.get('verificacion_traslado'))
    reingreso = marcado(datos.get('estudia_en_colegio'))
    if prekinder:
        reingreso = False
        traslado = False
        datos['estudia_en_colegio'] = ''
        datos['es_traslado'] = ''
        datos['establecimiento_origen'] = ''
        datos['tipo_establecimiento'] = ''
        datos['verificacion_traslado'] = ''

    datos['tipo_ingreso'] = ('PRIMER_INGRESO' if (prekinder or (primer_ingreso and permite_primer_ingreso(oferta)))
                             else 'TRASLADO' if traslado else 'REINGRESO' if reingreso else 'NUEVO_ESTUDIOS')
    datos['curso_grado_anterior'] = 'false' if prekinder or primer_ingreso else ''
    datos['curso_preparatoria'] = 'false' if prekinder or primer_ingreso else ''
    personal = estudiante.codigo_personal if estudiante else datos.get('codigo_personal', '').strip()
    datos['dispone_codigo_personal'] = 'true' if personal else ''
    datos['observaciones'] = ''
    if not datos.get('verificacion_traslado'):
        datos['inicio_ciclo_en_origen'] = ''
        datos['fecha_traslado'] = ''
        datos['referencia_verificacion_traslado'] = ''
    return datos
