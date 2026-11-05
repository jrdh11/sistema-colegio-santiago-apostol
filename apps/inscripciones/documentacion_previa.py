"""Lista informativa de la matriz vigente; ninguna recepción ni escritura."""
from django import forms
from django.core.exceptions import ValidationError
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from apps.core.permissions import institutional_permission_required
from .forms import ofertas_disponibles
from .models import Inscripcion


def requisitos_previos(oferta, datos):
    from apps.documentacion.services import _requisitos_aplicables
    from apps.documentacion.matriz_2027 import resolver_aplicabilidad
    reingreso = bool(datos.get('estudia_en_colegio'))
    tipo = ('REINGRESO' if reingreso else 'TRASLADO' if datos.get('traslado')
            else 'NUEVO_ESTUDIOS' if datos.get('establecimiento_origen') else 'PRIMER_INGRESO')
    candidato = Inscripcion(oferta=oferta, ciclo_escolar=oferta.ciclo_escolar,
        tipo_ingreso=tipo, estudia_en_colegio=reingreso,
        curso_grado_anterior=None, curso_preparatoria=None,
        dispone_codigo_personal=True if datos.get('codigo_disponible') else None)
    resultado = []
    for requisito in _requisitos_aplicables(candidato):
        aplicabilidad, motivo = resolver_aplicabilidad(candidato, requisito)
        resultado.append({'id': requisito.pk, 'nombre': requisito.tipo_documento.nombre,
            'seleccionable': aplicabilidad in ('EXIGIDO', 'CONDICIONAL'),
            'aplicabilidad': aplicabilidad,
            'estado': 'Pendiente de definir requisito' if aplicabilidad == 'POR_DEFINIR'
                else 'No corresponde' if aplicabilidad == 'NO_APLICA'
                else 'Por verificar en archivo' if reingreso else 'Por entregar'})
    return resultado


class ConsultaDocumental(forms.Form):
    oferta = forms.ModelChoiceField(queryset=ofertas_disponibles())
    estudia_en_colegio = forms.BooleanField(required=False)
    establecimiento_origen = forms.CharField(required=False, max_length=255)
    codigo_disponible = forms.BooleanField(required=False)
    traslado = forms.BooleanField(required=False)


@institutional_permission_required('usuarios.registrar_preinscripciones')
@never_cache
@require_GET
def previa(request):
    from apps.documentacion.policy import puede_registrar_documentacion

    form = ConsultaDocumental(request.GET)
    if any(k not in form.fields or len(request.GET.getlist(k)) != 1 for k in request.GET) or not form.is_valid():
        return render(request, 'inscripciones/includes/documentacion_previa.html', {'error_documental': 'Selecciona una oferta válida.'}, status=400)
    try:
        filas = requisitos_previos(form.cleaned_data['oferta'], form.cleaned_data)
    except ValidationError:
        return render(request, 'inscripciones/includes/documentacion_previa.html', {'error_documental': 'La configuración documental requiere revisión.'}, status=400)
    return render(request, 'inscripciones/includes/documentacion_previa.html', {
        'documentacion_previa': filas,
        'puede_confirmar_documentos': puede_registrar_documentacion(request.user),
    })
