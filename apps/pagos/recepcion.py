"""Revisión de importes sin escrituras y desglose común para una recepción."""
from decimal import Decimal
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from apps.academico.models import OfertaAcademica, TarifaAcademica
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.ingreso import CAMPOS_INGRESO, validar_formalizacion
from .mensual_models import MESES
from .mensual_services import _mes_habilitado
from .policy import puede_registrar_cobro, puede_registrar_mensualidad

SALT = 'csa-recepcion-inscripcion-v1'
SALT_CATALOGO = 'csa-tarifas-mostradas-v1'


def firmar_tarifas_mostradas(*, actor, token):
    """Firma las tarifas visibles al abrir el formulario, sin crear registros."""
    if not puede_registrar_cobro(actor):
        raise PermissionDenied
    ofertas = OfertaAcademica.objects.disponibles().select_related('ciclo_escolar').prefetch_related('tarifas')
    tarifas = {}
    for oferta in ofertas:
        tarifa = next((item for item in oferta.tarifas.all() if item.activo), None)
        if tarifa and tarifa.moneda == 'GTQ':
            tarifas[str(oferta.pk)] = {
                'tarifa': tarifa.pk, 'ciclo': oferta.ciclo_escolar_id,
                'inscripcion': str(tarifa.inscripcion), 'mensualidad': str(tarifa.mensualidad),
                'meses': list(oferta.ciclo_escolar.meses_mensualidad),
            }
    return signing.dumps({'version': 2, 'actor': actor.pk, 'token': str(token),
        'fecha': timezone.localdate().isoformat(), 'tarifas': tarifas}, salt=SALT_CATALOGO, compress=True)


def leer_tarifas_mostradas(firma, *, actor, token, revision, caducidad=1800):
    """Comprueba la tarifa vista para la oferta elegida; devuelve False para una firma antigua."""
    try:
        vista = signing.loads(firma, salt=SALT_CATALOGO, max_age=caducidad)
    except signing.BadSignature:
        return False
    try:
        tarifa = TarifaAcademica.objects.select_related('oferta__ciclo_escolar').get(pk=revision['tarifa'])
        prevista = vista['tarifas'][str(revision['oferta'])]
        actual = {'tarifa': tarifa.pk, 'ciclo': revision['ciclo'],
            'inscripcion': revision['inscripcion'], 'mensualidad': str(tarifa.mensualidad),
            'meses': list(tarifa.oferta.ciclo_escolar.meses_mensualidad)}
        campos = actual if caducidad is not None else {key: value for key, value in actual.items() if key != 'meses'}
        if vista['version'] != 2 or vista['actor'] != actor.pk or vista['token'] != str(token) or any(prevista.get(key) != value for key, value in campos.items()):
            raise ValueError
        if caducidad is not None and vista['fecha'] != timezone.localdate().isoformat():
            raise ValueError
    except (KeyError, ValueError, TypeError, TarifaAcademica.DoesNotExist) as error:
        raise ValidationError('La tarifa o el calendario cambiaron. Revisa el total actualizado y confirma nuevamente.') from error
    return True


def meses_validos(meses):
    if not isinstance(meses, (tuple, list)) or any(isinstance(m, bool) or str(m) not in {str(i) for i in range(1,11)} for m in meses):
        raise ValidationError('Selecciona únicamente meses de enero a octubre.')
    resultado = sorted(int(m) for m in meses)
    if len(resultado) != len(set(resultado)):
        raise ValidationError('No se permite repetir meses.')
    return resultado


def revisar_recepcion(*, actor, datos, token, meses=()):
    if not puede_registrar_cobro(actor):
        raise PermissionDenied
    meses = meses_validos(meses)
    if meses and not puede_registrar_mensualidad(actor):
        raise PermissionDenied('Tu cuenta no está habilitada para cobrar mensualidades.')
    oferta = OfertaAcademica.objects.disponibles().select_related('ciclo_escolar').filter(pk=getattr(datos.get('oferta'), 'pk', None)).first()
    tarifa = TarifaAcademica.objects.filter(oferta=oferta, activo=True).first() if oferta else None
    if not tarifa or tarifa.moneda != 'GTQ' or tarifa.inscripcion <= 0:
        raise ValidationError('La oferta y su tarifa vigente requieren revisión.')
    ciclo = oferta.ciclo_escolar
    if tuple(ciclo.meses_mensualidad) != tuple(range(1,11)):
        raise ValidationError('El calendario debe tener mensualidades de enero a octubre.')
    candidato = Inscripcion(oferta=oferta, ciclo_escolar=ciclo,
        estudia_en_colegio=datos.get('estudia_en_colegio', False),
        establecimiento_origen=datos.get('establecimiento_origen', ''),
        tipo_establecimiento=datos.get('tipo_establecimiento', ''),
        fecha_formalizacion=timezone.now(),
        **{c:datos[c] for c in CAMPOS_INGRESO if c in datos})
    from apps.inscripciones.traslados import resolver_verificacion
    verificacion=resolver_verificacion(datos,actor)
    if verificacion:
        candidato.referencia_verificacion_traslado=verificacion.referencia
        candidato.traslado_verificado_por=verificacion.verificado_por
        candidato.fecha_traslado=datos['fecha_traslado']
        candidato.inicio_ciclo_en_origen=datos['inicio_ciclo_en_origen']
    elif datos.get('referencia_verificacion_traslado'):
        from apps.core.permissions import has_institutional_permission
        if not has_institutional_permission(actor, 'usuarios.autorizar_correcciones_inscripcion'):
            raise PermissionDenied('El traslado requiere verificación administrativa autorizada.')
        candidato.traslado_verificado_por = actor
    validar_formalizacion(candidato)
    habilitados = [m for m, _ in MESES if _mes_habilitado(candidato, m)]
    if any(m not in habilitados for m in meses):
        raise ValidationError('Hay meses anteriores al ingreso que no están habilitados. Revisa la selección; Todo el año requiere los diez meses habilitados.')
    # Una inscripción nueva aún no tiene una beca interna aprobada. Las cuotas
    # nacen ahora: la regla de mora vigente prohíbe aplicación retroactiva.
    filas = [dict(mes=m, nombre=dict(MESES)[m], tarifa=str(tarifa.mensualidad),
                  descuento='0.00', principal=str(tarifa.mensualidad), mora='0.00') for m in meses]
    total_mensual = sum((Decimal(f['principal']) for f in filas), Decimal('0.00'))
    revision = dict(version=1, actor=actor.pk, token=str(token), oferta=oferta.pk, tarifa=tarifa.pk,
        ciclo=ciclo.pk, fecha=timezone.localdate().isoformat(), habilitados=habilitados,
        inscripcion=str(tarifa.inscripcion), mensualidades=filas, descuentos='0.00', mora='0.00',
        total_mensualidades=str(total_mensual), total=str(tarifa.inscripcion+total_mensual))
    return revision, signing.dumps(revision, salt=SALT, compress=True)


def leer_revision(firma, *, actor, token, meses, caducidad=1800):
    try:
        revision = signing.loads(firma, salt=SALT, max_age=caducidad)
        if revision['actor'] != actor.pk or revision['token'] != str(token) or [f['mes'] for f in revision['mensualidades']] != meses_validos(meses):
            raise ValueError
        return revision
    except (signing.BadSignature, ValueError, TypeError, KeyError) as error:
        raise ValidationError('Revisa el resumen actualizado antes de confirmar el efectivo total.') from error
