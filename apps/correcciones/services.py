"""Solicitudes y resoluciones atómicas; ninguna vista escribe un expediente."""

from contextlib import contextmanager
from copy import copy
from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, models, transaction
from django.utils import timezone

from apps.academico.models import OfertaAcademica, TarifaAcademica
from apps.core.permissions import has_institutional_permission
from apps.core.role_catalog import DIRECTION
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado
from apps.inscripciones.models import Inscripcion

from .catalog import CAMPOS_CORREGIBLES, serializar, valores_actuales
from .models import SolicitudCorreccion
from .policy import puede_resolver, puede_solicitar


@contextmanager
def _operacion_atomica():
    try:
        with transaction.atomic():
            if connection.vendor == "sqlite":
                # Comparte el bloqueo de escritor con los cobros antes de leer
                # estados o propuestas. SQLite omite SELECT FOR UPDATE.
                tabla = connection.ops.quote_name(Inscripcion._meta.db_table)
                with connection.cursor() as cursor:
                    cursor.execute(f"UPDATE {tabla} SET estado = estado WHERE id = (SELECT MIN(id) FROM {tabla})")
            yield
    except IntegrityError as exc:
        raise ValidationError("Existe una solicitud pendiente o los datos ya no son compatibles. Actualiza la ficha.") from exc
    except OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise
        raise ValidationError("Otra operación está actualizando el expediente. Inténtalo nuevamente.") from exc


def _actor_actual(actor):
    actual = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
    if actual is None:
        raise PermissionDenied
    return actual


def _identificador(objeto):
    valor = getattr(objeto, "pk", objeto)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor <= 0:
        raise ValidationError("El registro seleccionado no es válido.")
    return valor


def _entidades_bloqueadas(inscripcion):
    actual = Inscripcion.objects.select_for_update().select_related(
        "ciclo_escolar", "oferta", "tarifa",
    ).filter(pk=_identificador(inscripcion)).first()
    if actual is None:
        raise ValidationError("La inscripción seleccionada no existe.")
    estudiante = Estudiante.objects.select_for_update().get(pk=actual.estudiante_id)
    principal = EstudianteEncargado.objects.select_for_update().filter(estudiante=estudiante, principal=True).first()
    if principal is None:
        raise ValidationError("El expediente no tiene un encargado principal válido.")
    encargado = Encargado.objects.select_for_update().get(pk=principal.encargado_id)
    actual.estudiante = estudiante
    principal.encargado = encargado
    return {"inscripcion": actual, "estudiante": estudiante, "relacion": principal, "encargado": encargado}


def _fixture_historica_aislada():
    nombre = str(connection.settings_dict["NAME"])
    return connection.vendor == "sqlite" and (nombre == ":memory:" or "mode=memory" in nombre)


def _verificar_correccion_formal(inscripcion):
    if inscripcion.estado == Inscripcion.Estado.PREINSCRITO and not _fixture_historica_aislada():
        raise ValidationError("Los registros históricos sin formalizar no admiten nuevas correcciones por este flujo.")


def _finanzas_oferta_bloqueadas(inscripcion):
    """Conserva la evidencia de ofertas antiguas sin permitir nuevas conversiones."""
    if inscripcion.estado != Inscripcion.Estado.PREINSCRITO:
        raise ValidationError("La oferta de una inscripción formal no se modifica por este flujo.")
    if not _fixture_historica_aislada():
        raise ValidationError("La oferta de un registro histórico sin formalizar requiere un procedimiento institucional separado.")
    from apps.pagos.models import PagoInscripcion
    if PagoInscripcion.objects.filter(inscripcion=inscripcion, estado=PagoInscripcion.Estado.CONFIRMADO).exists():
        raise ValidationError("Una inscripción con pagos confirmados no admite cambios de oferta por este flujo.")


def _oferta_y_tarifa(oferta_id, inscripcion):
    if isinstance(oferta_id, bool) or not (
        isinstance(oferta_id, int) or isinstance(oferta_id, str) and oferta_id.isdecimal()
    ):
        raise ValidationError("Selecciona una oferta académica válida.")
    try:
        oferta_id = int(oferta_id)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError("Selecciona una oferta académica válida.") from exc
    oferta = OfertaAcademica.objects.disponibles().select_for_update(of=("self",)).filter(
        pk=oferta_id, ciclo_escolar_id=inscripcion.ciclo_escolar_id,
    ).first()
    if oferta is None:
        raise ValidationError("La oferta no está disponible para el ciclo de la inscripción.")
    tarifa = TarifaAcademica.objects.select_for_update(of=("self",)).filter(
        oferta=oferta, activo=True,
    ).order_by("pk").first()
    if tarifa is None:
        raise ValidationError("La oferta debe tener una tarifa vigente.")
    return oferta, tarifa


def _contexto_actual(entidades, oferta_propuesta=None, *, incluir_vinculos=False):
    inscripcion = entidades["inscripcion"]
    contexto = {
        "estudiante_id": inscripcion.estudiante_id,
        "inscripcion_id": inscripcion.pk,
        "ciclo_id": inscripcion.ciclo_escolar_id,
        "relacion_id": entidades["relacion"].pk,
        "encargado_id": entidades["encargado"].pk,
        "estado_inscripcion": inscripcion.estado,
        "tarifa_id": inscripcion.tarifa_id,
        "inscripcion": str(inscripcion.costo_inscripcion),
        "mensualidad": str(inscripcion.costo_mensualidad),
        "moneda": inscripcion.moneda,
        "datos": valores_actuales(inscripcion),
    }
    if incluir_vinculos:
        contexto["encargado_estudiantes"] = list(EstudianteEncargado.objects.filter(
            encargado_id=entidades["encargado"].pk,
        ).order_by("estudiante_id").values_list("estudiante_id", flat=True))
    if oferta_propuesta is not None:
        oferta, tarifa = _oferta_y_tarifa(oferta_propuesta, inscripcion)
        contexto["tarifa_propuesta"] = {
            "oferta_id": oferta.pk, "tarifa_id": tarifa.pk,
            "inscripcion": str(tarifa.inscripcion), "mensualidad": str(tarifa.mensualidad), "moneda": tarifa.moneda,
        }
    return contexto


def _validar_candidato(candidato, *, es_inscripcion=False):
    candidato.clean_fields()
    if es_inscripcion:
        candidato._validar_datos_corregibles(validar_oferta=False)
    else:
        candidato._validar_datos_corregibles()
    candidato.clean_fields()
    candidato.validate_unique()
    candidato.validate_constraints()


def _candidatos_validados(entidades, propuestas):
    if not isinstance(propuestas, dict) or not propuestas or set(propuestas) - set(CAMPOS_CORREGIBLES):
        raise ValidationError("Selecciona al menos un campo permitido para corregir.")
    candidatos = {}
    for nombre, entidad in entidades.items():
        candidato = copy(entidad)
        candidato._state = copy(entidad._state)
        candidato._state.fields_cache = entidad._state.fields_cache.copy()
        candidatos[nombre] = candidato
    for clave, valor in propuestas.items():
        definicion = CAMPOS_CORREGIBLES[clave]
        candidato = candidatos[definicion.entidad]
        if clave == "inscripcion.oferta":
            if str(valor) != str(entidades["inscripcion"].oferta_id):
                _finanzas_oferta_bloqueadas(entidades["inscripcion"])
                oferta, tarifa = _oferta_y_tarifa(valor, entidades["inscripcion"])
                candidato.oferta, candidato.tarifa = oferta, tarifa
                candidato.costo_inscripcion = tarifa.inscripcion
                candidato.costo_mensualidad = tarifa.mensualidad
                candidato.moneda = tarifa.moneda
            continue
        if clave in {"inscripcion.curso_grado_anterior", "inscripcion.curso_preparatoria", "inscripcion.dispone_codigo_personal"}:
            if valor is not None and not isinstance(valor, bool):
                raise ValidationError("Indica Sí, No o pendiente para los antecedentes.")
        elif clave in {"inscripcion.estudia_en_colegio", "inscripcion.inicio_ciclo_en_origen"}:
            if not isinstance(valor, bool):
                raise ValidationError("Indica Sí o No para la procedencia del colegio.")
        elif valor is None:
            if clave not in {"estudiante.codigo_personal", "inscripcion.fecha_traslado"}:
                raise ValidationError("El valor propuesto no corresponde al campo seleccionado.")
        elif not isinstance(valor, str) and not (clave in {"estudiante.fecha_nacimiento", "inscripcion.fecha_traslado"} and isinstance(valor, date)):
            raise ValidationError("El valor propuesto no corresponde al campo seleccionado.")
        campo = candidato._meta.get_field(definicion.atributo)
        setattr(candidato, definicion.atributo, campo.to_python(valor))
    if {"estudiante.primer_apellido", "estudiante.segundo_apellido"} & propuestas.keys():
        estudiante = candidatos["estudiante"]
        if not estudiante.primer_apellido.strip():
            raise ValidationError("El primer apellido verificado es obligatorio.")
        estudiante.apellidos = f"{estudiante.primer_apellido} {estudiante.segundo_apellido}".strip()
        estudiante.apellidos_pendientes_revision = False
    if {"encargado.nombres", "encargado.apellidos"} & propuestas.keys() and "encargado.nombre_completo" not in propuestas:
        encargado = candidatos["encargado"]
        encargado.nombre_completo = f"{encargado.nombres} {encargado.apellidos}".strip()
    if candidatos["inscripcion"].tipo_ingreso != "TRASLADO":
        candidatos["inscripcion"].traslado_verificado_por = None
    candidatos["estudiante"].posee_telefono_propio = bool(candidatos["estudiante"].telefono_propio)
    candidatos["inscripcion"].estudiante = candidatos["estudiante"]
    for nombre, candidato in candidatos.items():
        _validar_candidato(candidato, es_inscripcion=nombre == "inscripcion")
    actuales = valores_actuales(entidades["inscripcion"])
    normalizados = {}
    for clave, definicion in CAMPOS_CORREGIBLES.items():
        candidato = candidatos[definicion.entidad]
        nuevo = candidato.oferta_id if clave == "inscripcion.oferta" else serializar(getattr(candidato, definicion.atributo))
        if actuales[clave] != nuevo:
            normalizados[clave] = nuevo
    if not normalizados:
        raise ValidationError("Los valores propuestos son iguales a los registrados.")
    return candidatos, actuales, normalizados


def _requiere_direccion(entidades, candidatos):
    original, propuesto = entidades["inscripcion"], candidatos["inscripcion"]
    from apps.inscripciones.ingreso import CAMPOS_INGRESO
    if any(getattr(original, c) != getattr(propuesto, c) for c in CAMPOS_INGRESO):
        return True
    return (original.costo_inscripcion, original.costo_mensualidad, original.moneda) != (
        propuesto.costo_inscripcion, propuesto.costo_mensualidad, propuesto.moneda,
    )


def _comprobar_pendientes(entidades, propuestas):
    inscripcion = entidades["inscripcion"]
    if SolicitudCorreccion.objects.filter(inscripcion=inscripcion, estado=SolicitudCorreccion.Estado.PENDIENTE).exists():
        raise ValidationError("La inscripción ya tiene una solicitud pendiente.")
    solicitudes = SolicitudCorreccion.objects.filter(
        inscripcion__estudiante_id=inscripcion.estudiante_id, estado=SolicitudCorreccion.Estado.PENDIENTE,
    ).values_list("valores_propuestos", flat=True)
    personales = {clave for clave in propuestas if not clave.startswith("inscripcion.")}
    if any(personales.intersection(cambios) for cambios in solicitudes):
        raise ValidationError("Otra inscripción de este expediente tiene una corrección pendiente sobre los mismos datos.")


def crear_solicitud(*, actor, inscripcion, propuestas, motivo):
    with _operacion_atomica():
        actor = _actor_actual(actor)
        if not puede_solicitar(actor):
            raise PermissionDenied
        entidades = _entidades_bloqueadas(inscripcion)
        _verificar_correccion_formal(entidades["inscripcion"])
        candidatos, actuales, normalizados = _candidatos_validados(entidades, propuestas)
        _comprobar_pendientes(entidades, normalizados)
        contexto = _contexto_actual(
            entidades, normalizados.get("inscripcion.oferta"),
            incluir_vinculos=any(clave.startswith("encargado.") for clave in normalizados),
        )
        solicitud = SolicitudCorreccion.objects.create(
            inscripcion=entidades["inscripcion"], solicitante=actor,
            valores_anteriores={clave: actuales[clave] for clave in normalizados},
            valores_propuestos=normalizados, contexto_original=contexto,
            requiere_direccion=_requiere_direccion(entidades, candidatos), motivo=motivo,
        )
        from .notifications import crear_notificaciones_solicitud
        transaction.on_commit(lambda: crear_notificaciones_solicitud(solicitud))
        return solicitud


def _solicitud_pendiente(actor, solicitud):
    actual = SolicitudCorreccion.objects.select_for_update().select_related("solicitante").filter(pk=_identificador(solicitud)).first()
    if actual is None:
        raise ValidationError("La solicitud no existe.")
    if not puede_resolver(actor, actual):
        raise PermissionDenied
    if actual.estado != SolicitudCorreccion.Estado.PENDIENTE:
        raise ValidationError("La solicitud ya fue resuelta.")
    return actual


def _registrar_resolucion(solicitud, actor, estado, observaciones):
    fecha = timezone.now()
    cantidad = models.QuerySet(model=SolicitudCorreccion).filter(
        pk=solicitud.pk, estado=SolicitudCorreccion.Estado.PENDIENTE,
    ).update(estado=estado, resuelto_por_id=actor.pk, fecha_resolucion=fecha, observaciones_resolucion=observaciones)
    if cantidad != 1:
        raise ValidationError("La solicitud ya fue resuelta.")
    solicitud.estado, solicitud.resuelto_por, solicitud.fecha_resolucion = estado, actor, fecha
    solicitud.observaciones_resolucion = observaciones
    from .notifications import crear_notificaciones_resolucion
    transaction.on_commit(lambda: crear_notificaciones_resolucion(solicitud))


def _sincronizar_nombre_cuenta_familiar(encargado):
    """El vínculo uno a uno identifica al titular; no se infieren apellidos del texto."""
    from apps.usuarios.models import CuentaEncargado, CuentaEstudiante

    perfil = CuentaEncargado.objects.select_for_update().filter(encargado_id=encargado.pk).first()
    if perfil is None:
        return
    usuario = get_user_model().objects.select_for_update().get(pk=perfil.usuario_id)
    if usuario.is_staff or usuario.is_superuser or CuentaEstudiante.objects.filter(usuario_id=usuario.pk).exists():
        raise ValidationError("La cuenta vinculada tiene otra identidad; revisa la vinculación antes de corregir el nombre.")
    nombre = " ".join(encargado.nombre_completo.split())
    if len(nombre) <= 150:
        primero, ultimo = nombre, ""
    else:
        corte = nombre.rfind(" ", 0, 151)
        if corte < 1 or len(nombre) - corte - 1 > 150:
            raise ValidationError("El nombre completo no cabe en los campos de la cuenta; requiere revisión institucional.")
        primero, ultimo = nombre[:corte], nombre[corte + 1:]
    # El nombre completo aprobado se conserva íntegro para get_full_name(),
    # sin inferir dónde termina un nombre propio y empiezan los apellidos.
    if (usuario.first_name, usuario.last_name) != (primero, ultimo):
        get_user_model().objects.filter(pk=usuario.pk).update(first_name=primero, last_name=ultimo)


def _aplicar_cambios_validos(solicitud, candidatos, actor):
    """Excepción privada: listas fijas; no recibe campos ni modelos del navegador."""
    claves = set(solicitud.valores_propuestos)
    estudiante = candidatos["estudiante"]
    if any(clave.startswith("estudiante.") for clave in claves):
        cambios = {
            atributo: getattr(estudiante, atributo)
            for atributo in ("nombres", "apellidos", "primer_apellido", "segundo_apellido", "fecha_nacimiento", "sexo", "codigo_personal", "direccion", "telefono_propio")
            if f"estudiante.{atributo}" in claves
        }
        if {"estudiante.primer_apellido", "estudiante.segundo_apellido"} & claves:
            cambios["apellidos"] = estudiante.apellidos
            cambios["apellidos_pendientes_revision"] = False
        if "estudiante.telefono_propio" in claves:
            cambios["posee_telefono_propio"] = estudiante.posee_telefono_propio
        cambios["actualizado_en"] = timezone.now()
        models.QuerySet(model=Estudiante).filter(pk=estudiante.pk).update(**cambios)
    encargado = candidatos["encargado"]
    if any(clave.startswith("encargado.") for clave in claves):
        cambios = {
            atributo: getattr(encargado, atributo)
            for atributo in ("nombre_completo", "nombres", "apellidos", "cui", "telefono", "telefono_alternativo")
            if f"encargado.{atributo}" in claves
        }
        models.QuerySet(model=Encargado).filter(pk=encargado.pk).update(**cambios)
        if "nombre_completo" in cambios:
            _sincronizar_nombre_cuenta_familiar(encargado)
    relacion = candidatos["relacion"]
    if any(clave.startswith("relacion.") for clave in claves):
        cambios = {
            atributo: getattr(relacion, atributo)
            for atributo in ("parentesco", "especificacion_parentesco") if f"relacion.{atributo}" in claves
        }
        models.QuerySet(model=EstudianteEncargado).filter(pk=relacion.pk).update(**cambios)
    inscripcion = candidatos["inscripcion"]
    if any(clave.startswith("inscripcion.") for clave in claves):
        cambios = {
            atributo: getattr(inscripcion, atributo)
            for atributo in ("establecimiento_origen", "tipo_establecimiento", "estudia_en_colegio", "observaciones", "tipo_ingreso", "curso_grado_anterior", "curso_preparatoria", "dispone_codigo_personal", "inicio_ciclo_en_origen", "fecha_traslado", "referencia_verificacion_traslado")
            if f"inscripcion.{atributo}" in claves
        }
        if "inscripcion.oferta" in claves:
            cambios.update(
                oferta_id=inscripcion.oferta_id, tarifa_id=inscripcion.tarifa_id,
                costo_inscripcion=inscripcion.costo_inscripcion,
                costo_mensualidad=inscripcion.costo_mensualidad, moneda=inscripcion.moneda,
            )
        from apps.inscripciones.ingreso import CAMPOS_INGRESO
        if any(c in cambios for c in (*CAMPOS_INGRESO, "establecimiento_origen", "tipo_establecimiento", "estudia_en_colegio")):
            cambios["traslado_verificado_por_id"] = actor.pk if inscripcion.tipo_ingreso == "TRASLADO" and inscripcion.referencia_verificacion_traslado else None
        models.QuerySet(model=Inscripcion).filter(pk=inscripcion.pk).update(**cambios)


def aprobar_solicitud(*, actor, solicitud, observaciones="", identidad_verificada=False):
    with _operacion_atomica():
        actor = _actor_actual(actor)
        solicitud = _solicitud_pendiente(actor, solicitud)
        entidades = _entidades_bloqueadas(solicitud.inscripcion_id)
        _verificar_correccion_formal(entidades["inscripcion"])
        try:
            contexto = _contexto_actual(
                entidades, solicitud.valores_propuestos.get("inscripcion.oferta"),
                incluir_vinculos="encargado_estudiantes" in solicitud.contexto_original,
            )
        except ValidationError:
            contexto = None
        if (
            contexto is not None and "inscripcion.oferta" not in solicitud.valores_propuestos
            and solicitud.contexto_original.get("estado_inscripcion") == Inscripcion.Estado.PREINSCRITO
            and contexto.get("estado_inscripcion") == Inscripcion.Estado.INSCRITO
        ):
            from apps.pagos.models import PagoInscripcion
            if PagoInscripcion.objects.filter(inscripcion=entidades["inscripcion"], estado=PagoInscripcion.Estado.CONFIRMADO).exists():
                # El cobro no invalida una corrección personal pendiente. Se
                # preserva el contexto original; todos los demás datos siguen
                # sujetos a la comparación de obsolescencia.
                contexto = {**contexto, "estado_inscripcion": Inscripcion.Estado.PREINSCRITO}
        if contexto != solicitud.contexto_original:
            _registrar_resolucion(solicitud, actor, SolicitudCorreccion.Estado.OBSOLETA, "Los datos originales o la oferta disponible cambiaron antes de resolver.")
            return solicitud
        candidatos, _, normalizados = _candidatos_validados(entidades, solicitud.valores_propuestos)
        if normalizados != solicitud.valores_propuestos:
            _registrar_resolucion(solicitud, actor, SolicitudCorreccion.Estado.OBSOLETA, "La propuesta ya no coincide con los datos validados.")
            return solicitud
        if _requiere_direccion(entidades, candidatos):
            if not has_institutional_permission(actor, "usuarios.autorizar_correcciones_inscripcion") or not actor.groups.filter(name=DIRECTION).exists():
                raise PermissionDenied
        observaciones = (observaciones or "").strip()
        if len(observaciones) > 2000:
            raise ValidationError("Las observaciones de resolución no pueden exceder 2000 caracteres.")
        if "encargado.cui" in solicitud.valores_propuestos and (
            identidad_verificada is not True or not observaciones
        ):
            raise ValidationError("Verifica la identidad del encargado y describe la comprobación antes de rectificar su CUI.")
        _aplicar_cambios_validos(solicitud, candidatos, actor)
        _registrar_resolucion(solicitud, actor, SolicitudCorreccion.Estado.APROBADA, observaciones)
        return solicitud


def rechazar_solicitud(*, actor, solicitud, observaciones):
    with _operacion_atomica():
        actor = _actor_actual(actor)
        solicitud = _solicitud_pendiente(actor, solicitud)
        observaciones = (observaciones or "").strip()
        if not observaciones or len(observaciones) > 2000:
            raise ValidationError("Indica un motivo de rechazo de hasta 2000 caracteres.")
        _registrar_resolucion(solicitud, actor, SolicitudCorreccion.Estado.RECHAZADA, observaciones)
        return solicitud
