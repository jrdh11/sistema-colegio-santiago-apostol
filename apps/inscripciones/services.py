"""Escritura institucional única y atómica; no formaliza ni registra pagos."""

import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, transaction, models

from apps.academico.models import OfertaAcademica, TarifaAcademica
from apps.core.permissions import has_institutional_permission
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado, Familia, FamiliaEncargado, FamiliaEstudiante

from .constants import STUDENT_FIELDS
from .models import Inscripcion
from .ingreso import CAMPOS_INGRESO


def registrar_preinscripcion(*, actor, datos, token_registro):
    raise ValidationError("Las nuevas inscripciones requieren pago completo. Utiliza Inscribir y registrar pago.")


def _registrar_expediente(*, actor, datos, token_registro, pago_integrado=False, historico_pruebas=False):
    """Devuelve (inscripción, creada); repetir un token propio no vuelve a escribir.

    Las vistas deben comprobar además que el token fue emitido para la sesión.
    La restricción UNIQUE en SQLite es la última barrera ante envíos simultáneos.
    """
    if historico_pruebas and pago_integrado:
        raise ValidationError("Selecciona un único procedimiento de registro.")
    if historico_pruebas:
        nombre = str(connection.settings_dict["NAME"])
        if connection.vendor != "sqlite" or not (nombre == ":memory:" or "mode=memory" in nombre):
            raise ValidationError("El registro histórico ficticio solo puede prepararse en SQLite de pruebas en memoria.")
    elif not pago_integrado:
        raise ValidationError("El expediente nuevo requiere la inscripción con pago completo.")
    if not connection.in_atomic_block:
        raise ValidationError("El expediente nuevo debe formar parte de la recepción atómica de efectivo.")
    if not has_institutional_permission(actor, "usuarios.registrar_preinscripciones"):
        raise PermissionDenied
    try:
        token_registro = uuid.UUID(str(token_registro))
    except (TypeError, ValueError, AttributeError) as error:
        raise ValidationError("La solicitud de registro no es válida.") from error
    anterior = Inscripcion.objects.filter(token_registro=token_registro).first()
    if anterior:
        if anterior.registrado_por_id != actor.pk:
            raise PermissionDenied
        return anterior, False
    estudiante_nuevo = None
    try:
        with transaction.atomic():
            # Una solicitud repetida puede haber concluido mientras se comprobaba.
            anterior = Inscripcion.objects.filter(token_registro=token_registro).first()
            if anterior:
                if anterior.registrado_por_id != actor.pk:
                    raise PermissionDenied
                return anterior, False
            oferta_datos = datos.get("oferta")
            oferta_id = getattr(oferta_datos, "pk", None)
            oferta = OfertaAcademica.objects.disponibles().select_for_update(of=("self",)).filter(pk=oferta_id).first()
            if oferta is None:
                raise ValidationError({"oferta": "Selecciona una oferta disponible del ciclo escolar."})
            tarifa = TarifaAcademica.objects.select_for_update(of=("self",)).filter(
                oferta=oferta, activo=True,
            ).order_by("pk").first()
            if tarifa is None:
                raise ValidationError({"oferta": "La oferta no tiene una tarifa vigente."})
            expediente = datos.get("estudiante_existente")
            if expediente:
                if datos.get("encargado_seleccion"):
                    raise ValidationError("El expediente existente conserva su encargado principal.")
                if not has_institutional_permission(actor, "usuarios.consultar_inscripciones"):
                    raise PermissionDenied
                estudiante = Estudiante.objects.select_for_update().filter(numero_expediente=expediente).first()
                if estudiante is None:
                    raise ValidationError("El expediente seleccionado no existe.")
                if not estudiante.encargados.filter(principal=True).exists():
                    raise ValidationError("El expediente debe contar con un encargado principal.")
            else:
                valores = {name: datos[name] for name in STUDENT_FIELDS if name in datos}
                estudiante_nuevo = Estudiante(**valores)
                estudiante_nuevo.full_clean()
                if Estudiante.objects.filter(nombres__iexact=estudiante_nuevo.nombres, apellidos__iexact=estudiante_nuevo.apellidos, fecha_nacimiento=estudiante_nuevo.fecha_nacimiento).exists() and not datos.get("confirmar_nuevo"):
                    raise ValidationError({"confirmar_nuevo": "Hay un posible expediente coincidente. Revisa antes de crear uno nuevo."})
                estudiante_nuevo.save()
                estudiante = estudiante_nuevo
                if datos.get("sire_seleccion"):
                    from apps.estudiantes.sire import validar_seleccion
                    from apps.estudiantes.models import RegistroSIRE
                    antecedente = validar_seleccion(actor=actor, seleccion=datos["sire_seleccion"],
                        token=token_registro, datos=datos)
                    if models.QuerySet(model=RegistroSIRE).filter(pk=antecedente.pk, estudiante__isnull=True).update(estudiante=estudiante) != 1:
                        raise ValidationError("El antecedente SIRE ya fue utilizado.")
                if datos.get("encargado_seleccion"):
                    from .encargados import validar_encargado
                    encargado = validar_encargado(actor=actor, seleccion=datos["encargado_seleccion"],
                                                   token_registro=token_registro, datos=datos)
                    if not encargado.cui and not historico_pruebas:
                        raise ValidationError({"encargado_seleccion": "Este encargado no tiene CUI registrado. Debe completarse mediante el procedimiento autorizado antes de inscribir."})
                else:
                    if not datos.get("encargado_cui") and not historico_pruebas:
                        raise ValidationError({"encargado_cui": "Introduce el CUI del encargado antes de inscribir."})
                    encargado = Encargado.objects.create(
                        nombre_completo=datos.get("encargado_nombre_completo", ""),
                        nombres=datos.get("encargado_nombres", ""), apellidos=datos.get("encargado_apellidos", ""),
                        primer_apellido=datos.get("encargado_primer_apellido", ""), segundo_apellido=datos.get("encargado_segundo_apellido", ""),
                        cui=datos.get("encargado_cui"),
                        telefono=datos.get("encargado_telefono", ""), telefono_alternativo=datos.get("encargado_telefono_alternativo", ""),
                    )
                EstudianteEncargado.objects.create(
                    estudiante=estudiante, encargado=encargado, principal=True,
                    parentesco=datos.get("parentesco", ""), especificacion_parentesco=datos.get("especificacion_parentesco", ""),
                )
            familia = datos.get("familia")
            if familia:
                if not FamiliaEncargado.objects.filter(familia=familia, encargado=estudiante.encargado_principal.encargado).exists():
                    raise ValidationError({"familia": "Selecciona una familia vinculada al encargado principal."})
            else:
                familia = Familia.objects.create(creada_por=actor)
                FamiliaEncargado.objects.create(familia=familia, encargado=estudiante.encargado_principal.encargado, vinculada_por=actor)
            FamiliaEstudiante.objects.create(familia=familia, estudiante=estudiante, ciclo=oferta.ciclo_escolar, vinculada_por=actor)
            if Inscripcion.objects.filter(estudiante=estudiante, ciclo_escolar=oferta.ciclo_escolar).exclude(estado=Inscripcion.Estado.ANULADO).exists():
                raise ValidationError({"oferta": "El estudiante ya tiene una inscripción vigente en este ciclo escolar."})
            ingreso = {campo: datos[campo] for campo in CAMPOS_INGRESO if campo in datos}
            if ingreso.get("tipo_ingreso") not in Inscripcion.TipoIngreso.values:
                raise ValidationError({"tipo_ingreso": "Selecciona la modalidad de ingreso."})
            verificador = None
            from .traslados import resolver_verificacion
            verificacion = resolver_verificacion(datos,actor) if (
                datos.get('verificacion_traslado') or datos.get('es_traslado')
            ) else None
            if verificacion:
                verificador=verificacion.verificado_por
                ingreso['referencia_verificacion_traslado']=verificacion.referencia
                ingreso['fecha_traslado']=datos['fecha_traslado']
                ingreso['inicio_ciclo_en_origen']=datos['inicio_ciclo_en_origen']
            elif ingreso.get("referencia_verificacion_traslado"):
                from django.contrib.auth import get_user_model
                autoridad = get_user_model().objects.get(pk=actor.pk)
                if not has_institutional_permission(autoridad, "usuarios.autorizar_correcciones_inscripcion"):
                    raise PermissionDenied("La verificación de traslado requiere Dirección o Coordinación Académica.")
                verificador = autoridad
            registro = Inscripcion(
                **ingreso, traslado_verificado_por=verificador,
                estudiante=estudiante, ciclo_escolar=oferta.ciclo_escolar, oferta=oferta, registrado_por=actor,
                token_registro=token_registro, estado=Inscripcion.Estado.PREINSCRITO,
                estudia_en_colegio=datos.get("estudia_en_colegio", False),
                establecimiento_origen=datos.get("establecimiento_origen", ""),
                tipo_establecimiento=datos.get("tipo_establecimiento", ""), observaciones=datos.get("observaciones", ""),
                tarifa=tarifa, costo_inscripcion=tarifa.inscripcion, costo_mensualidad=tarifa.mensualidad, moneda=tarifa.moneda,
            )
            if pago_integrado:
                from django.utils import timezone
                from .ingreso import validar_formalizacion
                validar_formalizacion(registro)
                registro.estado = Inscripcion.Estado.INSCRITO
                registro.fecha_formalizacion = timezone.now()
                registro.formalizado_por = actor
                registro._alta_integrada = True
            else:
                registro._fixture_historica = True
            registro.save()
            if verificacion:
                from .traslado_models import VerificacionTraslado
                if models.QuerySet(model=VerificacionTraslado).filter(pk=verificacion.pk,inscripcion__isnull=True).update(inscripcion=registro)!=1:
                    raise ValidationError('La verificación de traslado ya fue utilizada.')
            from apps.documentacion.services import generar_documentacion_inscripcion

            generar_documentacion_inscripcion(inscripcion=registro, actor=actor)
            if datos.get("beca_externa"):
                from apps.pagos.beca_services import solicitar_beca
                solicitar_beca(actor=actor, inscripcion=registro,
                    datos={"tipo": "EXTERNA", "porcentaje": None, "monto_fijo": None,
                        "mes_inicial": 1, "mes_final": 10, "tercero_financiador": "", "motivo": ""},
                    token_operacion=uuid.uuid5(uuid.NAMESPACE_URL, "beca-externa:" + str(token_registro)))
            if datos.get("estudiante_becado"):
                from apps.pagos.beca_services import solicitar_beca, CAMPOS
                solicitar_beca(actor=actor, inscripcion=registro, datos={c: datos.get("beca_"+c) for c in CAMPOS},
                    token_operacion=uuid.uuid5(uuid.NAMESPACE_URL, "beca:"+str(token_registro)))
            return registro, True
    except Exception as error:
        # El almacenamiento de archivos no forma parte de la transacción SQL.
        # Se compensa exclusivamente el archivo nuevo de esta solicitud fallida.
        if estudiante_nuevo is not None and estudiante_nuevo.fotografia:
            foto = estudiante_nuevo.fotografia
            if foto._committed:
                try:
                    foto.storage.delete(foto.name)
                except OSError:
                    # No se incluyen ruta, nombres ni datos personales en logs.
                    pass
        if isinstance(error, OperationalError) and connection.vendor == "sqlite" and any(message in str(error).lower() for message in ("database is locked", "database table is locked")):
            raise ValidationError("Hay otro registro en curso. Espera unos segundos y vuelve a enviar la misma solicitud.") from error
        if isinstance(error, IntegrityError):
            anterior = Inscripcion.objects.filter(token_registro=token_registro, registrado_por=actor).first()
            if anterior:
                return anterior, False
            raise ValidationError("El registro coincide con otro expediente o inscripción. Revisa antes de repetirlo.") from error
        raise
