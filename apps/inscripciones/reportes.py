"""Consultas administrativas de lectura, sin detalles ni autorizaciones de caja."""

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Case, CharField, Count, Exists, OuterRef, Prefetch, Q, Value, When
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce

from apps.core.constants import SCHOOL_YEAR
from apps.academico.models import Carrera, CicloEscolar, Grado, Jornada, NivelEducativo
from apps.core.permissions import has_institutional_permission, is_active_authenticated
from apps.core.role_catalog import ACADEMIC_COORDINATION, DIRECTION, SECRETARIAT
from apps.documentacion.models import DocumentoInscripcion, ListaDocumental
from apps.pagos.models import PagoInscripcion
from apps.estudiantes.models import EstudianteEncargado

from .forms import FiltrosInscripcionForm
from .models import Inscripcion
from .busqueda import filtrar_estudiantes as _search


ESTADOS_DOCUMENTALES = (("SIN_CONFIGURAR", "Sin configurar"), ("PENDIENTE", "Pendiente"), ("COMPLETA", "Completa"))
ESTADOS_MATRICULA = (*((valor, "Histórico sin formalizar" if valor == "PREINSCRITO" else etiqueta) for valor, etiqueta in Inscripcion.Estado.choices), ("REVISION", "Revisar matrícula"))
ESTADOS_VISIBLES = tuple(opcion for opcion in ESTADOS_MATRICULA if opcion[0] != "PREINSCRITO")
ETIQUETAS_DOCUMENTALES = dict(ESTADOS_DOCUMENTALES)
ETIQUETAS_MATRICULA = dict(ESTADOS_MATRICULA)
RELACIONES = ("estudiante", "ciclo_escolar", "oferta__nivel", "oferta__jornada", "oferta__carrera", "oferta__grado")
COLUMNAS = ("Expediente", "Estudiante", "Ciclo", "Jornada", "Nivel", "Carrera", "Grado", "Matrícula", "Documentación")


def puede_consultar_reportes(actor):
    return bool(
        is_active_authenticated(actor) and not actor.is_staff and not actor.is_superuser
        and actor.groups.filter(name__in=(DIRECTION, ACADEMIC_COORDINATION, SECRETARIAT)).exists()
        and has_institutional_permission(actor, "usuarios.consultar_inscripciones")
    )


def exigir_reportes(actor):
    # Reconsulta también al exportar; un objeto con caché de permisos no amplía acceso.
    actual = get_user_model().objects.filter(pk=getattr(actor, "pk", None)).first()
    if actual is None or not puede_consultar_reportes(actual):
        raise PermissionDenied
    return actual


def exigir_reporte_encargados(actor):
    actual = exigir_reportes(actor)
    if not actual.groups.filter(name__in=(DIRECTION, ACADEMIC_COORDINATION)).exists():
        raise PermissionDenied
    return actual


class FiltrosEncargadosForm(forms.Form):
    q = forms.CharField(label="Nombre o apellidos", required=False, max_length=120)
    telefono = forms.CharField(label="Teléfono", required=False, max_length=8)
    ciclo_escolar = forms.ModelChoiceField(label="Ciclo escolar", queryset=CicloEscolar.objects.all())
    jornada = forms.ModelChoiceField(label="Jornada", queryset=Jornada.objects.all(), required=False)
    nivel = forms.ModelChoiceField(label="Nivel", queryset=NivelEducativo.objects.all(), required=False)
    grado = forms.ModelChoiceField(label="Grado", queryset=Grado.objects.all(), required=False)
    carrera = forms.ModelChoiceField(label="Carrera", queryset=Carrera.objects.all(), required=False)
    parentesco = forms.ChoiceField(label="Parentesco", required=False,
        choices=(("", "Todos"), *EstudianteEncargado.Parentesco.choices))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs["class"] = "form-select" if isinstance(campo, (forms.ModelChoiceField, forms.ChoiceField)) else "form-control"

    def clean(self):
        datos = super().clean()
        if self.is_bound and (set(self.data) - set(self.fields) - {"page"}
                              or any(len(self.data.getlist(nombre)) != 1 for nombre in self.data)):
            raise ValidationError("Los filtros contienen parámetros desconocidos o repetidos.")
        return datos


def parametros_encargados(parametros):
    valores = parametros.copy()
    if "ciclo_escolar" not in valores:
        ciclo = CicloEscolar.objects.filter(anio=SCHOOL_YEAR).first() or CicloEscolar.objects.filter(activo=True).order_by("-anio").first()
        if ciclo:
            valores["ciclo_escolar"] = str(ciclo.pk)
    return valores


def consulta_encargados(*, actor, filtros):
    exigir_reporte_encargados(actor)
    if not filtros.is_valid():
        return EstudianteEncargado.objects.none()
    datos = filtros.cleaned_data
    ciclo = datos["ciclo_escolar"]
    inscripciones = Inscripcion.objects.filter(ciclo_escolar=ciclo).exclude(estado="ANULADO").select_related(
        "ciclo_escolar", "oferta__grado", "oferta__nivel", "oferta__carrera", "oferta__jornada")
    filtros_matricula = {
        "estudiante__inscripciones__ciclo_escolar": ciclo,
        "estudiante__inscripciones__estado__in": ("INSCRITO", "RETIRADO", "PREINSCRITO"),
    }
    for campo in ("jornada", "nivel", "grado", "carrera"):
        if datos[campo]:
            filtros_matricula[f"estudiante__inscripciones__oferta__{campo}"] = datos[campo]
    registros = EstudianteEncargado.objects.filter(**filtros_matricula)
    if datos["q"]:
        registros = registros.filter(Q(encargado__nombre_completo__icontains=datos["q"])
                                    | Q(encargado__nombres__icontains=datos["q"])
                                    | Q(encargado__apellidos__icontains=datos["q"]))
    if datos["telefono"]:
        registros = registros.filter(Q(encargado__telefono__icontains=datos["telefono"])
                                    | Q(encargado__telefono_alternativo__icontains=datos["telefono"]))
    if datos["parentesco"]:
        registros = registros.filter(parentesco=datos["parentesco"])
    return registros.select_related("encargado", "estudiante").prefetch_related(
        Prefetch("estudiante__inscripciones", queryset=inscripciones, to_attr="inscripciones_reporte")
    ).distinct().order_by("encargado__nombre_completo", "encargado_id", "estudiante__apellidos", "estudiante_id")


def fila_encargados(relacion):
    inscripcion = relacion.estudiante.inscripciones_reporte[0]
    oferta = inscripcion.oferta
    return (relacion.encargado.nombre_completo, relacion.encargado.telefono,
            relacion.descripcion_parentesco, relacion.estudiante.nombre_completo,
            oferta.grado.nombre, oferta.carrera.nombre if oferta.carrera_id else oferta.nivel.nombre,
            oferta.jornada.nombre, inscripcion.ciclo_escolar.anio, relacion.principal)


class FiltrosReporteForm(FiltrosInscripcionForm):
    documentacion = forms.ChoiceField(label="Documentación", required=False, choices=(("", "Todos los estados"), *ESTADOS_DOCUMENTALES))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["estado"].choices = (("", "Todos los estados"), *ESTADOS_MATRICULA)
        # El estado histórico sigue siendo consultable por URL sin figurar en el selector habitual.
        self.fields["estado"].widget.choices = (("", "Todos los estados"), *ESTADOS_VISIBLES)

    def clean(self):
        datos = super().clean()
        if self.is_bound and (
            set(self.data) - set(self.fields) - {"page"}
            or any(len(self.data.getlist(nombre)) != 1 for nombre in self.data if hasattr(self.data, "getlist"))
        ):
            raise ValidationError("Los filtros contienen parámetros desconocidos o repetidos.")
        return datos


def parametros_reporte(parametros):
    valores = parametros.copy()
    if "ciclo_escolar" not in valores:
        ciclo = CicloEscolar.objects.filter(anio=SCHOOL_YEAR).first()
        if ciclo:
            valores["ciclo_escolar"] = str(ciclo.pk)
    return valores


def consulta_reporte(*, actor, filtros):
    exigir_reportes(actor)
    if not filtros.is_valid():
        return Inscripcion.objects.none()
    datos = filtros.cleaned_data
    pagos = PagoInscripcion.objects.filter(inscripcion_id=OuterRef("pk"), estado="CONFIRMADO", reversion__isnull=True)
    listas = ListaDocumental.objects.filter(inscripcion_id=OuterRef("pk"), vigente=True, configurada=True, documentos__isnull=False)
    # Cast usa igualdad de texto: el lookup JSON de SQLite intentaría decodificar
    # los literales NUEVO/CONTINUA de la expresión exterior como documentos JSON.
    coincidentes = listas.annotate(
        _condicion_aplicada=Cast(KeyTextTransform("condicion", "snapshot_configuracion"), CharField()),
        _id_ciclo_escolar_id=Cast(KeyTextTransform("ciclo_escolar_id", "snapshot_configuracion"), CharField()),
        _id_oferta_id=Cast(KeyTextTransform("oferta_id", "snapshot_configuracion"), CharField()),
        _id_nivel_id=Cast(KeyTextTransform("nivel_id", "snapshot_configuracion"), CharField()),
        _id_grado_id=Cast(KeyTextTransform("grado_id", "snapshot_configuracion"), CharField()),
        _id_carrera_id=Cast(KeyTextTransform("carrera_id", "snapshot_configuracion"), CharField()),
    ).filter(
        _id_ciclo_escolar_id=Cast(OuterRef("ciclo_escolar_id"), CharField()),
        _id_oferta_id=Cast(OuterRef("oferta_id"), CharField()),
        _id_nivel_id=Cast(OuterRef("oferta__nivel_id"), CharField()),
        _id_grado_id=Cast(OuterRef("oferta__grado_id"), CharField()),
        _condicion_aplicada=OuterRef("_condicion_documental"),
    ).filter(
        Q(_id_carrera_id=Cast(OuterRef("oferta__carrera_id"), CharField()))
        | (Q(inscripcion__oferta__carrera_id__isnull=True) & (
            Q(snapshot_configuracion__carrera_id=None) | Q(snapshot_configuracion__carrera_id__isnull=True)
        ))
    )
    coincidentes = coincidentes.annotate(_tipo_aplicado=Cast(KeyTextTransform("tipo_ingreso", "snapshot_configuracion"), CharField())).filter(
        ~Q(snapshot_configuracion__has_key="tipo_ingreso") | Q(_tipo_aplicado=OuterRef("tipo_ingreso"))
    )
    for campo in ("curso_grado_anterior", "curso_preparatoria", "dispone_codigo_personal", "inicio_ciclo_en_origen"):
        coincidentes = coincidentes.annotate(**{"_dato_"+campo:Cast(KeyTextTransform(campo, "snapshot_configuracion"),CharField())}).filter(
            ~Q(snapshot_configuracion__has_key=campo) | Q(**{"_dato_"+campo:OuterRef("_doc_"+campo)})
        )
    for campo in ("establecimiento_origen", "tipo_establecimiento", "fecha_traslado"):
        coincidentes = coincidentes.annotate(**{"_dato_"+campo:Cast(KeyTextTransform(campo, "snapshot_configuracion"),CharField())}).filter(
            ~Q(snapshot_configuracion__has_key=campo) | Q(**{"_dato_"+campo:OuterRef("_doc_fecha_traslado" if campo=="fecha_traslado" else campo)})
        )
    faltantes = DocumentoInscripcion.objects.filter(lista__inscripcion_id=OuterRef("pk"), lista__vigente=True).filter(
        Q(aplicabilidad="POR_DEFINIR") |
        (Q(obligatorio=True) & ~Q(aplicabilidad="NO_APLICA") & ~Q(estado="NO_APLICA") &
         ((Q(lista__finalidad="ARCHIVO") & ~Q(estado__in=("VERIFICADO", "EN_PODER_COLEGIO")))
          | (Q(lista__finalidad="ENTREGA") & ~Q(estado__in=("RECIBIDO", "EN_PODER_COLEGIO")))))
    )
    registros = Inscripcion.objects.select_related(*RELACIONES).only(
        "estado", "estudia_en_colegio", "estudiante__numero_expediente",
        "estudiante__nombres", "estudiante__apellidos", "ciclo_escolar__anio",
        "oferta__jornada__nombre", "oferta__nivel__nombre", "oferta__carrera__nombre",
        "oferta__grado__nombre",
    ).annotate(**{
        "_doc_"+campo:Case(When(**{campo:True},then=Value("true")),When(**{campo:False},then=Value("false")),default=Value("null"),output_field=CharField())
        for campo in ("curso_grado_anterior","curso_preparatoria","dispone_codigo_personal","inicio_ciclo_en_origen")
    }).annotate(
        _doc_fecha_traslado=Coalesce(Cast("fecha_traslado",CharField()),Value("null")),
        _condicion_documental=Case(When(estudia_en_colegio=True, then=Value("CONTINUA")), default=Value("NUEVO"), output_field=CharField()),
    ).annotate(
        _pago_vigente=Exists(pagos), _lista_configurada=Exists(listas),
        _contexto_coincide=Exists(coincidentes), _documentos_faltantes=Exists(faltantes),
    ).annotate(
        estado_reporte=Case(
            When(estado="INSCRITO", _pago_vigente=False, then=Value("REVISION")),
            default="estado", output_field=CharField(),
        ),
        estado_documental=Case(
            When(_lista_configurada=False, then=Value("SIN_CONFIGURAR")),
            When(_contexto_coincide=True, _documentos_faltantes=False, then=Value("COMPLETA")),
            default=Value("PENDIENTE"), output_field=CharField(),
        ),
    )
    registros = _search(registros, datos.get("q", ""), "estudiante__")
    for campo in ("ciclo_escolar", "jornada", "nivel", "carrera", "grado"):
        if datos.get(campo):
            registros = registros.filter(**{campo if campo == "ciclo_escolar" else f"oferta__{campo}": datos[campo]})
    if datos.get("estado"):
        registros = registros.filter(estado_reporte=datos["estado"])
    if datos.get("documentacion"):
        registros = registros.filter(estado_documental=datos["documentacion"])
    return registros.order_by("estudiante__apellidos", "estudiante__nombres", "ciclo_escolar__anio", "pk")


def resumen_reporte(registros, *, distribuir=("jornada", "nivel", "grado", "carrera")):
    resumen = registros.aggregate(
        registros=Count("pk"), estudiantes=Count("estudiante_id", distinct=True),
        preinscritos=Count("estudiante_id", filter=Q(estado_reporte="PREINSCRITO"), distinct=True),
        inscritos=Count("estudiante_id", filter=Q(estado_reporte="INSCRITO"), distinct=True),
        retirados=Count("estudiante_id", filter=Q(estado_reporte="RETIRADO"), distinct=True),
        anulados=Count("estudiante_id", filter=Q(estado_reporte="ANULADO"), distinct=True),
        revision=Count("estudiante_id", filter=Q(estado_reporte="REVISION"), distinct=True),
    )
    distribuciones = []
    for campo, titulo in (("jornada", "Jornada"), ("nivel", "Nivel"), ("grado", "Grado"), ("carrera", "Carrera")):
        if campo not in distribuir:
            continue
        # Agrupa por identidad académica, no solo por nombres que pueden repetirse.
        claves = [f"oferta__{campo}_id", f"oferta__{campo}__nombre"]
        if campo == "grado":
            claves.append("oferta__nivel__nombre")
        grupos = registros.order_by().values(*claves).annotate(total=Count("estudiante_id", distinct=True)).order_by(*claves[1:])
        filas = [{"nombre": ((f"{grupo['oferta__nivel__nombre']} · {grupo['oferta__grado__nombre']}") if campo == "grado" else grupo[f"oferta__{campo}__nombre"]) or "Sin carrera", "total": grupo["total"]} for grupo in grupos]
        if campo != "carrera" or any(fila["nombre"] != "Sin carrera" for fila in filas):
            distribuciones.append({"titulo": titulo, "filas": filas})
    return {**resumen, "distribuciones": distribuciones}


def graficos_inscritos(registros):
    """Distribución de matrículas activas y respaldadas dentro de los filtros."""
    activos = registros.filter(estado_reporte="INSCRITO")
    graficos = []
    for campo, titulo in (("nivel", "Nivel"), ("jornada", "Jornada"),
                          ("grado", "Grado"), ("carrera", "Carrera")):
        claves = [f"oferta__{campo}_id", f"oferta__{campo}__nombre"]
        if campo == "grado":
            claves.append("oferta__nivel__nombre")
        grupos = activos.order_by().values(*claves).annotate(total=Count("pk")).order_by(*claves[1:])
        filas = [{"nombre": (f"{grupo['oferta__nivel__nombre']} · {grupo['oferta__grado__nombre']}"
                            if campo == "grado" else grupo[f"oferta__{campo}__nombre"]),
                  "total": grupo["total"]} for grupo in grupos
                 if campo != "carrera" or grupo["oferta__carrera_id"] is not None]
        mayor = max((fila["total"] for fila in filas), default=0)
        graficos.append({"titulo": titulo,
                         "filas": [{**fila, "porcentaje": round(fila["total"] * 100 / mayor) if mayor else 0}
                                   for fila in filas]})
    return {"total": activos.count(), "graficos": graficos}


def filtros_utilizados(filtros):
    if not filtros.is_valid():
        return []
    resultado = []
    for nombre, valor in filtros.cleaned_data.items():
        if valor not in (None, ""):
            etiqueta = ETIQUETAS_DOCUMENTALES.get(valor, valor) if nombre == "documentacion" else ETIQUETAS_MATRICULA.get(valor, valor) if nombre == "estado" else valor
            resultado.append({"nombre": filtros.fields[nombre].label, "valor": str(etiqueta)})
    return resultado


def fila_reporte(registro):
    return (
        registro.estudiante.codigo_expediente, registro.estudiante.nombre_completo,
        registro.ciclo_escolar.anio, registro.oferta.jornada.nombre, registro.oferta.nivel.nombre,
        registro.oferta.carrera.nombre if registro.oferta.carrera_id else "—", registro.oferta.grado.nombre,
        ETIQUETAS_MATRICULA[registro.estado_reporte], ETIQUETAS_DOCUMENTALES[registro.estado_documental],
    )
