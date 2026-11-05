"""Configuración versionada y seguimiento físico sin editar la matrícula."""

from contextlib import contextmanager
from copy import copy
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, OperationalError, connection, models, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.academico.models import Carrera, CicloEscolar, Grado, NivelEducativo
from apps.core.permissions import has_institutional_permission
from apps.inscripciones.models import Inscripcion

from .models import DocumentoInscripcion, HistorialDocumento, ListaDocumental, RequisitoDocumental, TipoDocumento
from .policy import puede_configurar_requisitos, puede_consultar_documentacion, puede_corregir_documentacion, puede_registrar_documentacion


TIPO_CAMPOS = frozenset({"codigo", "nombre", "descripcion", "activo", "orden", "ambito"})
TIPO_EDITABLES = frozenset({"nombre", "descripcion", "activo", "orden"})
REQUISITO_CAMPOS = frozenset({"tipo_documento", "ciclo_escolar", "nivel", "carrera", "grado", "condicion", "obligatorio", "vigente", "criterio"})


def _id(registro):
    valor = getattr(registro, "pk", registro)
    if isinstance(valor, str) and valor.isdecimal():
        valor = int(valor)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor <= 0:
        raise ValidationError("El registro seleccionado no es válido.")
    return valor


def normalizar_seleccion_inicial(valores):
    """Acepta únicamente IDs de requisitos distintos; la lista vigente se comprueba al guardar."""
    if not isinstance(valores, (list, tuple)) or len(valores) > 50:
        raise ValidationError("La selección documental no es válida.")
    resultado = []
    for valor in valores:
        if type(valor) is int:
            identificador = valor
        elif type(valor) is str and valor.isascii() and valor.isdecimal():
            identificador = int(valor)
        else:
            raise ValidationError("La selección documental no es válida.")
        if identificador <= 0:
            raise ValidationError("La selección documental no es válida.")
        resultado.append(identificador)
    if len(resultado) != len(set(resultado)):
        raise ValidationError("Un documento aparece repetido en la selección.")
    return sorted(resultado)


def _token(valor):
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError, AttributeError) as error:
        raise ValidationError("La operación no es válida; abre un formulario nuevo.") from error


def _texto(valor, *, obligatorio=False, limite=2000):
    if not isinstance(valor, str) or len(valor.strip()) > limite or (obligatorio and not valor.strip()):
        raise ValidationError("Indica el texto requerido respetando el límite de caracteres.")
    return valor.strip()


def _booleano(valor):
    if not isinstance(valor, bool):
        raise ValidationError("La opción seleccionada no es válida.")
    return valor


def _datos(datos, permitidos):
    if not isinstance(datos, dict) or set(datos) - permitidos:
        raise ValidationError("La operación incluye campos que no están autorizados.")
    return dict(datos)


@contextmanager
def _transaccion(inscripcion_id=None):
    try:
        with transaction.atomic():
            if connection.vendor == "sqlite":
                # Documentación no depende de la apertura ni del mutex de caja.
                # La primera escritura obtiene el bloqueo SQLite antes de leer.
                if inscripcion_id is None:
                    models.QuerySet(model=TipoDocumento).filter(pk__isnull=True).update(activo=F("activo"))
                else:
                    models.QuerySet(model=Inscripcion).filter(pk=inscripcion_id).update(estado=F("estado"))
            yield
    except OperationalError as error:
        if connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ValidationError("Hay otra operación en curso. Espera unos segundos y reenvía la misma solicitud.") from error
        raise
    except IntegrityError as error:
        raise ValidationError("El registro ya existe o cambió durante la operación. Actualiza la página y revisa sus datos.") from error


def _actor(actor, permiso):
    actual = get_user_model().objects.select_for_update().filter(pk=getattr(actor, "pk", None)).first()
    if actual is None or not permiso(actual):
        raise PermissionDenied
    return actual


def _relacion(modelo, valor, *, obligatorio=False):
    if valor is None or valor == "":
        if obligatorio:
            raise ValidationError("Selecciona las relaciones requeridas para esta configuración.")
        return None
    actual = modelo.objects.filter(pk=_id(valor)).first()
    if actual is None:
        raise ValidationError("Una de las opciones seleccionadas ya no existe.")
    return actual


def _tipo_payload(datos, *, actual=None):
    permitidos = TIPO_EDITABLES if actual is not None else TIPO_CAMPOS
    datos = _datos(datos, permitidos)
    valores = {}
    for campo in ("codigo", "nombre", "descripcion", "ambito"):
        if campo in datos:
            valores[campo] = _texto(datos[campo], limite=2000 if campo == "descripcion" else 180)
    if "nombre" in valores:
        valores["nombre"] = " ".join(valores["nombre"].split())
        if not valores["nombre"]:
            raise ValidationError("Indica el nombre del documento.")
    if "codigo" in valores:
        valores["codigo"] = valores["codigo"].lower()
    if "activo" in datos:
        valores["activo"] = _booleano(datos["activo"])
    if "orden" in datos:
        valores["orden"] = _id(datos["orden"])
    if actual is None:
        if not {"codigo", "nombre", "ambito"} <= set(valores):
            raise ValidationError("Indica código, nombre y ámbito del documento.")
        valores.setdefault("descripcion", "")
        valores.setdefault("activo", True)
        valores.setdefault("orden", 1)
    return valores


def crear_tipo_documento(*, actor, datos, token_operacion):
    valores = _tipo_payload(datos)
    token = _token(token_operacion)
    with _transaccion():
        actor = _actor(actor, lambda usuario: puede_configurar_requisitos(usuario, valores["ambito"]))
        previo = TipoDocumento.objects.filter(token_operacion=token).first()
        if previo is not None:
            if previo.creado_por_id != actor.pk:
                raise PermissionDenied
            # Una edición posterior no convierte el reenvío de creación en otra
            # operación; se contrasta la primera evidencia cuando existe.
            originales = previo.historial_cambios[0]["valores_anteriores"] if previo.historial_cambios else {campo: getattr(previo, campo) for campo in TIPO_EDITABLES}
            esperado = {**originales, "codigo": previo.codigo, "ambito": previo.ambito}
            if valores != esperado:
                raise ValidationError("La operación de creación ya se utilizó con datos distintos.")
            return previo, False
        tipo = TipoDocumento.objects.create(**valores, creado_por=actor, token_operacion=token)
        return tipo, True


def actualizar_tipo_documento(*, actor, tipo, datos, token_operacion, motivo, version_revisada=None):
    valores = _tipo_payload(datos, actual=True)
    token = _token(token_operacion)
    motivo = _texto(motivo, obligatorio=True)
    with _transaccion():
        actor = _actor(actor, puede_configurar_requisitos)
        actual = TipoDocumento.objects.select_for_update().filter(pk=_id(tipo)).first()
        if actual is None:
            raise ValidationError("El tipo de documento seleccionado no existe.")
        if not puede_configurar_requisitos(actor, actual.ambito):
            raise PermissionDenied
        for evento in actual.historial_cambios:
            if evento["token_operacion"] == str(token):
                if evento["actor_id"] != actor.pk:
                    raise PermissionDenied
                if evento["datos_solicitados"] != valores or evento["motivo"] != motivo:
                    raise ValidationError("La operación de actualización ya se utilizó con datos distintos.")
                return actual, False
        if TipoDocumento.objects.filter(token_operacion=token).exists():
            raise ValidationError("Este token ya se utilizó para crear un tipo de documento.")
        if version_revisada is not None and (
            isinstance(version_revisada, bool) or not isinstance(version_revisada, int)
            or version_revisada != actual.version
        ):
            raise ValidationError("El tipo de documento cambió. Revisa su última versión antes de guardar.")
        anteriores = {campo: getattr(actual, campo) for campo in TIPO_EDITABLES}
        nuevos = {**anteriores, **valores}
        if anteriores == nuevos:
            raise ValidationError("No se identificaron cambios en el tipo de documento.")
        candidato = copy(actual)
        for campo, valor in nuevos.items():
            setattr(candidato, campo, valor)
        candidato.clean_fields()
        candidato.validate_unique()
        candidato.validate_constraints()
        fecha = timezone.now()
        evento = {
            "version": actual.version + 1, "fecha": fecha.isoformat(), "actor_id": actor.pk,
            "motivo": motivo, "token_operacion": str(token), "datos_solicitados": valores,
            "valores_anteriores": anteriores, "valores_propuestos": nuevos,
        }
        cantidad = models.QuerySet(model=TipoDocumento).filter(pk=actual.pk, version=actual.version).update(
            **nuevos, version=actual.version + 1, actualizado_por_id=actor.pk,
            fecha_actualizacion=fecha, historial_cambios=[*actual.historial_cambios, evento],
        )
        if cantidad != 1:
            raise ValidationError("El catálogo cambió durante la actualización.")
        actual.refresh_from_db()
        return actual, True


def _requisito_payload(datos, anterior=None):
    datos = _datos(datos, REQUISITO_CAMPOS)
    valores = dict(anterior.configuracion) if anterior else {}
    valores.update(datos)
    for campo, modelo in (("tipo_documento", TipoDocumento), ("ciclo_escolar", CicloEscolar), ("nivel", NivelEducativo), ("carrera", Carrera), ("grado", Grado)):
        valores[campo] = _relacion(modelo, valores.get(campo), obligatorio=campo in ("tipo_documento", "ciclo_escolar"))
    valores["condicion"] = valores.get("condicion", RequisitoDocumental.Condicion.TODOS)
    if valores["condicion"] not in RequisitoDocumental.Condicion.values:
        raise ValidationError("Selecciona una condición válida de continuidad.")
    valores["obligatorio"] = _booleano(valores.get("obligatorio", False))
    valores["vigente"] = _booleano(valores.get("vigente", True))
    if "criterio" in valores and valores["criterio"] not in RequisitoDocumental.Criterio.values:
        raise ValidationError("Selecciona un criterio documental válido.")
    return valores


def _payload_tecnico(valores):
    return {campo: getattr(valor, "pk", valor) for campo, valor in valores.items()}


def _solapado(candidato, excluir=None):
    if not candidato.vigente:
        return False
    registros = RequisitoDocumental.objects.filter(
        tipo_documento_id=candidato.tipo_documento_id, ciclo_escolar_id=candidato.ciclo_escolar_id, vigente=True,
    )
    if excluir:
        registros = registros.exclude(pk=excluir)
    for otro in registros:
        if candidato.condicion != "TODOS" and otro.condicion != "TODOS" and candidato.condicion != otro.condicion:
            continue
        if all(
            not getattr(candidato, campo) or not getattr(otro, campo) or getattr(candidato, campo) == getattr(otro, campo)
            for campo in ("nivel_id", "carrera_id", "grado_id")
        ):
            return True
    return False


def configurar_requisito(*, actor, datos, token_operacion, requisito=None, motivo=""):
    token = _token(token_operacion)
    motivo = _texto(motivo, obligatorio=requisito is not None)
    with _transaccion():
        actor = _actor(actor, puede_configurar_requisitos)
        anterior = RequisitoDocumental.objects.filter(pk=_id(requisito)).first() if requisito is not None else None
        if requisito is not None and anterior is None:
            raise ValidationError("El requisito seleccionado no existe.")
        valores = _requisito_payload(datos, anterior)
        tipo = TipoDocumento.objects.select_for_update().get(pk=valores["tipo_documento"].pk)
        if not puede_configurar_requisitos(actor, tipo.ambito):
            raise PermissionDenied
        previo = RequisitoDocumental.objects.filter(token_operacion=token).first()
        if previo is not None:
            if previo.creado_por_id != actor.pk:
                raise PermissionDenied
            if previo.configuracion != _payload_tecnico(valores) or previo.anterior_id != (anterior.pk if anterior else None) or previo.motivo != motivo:
                raise ValidationError("La configuración ya se utilizó con datos distintos.")
            return previo, False
        if anterior and (anterior.tipo_documento_id != tipo.pk or RequisitoDocumental.objects.filter(anterior=anterior).exists()):
            raise ValidationError("La versión anterior cambió; utiliza su última versión y conserva el tipo de documento.")
        candidato = RequisitoDocumental(
            **valores, creado_por=actor, token_operacion=token, motivo=motivo,
            anterior=anterior, clave=anterior.clave if anterior else uuid.uuid4(),
            version=anterior.version + 1 if anterior else 1, configuracion=_payload_tecnico(valores),
        )
        candidato.clean_fields()
        candidato.clean()
        if _solapado(candidato, excluir=anterior.pk if anterior else None):
            raise ValidationError("Existe otro requisito vigente del mismo documento que se aplica a ese alcance y condición.")
        if anterior:
            models.QuerySet(model=RequisitoDocumental).filter(pk=anterior.pk).update(
                vigente=False, fecha_sustitucion=timezone.now(), sustituido_por_id=actor.pk,
            )
        candidato.save()
        return candidato, True


def _inscripcion(inscripcion, *, bloquear=True):
    consulta = Inscripcion.objects.select_related("oferta", "ciclo_escolar")
    if bloquear:
        consulta = consulta.select_for_update()
    actual = consulta.filter(pk=_id(inscripcion)).first()
    if actual is None:
        raise ValidationError("La inscripción seleccionada no existe.")
    return actual


def _contexto(inscripcion, *, antecedentes=False):
    extra = {}
    if antecedentes:
        extra = {c: getattr(inscripcion, c) for c in ("tipo_ingreso", "curso_grado_anterior", "curso_preparatoria", "dispone_codigo_personal", "establecimiento_origen", "tipo_establecimiento", "inicio_ciclo_en_origen")}
        extra["fecha_traslado"] = inscripcion.fecha_traslado.isoformat() if inscripcion.fecha_traslado else None
    return {
        **extra, "ciclo_escolar_id": inscripcion.ciclo_escolar_id, "oferta_id": inscripcion.oferta_id,
        "nivel_id": inscripcion.oferta.nivel_id, "carrera_id": inscripcion.oferta.carrera_id,
        "grado_id": inscripcion.oferta.grado_id,
        "condicion": "CONTINUA" if inscripcion.estudia_en_colegio else "NUEVO",
    }


def _requisitos_aplicables(inscripcion):
    contexto = _contexto(inscripcion)
    return list(RequisitoDocumental.objects.select_related("tipo_documento").filter(
        ciclo_escolar_id=contexto["ciclo_escolar_id"], vigente=True, tipo_documento__activo=True,
        condicion__in=("TODOS", contexto["condicion"]),
    ).filter(Q(nivel__isnull=True) | Q(nivel_id=contexto["nivel_id"])).filter(
        Q(carrera__isnull=True) | Q(carrera_id=contexto["carrera_id"]),
    ).filter(Q(grado__isnull=True) | Q(grado_id=contexto["grado_id"])))


def _preparar_lista(inscripcion, actor, *, token=None):
    lista = ListaDocumental.objects.select_for_update().filter(inscripcion=inscripcion, vigente=True).first()
    if lista and lista.configurada:
        return lista, False
    requisitos = _requisitos_aplicables(inscripcion)
    if len({requisito.tipo_documento_id for requisito in requisitos}) != len(requisitos):
        raise ValidationError("La configuración contiene requisitos contradictorios; debe revisarse antes de preparar la lista.")
    nueva_matriz = any(r.criterio != "LEGADO" for r in requisitos)
    contexto = _contexto(inscripcion, antecedentes=nueva_matriz)
    snapshot = {**contexto, "requisitos": [{"id": requisito.pk, "clave": str(requisito.clave), "version": requisito.version} for requisito in requisitos]}
    fecha = timezone.now()
    creada = lista is None
    if lista is None:
        lista = ListaDocumental.objects.create(
            inscripcion=inscripcion, creada_por=actor, fecha_creacion=fecha, snapshot=snapshot,
            configurada=bool(requisitos), snapshot_configuracion=snapshot if requisitos else {},
            preparada_por=actor if requisitos else None, fecha_configuracion=fecha if requisitos else None,
            token_preparacion=token,
            finalidad="ARCHIVO" if nueva_matriz and inscripcion.tipo_ingreso == "REINGRESO" else "ENTREGA",
        )
    elif requisitos:
        if lista.documentos.exists():
            raise ValidationError("La lista pendiente ya contiene documentos y requiere revisión.")
        cantidad = models.QuerySet(model=ListaDocumental).filter(pk=lista.pk, configurada=False).update(
            configurada=True, preparada_por_id=actor.pk, fecha_configuracion=fecha,
            snapshot_configuracion=snapshot, token_preparacion=token,
            finalidad="ARCHIVO" if nueva_matriz and inscripcion.tipo_ingreso == "REINGRESO" else "ENTREGA",
        )
        if cantidad != 1:
            raise ValidationError("La lista documental cambió durante la preparación.")
        lista.refresh_from_db()
    from .matriz_2027 import resolver_aplicabilidad
    for requisito in requisitos:
        tipo = requisito.tipo_documento
        aplicabilidad, explicacion = resolver_aplicabilidad(inscripcion, requisito)
        DocumentoInscripcion.objects.create(
            aplicabilidad=aplicabilidad, motivo_aplicabilidad=explicacion,
            evidencia_anterior=DocumentoInscripcion.objects.filter(
                lista__inscripcion__estudiante_id=inscripcion.estudiante_id,
                tipo_documento=tipo, estado__in=("RECIBIDO", "VERIFICADO", "EN_PODER_COLEGIO"),
            ).exclude(lista=lista).order_by("-fecha_recepcion", "-pk").first() if lista.finalidad == "ARCHIVO" else None,
            lista=lista, requisito=requisito, tipo_documento=tipo,
            nombre_snapshot=tipo.nombre, descripcion_snapshot=tipo.descripcion,
            ambito_snapshot=tipo.ambito, obligatorio=requisito.obligatorio, orden_snapshot=tipo.orden,
        )
    return lista, creada or bool(requisitos)


def generar_documentacion_inscripcion(inscripcion, actor):
    """Únicamente lo invoca el registro de matrícula dentro de su atomic()."""
    if not connection.in_atomic_block:
        raise ValidationError("La documentación inicial debe generarse junto al registro de inscripción.")
    actual = _inscripcion(inscripcion)
    if actual.registrado_por_id != getattr(actor, "pk", None) or not has_institutional_permission(actor, "usuarios.registrar_preinscripciones"):
        raise PermissionDenied
    lista, _ = _preparar_lista(actual, actor)
    return lista


def confirmar_documentos_inscripcion(*, actor, inscripcion, requisitos, token_operacion):
    """Confirma documentos seleccionados dentro de la transacción del cobro inicial."""
    seleccion = normalizar_seleccion_inicial(requisitos)
    if not seleccion:
        return []
    if not connection.in_atomic_block:
        raise ValidationError("La recepción documental inicial requiere la inscripción atómica.")
    actor = _actor(actor, puede_registrar_documentacion)
    actual = _inscripcion(inscripcion)
    if actual.registrado_por_id != actor.pk:
        raise PermissionDenied
    lista = ListaDocumental.objects.select_for_update().filter(inscripcion=actual, vigente=True, configurada=True).first()
    if lista is None:
        raise ValidationError("La lista documental de la inscripción requiere revisión.")
    documentos = list(DocumentoInscripcion.objects.select_for_update().filter(
        lista=lista, requisito_id__in=seleccion).order_by("pk"))
    if len(documentos) != len(seleccion) or any(
        documento.aplicabilidad not in ("EXIGIDO", "CONDICIONAL") or documento.estado != "PENDIENTE"
        for documento in documentos
    ):
        raise ValidationError("La selección documental cambió; revisa las casillas permitidas.")
    token = _token(token_operacion)
    for documento in documentos:
        registrar_estado_documento(actor=actor, documento=documento,
            estado="EN_PODER_COLEGIO",
            version_revisada=documento.version,
            token_operacion=uuid.uuid5(token, f"documento:{documento.requisito_id}"))
    return seleccion


def preparar_documentacion(*, actor, inscripcion, token_operacion=None):
    inscripcion_id = _id(inscripcion)
    token = None if token_operacion is None else _token(token_operacion)
    with _transaccion(inscripcion_id):
        actor = _actor(actor, puede_registrar_documentacion)
        actual = _inscripcion(inscripcion_id)
        if token is not None:
            previa = ListaDocumental.objects.filter(token_preparacion=token).first()
            if previa and previa.inscripcion_id != actual.pk:
                raise ValidationError("Esta operación ya se utilizó para otra inscripción.")
        return _preparar_lista(actual, actor, token=token)


def registrar_estado_documento(*, actor, documento, estado, observaciones="", motivo="", token_operacion, version_revisada, confirmado=False):
    token = _token(token_operacion)
    if estado not in DocumentoInscripcion.Estado.values:
        raise ValidationError("Selecciona un estado documental válido.")
    observaciones = _texto(observaciones)
    motivo = _texto(motivo)
    if isinstance(version_revisada, bool) or not isinstance(version_revisada, int) or version_revisada < 1:
        raise ValidationError("La versión documental revisada no es válida.")
    documento_id = _id(documento)
    inscripcion_id = DocumentoInscripcion.objects.filter(pk=documento_id).values_list("lista__inscripcion_id", flat=True).first()
    if inscripcion_id is None:
        raise ValidationError("El documento seleccionado no existe.")
    with _transaccion(inscripcion_id):
        actor = _actor(actor, puede_registrar_documentacion)
        _inscripcion(inscripcion_id)
        actual = DocumentoInscripcion.objects.select_for_update().get(pk=documento_id)
        anterior = HistorialDocumento.objects.filter(token_operacion=token).first()
        if anterior:
            if anterior.actor_id != actor.pk:
                raise PermissionDenied
            if (anterior.documento_id, anterior.estado_posterior, anterior.observaciones, anterior.motivo, anterior.version - 1) != (actual.pk, estado, observaciones, motivo, version_revisada):
                raise ValidationError("La operación ya se utilizó para otro cambio documental.")
            return anterior, False
        if "tipo_ingreso" in actual.lista.snapshot_configuracion:
            contexto = _contexto(_inscripcion(inscripcion_id), antecedentes=True)
            if any(actual.lista.snapshot_configuracion.get(k) != v for k,v in contexto.items()):
                raise ValidationError("Los antecedentes cambiaron; revisa individualmente la lista antes de registrar documentos.")
        if not actual.lista.vigente:
            raise ValidationError("Esta lista es histórica y conserva su evidencia sin modificaciones.")
        if actual.aplicabilidad in ("POR_DEFINIR", "NO_APLICA"):
            raise ValidationError("Primero revisa los antecedentes y la aplicabilidad mediante una actualización autorizada de lista.")
        if actual.lista.finalidad == "ARCHIVO" and estado in ("RECIBIDO", "OBSERVADO"):
            raise ValidationError("El reingreso requiere verificar el archivo, no registrar otra entrega.")
        if actual.lista.finalidad == "ENTREGA" and estado in ("VERIFICADO", "NO_LOCALIZADO"):
            raise ValidationError("La verificación en archivo corresponde a listas de reingreso.")
        if actual.version != version_revisada:
            raise ValidationError("El documento tiene un cambio más reciente. Revisa su estado antes de continuar.")
        correccion = actual.estado != estado and (
            actual.estado in (actual.Estado.RECIBIDO, actual.Estado.VERIFICADO, actual.Estado.EN_PODER_COLEGIO, actual.Estado.NO_APLICA)
            or estado in (actual.Estado.PENDIENTE, actual.Estado.NO_APLICA)
        )
        if correccion:
            if not puede_corregir_documentacion(actor):
                raise PermissionDenied
            if confirmado is not True or not motivo:
                raise ValidationError("Confirma expresamente la corrección e indica su motivo.")
        if estado in (actual.Estado.OBSERVADO, actual.Estado.NO_LOCALIZADO) and not observaciones:
            raise ValidationError("Describe la observación del documento.")
        if (actual.estado, actual.observaciones) == (estado, observaciones):
            raise ValidationError("No se identificaron cambios en el documento.")
        fecha = timezone.now()
        estados_disponibles = (actual.Estado.RECIBIDO, actual.Estado.VERIFICADO, actual.Estado.EN_PODER_COLEGIO)
        recepcion = actual.fecha_recepcion if actual.estado == estado and estado in estados_disponibles else fecha if estado in estados_disponibles else None
        verificador_id = (
            actual.verificado_por_id if actual.estado == estado and estado != actual.Estado.PENDIENTE
            else actor.pk if estado != actual.Estado.PENDIENTE else None
        )
        historial = HistorialDocumento.objects.create(
            documento=actual, version=actual.version + 1, estado_anterior=actual.estado,
            estado_posterior=estado, actor=actor, fecha=fecha, motivo=motivo,
            observaciones=observaciones, observaciones_anteriores=actual.observaciones,
            fecha_recepcion_anterior=actual.fecha_recepcion, fecha_recepcion_posterior=recepcion,
            verificado_por_anterior_id=actual.verificado_por_id, verificado_por_posterior_id=verificador_id,
            token_operacion=token,
        )
        cantidad = models.QuerySet(model=DocumentoInscripcion).filter(pk=actual.pk, version=actual.version).update(
            estado=estado, observaciones=observaciones, fecha_recepcion=recepcion,
            verificado_por_id=verificador_id, version=actual.version + 1,
        )
        if cantidad != 1:
            raise ValidationError("El documento cambió durante el registro.")
        return historial, True


def resumen_documentacion(*, actor, inscripcion, version=None):
    if not puede_consultar_documentacion(actor):
        raise PermissionDenied
    actual = _inscripcion(inscripcion, bloquear=False)
    listas = ListaDocumental.objects.select_related("creada_por", "preparada_por").filter(inscripcion=actual)
    lista = listas.filter(version=version).first() if version is not None else listas.filter(vigente=True).first()
    documentos = list(DocumentoInscripcion.objects.select_related("requisito", "tipo_documento", "verificado_por").filter(lista=lista)) if lista else []
    configurada = bool(lista and lista.configurada and documentos)
    snapshot = lista.snapshot_configuracion if configurada else lista.snapshot if lista else {}
    distinto = bool(snapshot and any(snapshot.get(campo) != valor for campo, valor in _contexto(actual, antecedentes="tipo_ingreso" in snapshot).items()))
    completa = bool(configurada and not distinto and all(documento.aplicabilidad != "POR_DEFINIR" and (documento.aplicabilidad == "NO_APLICA" or not documento.obligatorio or documento.estado in (("VERIFICADO", "EN_PODER_COLEGIO", "NO_APLICA") if lista.finalidad == "ARCHIVO" else ("RECIBIDO", "EN_PODER_COLEGIO", "NO_APLICA"))) for documento in documentos))
    grupos = {}
    for documento in documentos:
        ultimo = documento.historial.first()
        documento.fecha_operacion = ultimo.fecha if ultimo else documento.fecha_recepcion
        titulo = ("Pendiente de definir requisito" if documento.aplicabilidad == "POR_DEFINIR"
                  else "No aplicables" if documento.aplicabilidad == "NO_APLICA" or documento.estado == "NO_APLICA"
                  else {"RECIBIDO": "Documentos recibidos", "VERIFICADO": "Documentos verificados",
                        "EN_PODER_COLEGIO": "Documentos en poder del colegio",
                        "NO_LOCALIZADO": "Documentos no localizados", "OBSERVADO": "Documentos pendientes"}.get(documento.estado,
                        "Documentos por verificar en archivo" if lista.finalidad == "ARCHIVO" else "Documentos por entregar"))
        grupos.setdefault(titulo, []).append(documento)
    return {
        "grupos": grupos.items(), "archivo": bool(lista and lista.finalidad == "ARCHIVO"),
        "versiones": ListaDocumental.objects.filter(inscripcion=actual).order_by("-version"),
        "puede_actualizar": bool(configurada and lista.vigente and puede_corregir_documentacion(actor)),
        "lista": lista, "documentos": documentos, "configurada": configurada, "completa": completa,
        "estado": "SIN_CONFIGURAR" if not configurada else "COMPLETA" if completa else "PENDIENTE",
        "mensaje": "Requisitos pendientes de configuración" if not configurada else "La lista corresponde a otra oferta o condición y requiere revisión." if distinto else "",
        "total": len(documentos), "obligatorios": sum(documento.obligatorio for documento in documentos),
        "recibidos": sum(documento.estado == "RECIBIDO" for documento in documentos),
        "pendientes": sum(documento.estado == "PENDIENTE" for documento in documentos),
        "observados": sum(documento.estado == "OBSERVADO" for documento in documentos),
        "no_aplica": sum(documento.estado == "NO_APLICA" for documento in documentos),
        "contexto_distinto": distinto, "puede_preparar": not configurada and puede_registrar_documentacion(actor),
        "puede_registrar": bool(lista and lista.vigente and not distinto and puede_registrar_documentacion(actor)), "puede_corregir": puede_corregir_documentacion(actor),
    }
