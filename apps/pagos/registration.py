"""Expediente, inscripción y primer efectivo, con compensación de fotografía."""

import uuid
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError, connection, models, transaction
from django.db.models import F

from apps.core.permissions import has_institutional_permission
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.services import _registrar_expediente

from .models import PagoInscripcion
from .policy import puede_registrar_cobro, puede_registrar_mensualidad
from .services import _token_validado, confirmar_pago
from .recepcion import revisar_recepcion, leer_revision, leer_tarifas_mostradas, meses_validos
from .recepcion_models import RecepcionInscripcion


def registrar_inscripcion_con_pago(*, actor, datos, token_registro, monto=None, confirmado, observaciones="", meses=(), revision="", documentos_confirmados=(), credenciales_salida=None):
    """Devuelve (inscripción, pago, creada); monto=None solicita el pago total.

    Un token repetido solo recupera una recepción pagada y coherente.
    Esta operación es una frontera de confirmación: no se admite envolverla
    en otra transacción de negocio que pueda revertir SQL después del retorno,
    dejando una fotografía fuera de la compensación del servicio.
    """
    if confirmado is not True:
        raise ValidationError("Confirma que recibiste el efectivo antes de registrar el cobro.")
    token = _token_validado(token_registro)
    meses = meses_validos(meses)
    from apps.documentacion.services import normalizar_seleccion_inicial
    seleccion_documental = normalizar_seleccion_inicial(documentos_confirmados)
    fotografia_nueva = None
    try:
        with transaction.atomic(durable=True):
            from .caja_services import bloquear_caja_institucional

            bloquear_caja_institucional()
            if connection.vendor == "sqlite":
                # Adquiere el bloqueo de escritor incluso cuando todavía no
                # existe una inscripción con este token.
                models.QuerySet(model=Inscripcion).filter(token_registro=token).update(estado=F("estado"))
            actual = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
            if actual is None or not puede_registrar_cobro(actual) or not has_institutional_permission(actual, "usuarios.registrar_preinscripciones"):
                raise PermissionDenied
            if meses and not puede_registrar_mensualidad(actual):
                raise PermissionDenied
            previo = Inscripcion.objects.select_for_update().filter(token_registro=token).first()
            if previo is not None:
                if previo.registrado_por_id != actual.pk:
                    raise PermissionDenied
                recibo = RecepcionInscripcion.objects.select_related('pago_inscripcion').filter(pago_inscripcion__token_operacion=token).first()
                if recibo and recibo.detalle.get('documentos_confirmados', []) != seleccion_documental:
                    raise ValidationError('La selección documental no coincide con esta operación. Consulta el expediente.')
                if recibo and leer_tarifas_mostradas(revision, actor=actual, token=token, revision=recibo.revision, caducidad=None):
                    revisada = recibo.revision
                    if [fila['mes'] for fila in revisada['mensualidades']] != meses:
                        raise ValidationError('La selección mensual no coincide con esta operación.')
                else:
                    revisada = leer_revision(revision, actor=actual, token=token, meses=meses, caducidad=None)
                if not recibo or recibo.revision != revisada or recibo.pago_inscripcion.observaciones != observaciones.strip() or (monto is not None and Decimal(str(monto)) != recibo.pago_inscripcion.monto):
                    raise ValidationError("La solicitud ya tiene un resultado diferente. Consulta su comprobante o regulariza el expediente desde la ficha.")
                return previo, recibo.pago_inscripcion, False
            else:
                vigente, _ = revisar_recepcion(actor=actual, datos=datos, token=token, meses=meses)
                revisada = vigente if leer_tarifas_mostradas(revision, actor=actual, token=token, revision=vigente) else leer_revision(revision, actor=actual, token=token, meses=meses)
                if vigente != revisada:
                    raise ValidationError('Los importes o el calendario cambiaron. Revisa el nuevo resumen y confirma nuevamente.')
                from .caja_services import jornada_para_cobro
                from django.utils import timezone
                jornada_para_cobro(actor=actual, fecha=timezone.now())
                registro, creada = _registrar_expediente(actor=actual, datos=datos, token_registro=token,
                                                        pago_integrado=True)
                if creada and seleccion_documental:
                    from apps.documentacion.services import confirmar_documentos_inscripcion
                    confirmar_documentos_inscripcion(actor=actual, inscripcion=registro,
                        requisitos=seleccion_documental, token_operacion=token)
                if creada and not datos.get("estudiante_existente"):
                    # Se conserva el objeto de archivo antes de refresh_from_db
                    # y antes de que una reversión retire al estudiante de SQL.
                    fotografia_nueva = registro.estudiante.fotografia
                if not creada and not PagoInscripcion.objects.filter(token_operacion=token, inscripcion=registro).exists():
                    raise ValidationError("Esta solicitud no corresponde a una inscripción pagada. Revisa el expediente.")
            importe = registro.costo_inscripcion if monto is None else monto
            pago, _ = confirmar_pago(
                actor=actual, inscripcion=registro, monto=importe, token_operacion=token,
                confirmado=confirmado, observaciones=observaciones, alta_integrada=creada,
            )
            from .mensual_models import Mensualidad
            from .mensual_services import confirmar_pago_mensualidad, resumen_mensualidad
            detalle = []
            for fila in revisada['mensualidades']:
                cuota = Mensualidad.objects.get(inscripcion=registro, mes=fila['mes'])
                resumen = resumen_mensualidad(cuota)
                mora = resumen['mora_pendiente'] + resumen['mora_estimada']
                if (str(resumen['saldo']), str(resumen['descuento_beca']), str(mora)) != (fila['principal'], fila['descuento'], fila['mora']):
                    raise ValidationError('El importe mensual cambió. Revisa nuevamente el resumen.')
                if resumen['saldo'] + mora > 0:
                    mensual, _ = confirmar_pago_mensualidad(actor=actual, mensualidad=cuota,
                        monto=resumen['saldo'], monto_mora=mora, confirmar_mora=True, confirmado=True,
                        token_operacion=uuid.uuid5(token, 'mensualidad:'+str(cuota.mes)), observaciones=observaciones)
                    detalle.append({**fila, 'referencia':mensual.referencia, 'identificador':str(mensual.identificador), 'recibido':str(mensual.monto)})
                else:
                    detalle.append({**fila, 'referencia':'Cubierta por beca interna', 'identificador':'', 'recibido':'0.00'})
            total = pago.monto + sum((Decimal(f['recibido']) for f in detalle), Decimal('0.00'))
            if total != Decimal(revisada['total']):
                raise ValidationError('El desglose no coincide con el efectivo confirmado.')
            from .caja_models import MovimientoCaja
            fisico = sum(MovimientoCaja.objects.filter(pago_inscripcion=pago).values_list('monto',flat=True), Decimal('0.00'))
            for fila in detalle:
                if fila['identificador']:
                    fisico += sum(MovimientoCaja.objects.filter(pago_mensualidad__identificador=fila['identificador']).values_list('monto',flat=True), Decimal('0.00'))
            if fisico != total:
                raise ValidationError('Los movimientos físicos no coinciden con la recepción.')
            RecepcionInscripcion.objects.create(pago_inscripcion=pago, revision=revisada,
                detalle={'mensualidades':detalle, 'total':str(total), 'referencia':pago.referencia,
                    'documentos_confirmados':seleccion_documental})
            from apps.usuarios.familia_services import cuentas_de_inscripcion
            entrega = cuentas_de_inscripcion(inscripcion=registro, actor=actual)
            registro.refresh_from_db()
            if credenciales_salida is not None:
                credenciales_salida.update(entrega)
            return registro, pago, creada
    except Exception as error:
        if fotografia_nueva and fotografia_nueva._committed:
            try:
                fotografia_nueva.storage.delete(fotografia_nueva.name)
            except OSError:
                pass
        if isinstance(error, OperationalError) and connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ValidationError("Hay otra operación en curso. Espera unos segundos y reenvía la misma solicitud.") from error
        raise
