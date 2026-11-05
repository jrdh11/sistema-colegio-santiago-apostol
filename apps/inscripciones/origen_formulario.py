"""Adaptación de captura; no infiere antecedentes ni cambia el calendario."""
from uuid import UUID


def simplificar_origen(datos, estudiante=None):
    datos = datos.copy()
    reingreso = str(datos.get('estudia_en_colegio', '')).lower() not in ('', 'false', '0', 'none')
    codigo = datos.get('verificacion_traslado')
    datos['tipo_ingreso'] = ('REINGRESO' if reingreso else 'TRASLADO' if codigo
                             else 'NUEVO_ESTUDIOS' if datos.get('establecimiento_origen', '').strip()
                             else 'PRIMER_INGRESO')
    datos['curso_grado_anterior'] = ''
    datos['curso_preparatoria'] = ''
    personal = estudiante.codigo_personal if estudiante else datos.get('codigo_personal', '').strip()
    datos['dispone_codigo_personal'] = 'true' if personal else ''
    datos['observaciones'] = ''
    datos['inicio_ciclo_en_origen'] = ''
    datos['fecha_traslado'] = ''
    datos['referencia_verificacion_traslado'] = ''
    if codigo and not reingreso:
        from .traslado_models import VerificacionTraslado
        try:
            verificacion = VerificacionTraslado.objects.filter(identificador=UUID(str(codigo))).first()
        except (ValueError, TypeError, AttributeError):
            verificacion = None
        if verificacion:
            # La validación posterior comprueba actor, identidad, oferta y uso único.
            datos['fecha_traslado'] = verificacion.datos['fecha_traslado']
            datos['inicio_ciclo_en_origen'] = 'on'
    return datos
