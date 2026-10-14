"""Expediente, inscripción y primer efectivo, con compensación de fotografía."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError, connection, models, transaction
from django.db.models import F

from apps.core.permissions import has_institutional_permission
from apps.inscripciones.models import Inscripcion
from apps.inscripciones.services import registrar_preinscripcion

from .models import PagoInscripcion
from .policy import puede_registrar_cobro
from .services import _token_validado, confirmar_pago


def registrar_inscripcion_con_pago(*, actor, datos, token_registro, monto, confirmado, observaciones=""):
    """Devuelve (inscripción, pago, creada); monto=None solicita el pago total.

    Un token que ya guardó una preinscripción sin dinero conserva esa acción;
    los cobros posteriores tienen su propio formulario y token de operación.
    Esta operación es una frontera de confirmación: no se admite envolverla
    en otra transacción de negocio que pueda revertir SQL después del retorno,
    dejando una fotografía fuera de la compensación del servicio.
    """
    if confirmado is not True:
        raise ValidationError("Confirma que recibiste el efectivo antes de registrar el cobro.")
    token = _token_validado(token_registro)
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
            previo = Inscripcion.objects.select_for_update().filter(token_registro=token).first()
            if previo is not None:
                if previo.registrado_por_id != actual.pk:
                    raise PermissionDenied
                if not PagoInscripcion.objects.filter(token_operacion=token, inscripcion=previo).exists():
                    raise ValidationError("Esta solicitud ya guardó una preinscripción. Registra el abono desde la ficha.")
                registro, creada = previo, False
            else:
                registro, creada = registrar_preinscripcion(actor=actual, datos=datos, token_registro=token)
                if creada and not datos.get("estudiante_existente"):
                    # Se conserva el objeto de archivo antes de refresh_from_db
                    # y antes de que una reversión retire al estudiante de SQL.
                    fotografia_nueva = registro.estudiante.fotografia
                if not creada and not PagoInscripcion.objects.filter(token_operacion=token, inscripcion=registro).exists():
                    raise ValidationError("Esta solicitud ya guardó una preinscripción. Registra el abono desde la ficha.")
            importe = registro.costo_inscripcion if monto is None else monto
            pago, _ = confirmar_pago(
                actor=actual, inscripcion=registro, monto=importe, token_operacion=token,
                confirmado=confirmado, observaciones=observaciones,
            )
            registro.refresh_from_db()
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
