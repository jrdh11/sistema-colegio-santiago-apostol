"""Formularios explícitos: ningún campo administrativo procede del navegador."""

from datetime import date
from copy import deepcopy

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.academico.models import Carrera, CicloEscolar, Grado, Jornada, NivelEducativo, OfertaAcademica
from apps.core.permissions import has_institutional_permission
from apps.estudiantes.fotografias import MAX_FOTO_BYTES, preparar_fotografia
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado, Familia, FamiliaEncargado
from apps.pagos.forms import PagoInicialForm
from apps.pagos.policy import puede_registrar_cobro

from .constants import GUARDIAN_FIELDS, STUDENT_FIELDS
from .models import COLEGIO, Inscripcion, requiere_procedencia


PHONE_ERROR = "Ingresa un teléfono guatemalteco de ocho dígitos."


def ofertas_disponibles():
    return OfertaAcademica.objects.disponibles().filter(tarifas__activo=True).distinct()


def _model_errors(form, error, mapping=None):
    mapping = mapping or {}
    if hasattr(error, "message_dict"):
        for name, messages in error.message_dict.items():
            target = mapping.get(name, name)
            form.add_error(target if target in form.fields else None, messages)
    else:
        form.add_error(None, error)


from apps.pagos.beca_forms import CapturaBecaForm

class PreinscripcionForm(CapturaBecaForm):
    exigir_cui_nuevo = False
    exigir_cui_estudiante = False
    nombres = forms.CharField(label="Nombres", max_length=120)
    apellidos = forms.CharField(label="Apellidos", max_length=120, required=False, widget=forms.HiddenInput)
    primer_apellido = forms.CharField(label="Primer apellido", max_length=120, required=False)
    segundo_apellido = forms.CharField(label="Segundo apellido", max_length=120, required=False)
    fecha_nacimiento = forms.DateField(label="Fecha de nacimiento", input_formats=("%Y-%m-%d",), widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    sexo = forms.ChoiceField(label="Sexo", choices=(("", "Selecciona"), ("HOMBRE", "Hombre"), ("MUJER", "Mujer")))
    codigo_personal = forms.CharField(label="Código personal", max_length=64, required=False)
    cui = forms.RegexField(r"[0-9]{13}\Z", label="CUI del estudiante", required=False,
        error_messages={"invalid": "Introduce trece dígitos."},
        widget=forms.TextInput(attrs={"inputmode": "numeric", "maxlength": 13, "autocomplete": "off"}))
    fotografia = forms.FileField(label="Fotografía", required=False, help_text="JPEG o PNG, hasta 5 MiB.", widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png", "data-max-bytes": MAX_FOTO_BYTES}))
    posee_telefono_propio = forms.BooleanField(required=False, widget=forms.HiddenInput)
    telefono_propio = forms.RegexField(r"[0-9]{8}\Z", label="Teléfono propio", required=False, error_messages={"invalid": PHONE_ERROR}, widget=forms.TextInput(attrs={"inputmode": "numeric", "maxlength": 8, "autocomplete": "tel"}))
    direccion = forms.CharField(label="Dirección de residencia", max_length=500, widget=forms.Textarea(attrs={"rows": 2}))
    oferta = forms.ModelChoiceField(label="Oferta académica", queryset=OfertaAcademica.objects.none(), empty_label="Selecciona una oferta")
    jornada = forms.ModelChoiceField(label="Jornada", queryset=Jornada.objects.none(), required=False)
    nivel = forms.ModelChoiceField(label="Nivel", queryset=NivelEducativo.objects.none(), required=False)
    carrera = forms.ModelChoiceField(label="Carrera", queryset=Carrera.objects.none(), required=False)
    grado = forms.ModelChoiceField(label="Grado", queryset=Grado.objects.none(), required=False)
    tipo_ingreso = forms.ChoiceField(label="Modalidad de ingreso", choices=(("", "Selecciona"), *[(k,v) for k,v in Inscripcion.TipoIngreso.choices if k != "PENDIENTE"]))
    curso_grado_anterior = forms.NullBooleanField(label="¿Cursó el grado anterior?", required=False)
    curso_preparatoria = forms.NullBooleanField(label="¿Cursó Preparatoria?", required=False)
    dispone_codigo_personal = forms.NullBooleanField(label="¿Dispone de código personal?", required=False, help_text="Si dispone del código, puedes registrarlo en los datos personales.")
    inicio_ciclo_en_origen = forms.BooleanField(label="Inició este mismo ciclo en el establecimiento de origen", required=False)
    fecha_traslado = forms.DateField(label="Fecha del traslado", required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    referencia_verificacion_traslado = forms.CharField(label="Referencia de verificación administrativa", required=False, max_length=255, help_text="Dirección o Coordinación validan procedencia y calendario; Secretaría puede guardar el traslado pendiente sin referencia.")
    verificacion_traslado = forms.UUIDField(label='Código de verificación previa de traslado',required=False,help_text='Solicita la verificación a Dirección o Coordinación antes de inscribir un traslado.')
    estudia_en_colegio = forms.BooleanField(label="Estudió el año anterior en este colegio", required=False)
    establecimiento_origen = forms.CharField(label="Establecimiento de origen", max_length=255, required=False)
    tipo_establecimiento = forms.ChoiceField(label="Tipo de establecimiento", choices=(("", "Selecciona"), *Inscripcion.TipoEstablecimiento.choices), required=False)
    encargado_nombre_completo = forms.CharField(max_length=241, required=False, widget=forms.HiddenInput)
    encargado_nombres = forms.CharField(label="Nombres del encargado", max_length=120, required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    encargado_primer_apellido = forms.CharField(label="Primer apellido del encargado", max_length=120, required=False)
    encargado_segundo_apellido = forms.CharField(label="Segundo apellido del encargado", max_length=120, required=False)
    encargado_apellidos = forms.CharField(max_length=120, required=False, widget=forms.HiddenInput)
    encargado_telefono = forms.RegexField(r"[0-9]{8}\Z", label="Teléfono del encargado", error_messages={"invalid": PHONE_ERROR}, widget=forms.TextInput(attrs={"inputmode": "numeric", "maxlength": 8, "autocomplete": "tel"}))
    encargado_telefono_alternativo = forms.RegexField(r"[0-9]{8}\Z", label="Teléfono alternativo", required=False, error_messages={"invalid": PHONE_ERROR}, widget=forms.TextInput(attrs={"inputmode": "numeric", "maxlength": 8}))
    encargado_cui = forms.RegexField(r"[0-9]{13}\Z", label="CUI del encargado", required=False,
        error_messages={"invalid": "Introduce trece dígitos."},
        widget=forms.TextInput(attrs={"inputmode": "numeric", "maxlength": 13, "autocomplete": "off"}))
    parentesco = forms.ChoiceField(label="Relación con el estudiante", choices=(("", "Selecciona"), *EstudianteEncargado.Parentesco.choices))
    familia = forms.ModelChoiceField(label="Familia", queryset=Familia.objects.none(), required=False,
        empty_label="Crear familia independiente")
    especificacion_parentesco = forms.CharField(label="Especifica la relación", max_length=100, required=False)
    observaciones = forms.CharField(label="Observaciones internas", max_length=3000, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    encargado_seleccion = forms.CharField(required=False, max_length=1000, widget=forms.HiddenInput)
    sire_seleccion = forms.CharField(required=False, max_length=1000, widget=forms.HiddenInput)
    estudiante_existente = forms.UUIDField(required=False, widget=forms.HiddenInput)
    token_registro = forms.UUIDField(widget=forms.HiddenInput)
    confirmar_nuevo = forms.BooleanField(label="Confirmo que corresponde a otro estudiante y deseo crear un nuevo expediente", required=False)
    accion_registro = forms.ChoiceField(
        choices=(("PREINSCRIPCION", "Guardar preinscripción"), ("PAGO", "Inscribir y registrar pago")),
        required=False, widget=forms.HiddenInput,
    )

    def __init__(self, *args, actor, estudiante_existente=None, **kwargs):
        self.actor = actor
        self.estudiante = estudiante_existente
        self.posibles_duplicados = []
        super().__init__(*args, **kwargs)
        self.fields["cui"].required = self.exigir_cui_estudiante and not self.estudiante
        self.fields["primer_apellido"].required = self.exigir_cui_estudiante and not self.estudiante
        self.fields["encargado_nombres"].required = not self.estudiante
        self.fields["encargado_primer_apellido"].required = not self.estudiante and not self.data.get("encargado_seleccion")
        seleccion = self.data.get("encargado_seleccion") if self.is_bound else ""
        self.fields["encargado_cui"].required = self.exigir_cui_nuevo and not self.estudiante and not seleccion
        if seleccion:
            from django.core import signing
            try:
                firmado = signing.loads(seleccion, salt="inscripciones.encargado.seleccion.v1", max_age=7200)
                self.fields["familia"].queryset = Familia.objects.filter(
                    encargados__encargado_id=firmado["encargado"]
                ) if firmado["actor"] == actor.pk and firmado["registro"] == str(self.data.get("token_registro")) else Familia.objects.none()
            except (signing.BadSignature, KeyError, TypeError):
                self.fields["familia"].queryset = Familia.objects.none()
        else:
            self.fields["familia"].queryset = Familia.objects.none()
        self.fields["telefono_propio"].help_text = "Opcional. Si lo proporcionas, escribe ocho dígitos."
        self.puede_cobrar = puede_registrar_cobro(actor)
        self.fields.update({name: deepcopy(field) for name, field in PagoInicialForm.base_fields.items()})
        ofertas = ofertas_disponibles()
        self.fields["oferta"].queryset = ofertas.prefetch_related("tarifas")
        self.fields["oferta"].label_from_instance = self._etiqueta_oferta
        for campo, model in (("jornada", Jornada), ("nivel", NivelEducativo), ("carrera", Carrera), ("grado", Grado)):
            self.fields[campo].queryset = model.objects.filter(pk__in=ofertas.values_list(f"{campo}_id", flat=True)).distinct()
        if self.estudiante:
            for name in (*STUDENT_FIELDS, *GUARDIAN_FIELDS):
                if name in self.fields:
                    self.fields[name].required = False
                    self.fields[name].disabled = True
            self.initial["estudiante_existente"] = self.estudiante.numero_expediente
        for name, field in self.fields.items():
            if isinstance(field.widget, forms.HiddenInput):
                continue
            field.widget.attrs.setdefault("class", "form-check-input" if isinstance(field.widget, forms.CheckboxInput) else "form-select" if isinstance(field.widget, forms.Select) else "form-control")
            if name == "fecha_nacimiento":
                field.widget.attrs["max"] = timezone.localdate().isoformat()
            if field.help_text:
                field.widget.attrs["aria-describedby"] = f"{name}-help"
        if self.is_bound:
            self.marcar_errores()

    def marcar_errores(self):
        for name in self.errors:
            if name in self.fields:
                field = self.fields[name]
                describedby = f"{name}-help {name}-errors" if field.help_text else f"{name}-errors"
                field.widget.attrs.update({"aria-invalid": "true", "aria-describedby": describedby})

    def clean_fotografia(self):
        upload = self.cleaned_data.get("fotografia")
        if upload and not self.estudiante:
            return preparar_fotografia(upload)
        return None

    @staticmethod
    def _etiqueta_oferta(oferta):
        tarifa = next((item for item in oferta.tarifas.all() if item.activo), None)
        return f"{oferta} · Inscripción Q{tarifa.inscripcion:.2f} · Mensualidad Q{tarifa.mensualidad:.2f}" if tarifa else str(oferta)

    def clean(self):
        datos = super().clean()
        primero = " ".join((datos.get("primer_apellido") or "").split())
        segundo = " ".join((datos.get("segundo_apellido") or "").split())
        if primero:
            datos["primer_apellido"], datos["segundo_apellido"] = primero, segundo
            datos["apellidos"] = " ".join((primero, segundo)).strip()
            datos["apellidos_pendientes_revision"] = False
            if len(datos["apellidos"]) > 120:
                self.add_error("segundo_apellido", "Los apellidos completos exceden 120 caracteres.")
        elif not self.estudiante and (not datos.get("apellidos") or self.data.get("accion_registro") == "PAGO"):
            self.add_error("primer_apellido", "Introduce el primer apellido.")
        if not datos.get("encargado_seleccion"):
            for nombre in ("encargado_nombres", "encargado_primer_apellido", "encargado_segundo_apellido"):
                datos[nombre] = " ".join((datos.get(nombre) or "").split())
            datos["encargado_apellidos"] = " ".join((datos["encargado_primer_apellido"], datos["encargado_segundo_apellido"])).strip()
            if self.data.get("accion_registro") == "PREINSCRIPCION" and self.data.get("encargado_nombre_completo"):
                # Solo compatibilidad de la preparación histórica de pruebas.
                datos["encargado_nombre_completo"] = " ".join(self.data["encargado_nombre_completo"].split())
            else:
                datos["encargado_nombre_completo"] = " ".join((datos["encargado_nombres"], datos["encargado_apellidos"])).strip()
        accion = datos.get("accion_registro") or "PREINSCRIPCION"
        datos["accion_registro"] = accion
        if hasattr(self.data, "getlist") and any(len(self.data.getlist(name)) > 1 for name in self.fields if name not in ('meses_pago', 'documentos_confirmados')):
            self.add_error(None, "El formulario contiene campos repetidos. Abre un formulario nuevo.")
        if accion == "PAGO" and any(name not in {*self.fields, "csrfmiddlewaretoken"} for name in self.data):
            self.add_error(None, "El formulario contiene campos no permitidos.")
        if accion == "PAGO" and not self.puede_cobrar:
            self.add_error(None, "No tienes autorización para recibir cobros de inscripción.")
        elif not self.puede_cobrar and any(self.data.get(name) for name in PagoInicialForm.base_fields):
            self.add_error(None, "No tienes autorización para introducir datos de cobro.")
        administrativos = ("estado", "ciclo_escolar", "registrado_por", "fecha_registro", "fecha_formalizacion", "formalizado_por", "tarifa", "costo_inscripcion", "costo_mensualidad", "moneda", "saldo", "recibido_por", "fecha_confirmacion", "referencia", "token_operacion")
        if any(name in self.data for name in administrativos):
            self.add_error(None, "Los datos administrativos y las tarifas se determinan en el servidor.")
        oferta = datos.get("oferta")
        if accion == "PAGO" and self.puede_cobrar:
            pago = PagoInicialForm(self.data, costo=oferta.tarifa_vigente.inscripcion if oferta else None)
            if not pago.is_valid():
                for campo, errores in pago.errors.items():
                    self.add_error(campo, errores)
            else:
                datos.update(pago.cleaned_data)
        for campo in ("jornada", "nivel", "carrera", "grado"):
            seleccionado = datos.get(campo)
            if oferta and seleccionado and seleccionado.pk != getattr(oferta, f"{campo}_id"):
                self.add_error(campo, "La selección no coincide con la oferta académica.")
        if oferta:
            # La jornada definitiva procede de la oferta validada, incluso sin JS.
            datos["jornada"] = oferta.jornada
            if datos.get("tipo_ingreso") == Inscripcion.TipoIngreso.REINGRESO and datos.get("estudia_en_colegio"):
                datos["establecimiento_origen"] = COLEGIO
                datos["tipo_establecimiento"] = Inscripcion.TipoEstablecimiento.PRIVADO
            elif datos.get("tipo_ingreso") != Inscripcion.TipoIngreso.PRIMER_INGRESO and requiere_procedencia(oferta):
                if not datos.get("establecimiento_origen"):
                    self.add_error("establecimiento_origen", "Indica el establecimiento de origen.")
                if not datos.get("tipo_establecimiento"):
                    self.add_error("tipo_establecimiento", "Selecciona Público o Privado.")
            elif bool(datos.get("establecimiento_origen")) != bool(datos.get("tipo_establecimiento")):
                self.add_error("establecimiento_origen", "Completa el establecimiento y su tipo, o deja ambos vacíos para Prekinder.")
        if oferta and datos.get("tipo_ingreso"):
            from .ingreso import CAMPOS_INGRESO, validar_procedencia, validar_formalizacion
            candidato = Inscripcion(
                ciclo_escolar=oferta.ciclo_escolar, oferta=oferta,
                estudia_en_colegio=datos.get("estudia_en_colegio", False),
                establecimiento_origen=datos.get("establecimiento_origen", ""),
                tipo_establecimiento=datos.get("tipo_establecimiento", ""),
                **{c: datos[c] for c in CAMPOS_INGRESO if c in datos},
            )
            if self.estudiante:
                candidato.estudiante = self.estudiante
            verificacion = None
            if datos.get('tipo_ingreso') == Inscripcion.TipoIngreso.TRASLADO and (
                datos.get('verificacion_traslado') or datos.get('es_traslado')
            ):
                from .traslados import resolver_verificacion
                try:
                    verificacion=resolver_verificacion(datos,self.actor)
                    candidato.referencia_verificacion_traslado=datos['referencia_verificacion_traslado']
                    candidato.traslado_verificado_por=verificacion.verificado_por
                    candidato.fecha_traslado=datos['fecha_traslado']
                    candidato.inicio_ciclo_en_origen=datos['inicio_ciclo_en_origen']
                except ValidationError as error:
                    _model_errors(self,error)
            if datos.get("referencia_verificacion_traslado") and not verificacion:
                if has_institutional_permission(self.actor, "usuarios.autorizar_correcciones_inscripcion"):
                    candidato.traslado_verificado_por = self.actor
                else:
                    self.add_error("referencia_verificacion_traslado", "La verificación requiere Dirección o Coordinación Académica.")
            try:
                validar_procedencia(candidato)
                if accion == "PAGO":
                    validar_formalizacion(candidato)
            except ValidationError as error:
                _model_errors(self, error)
            if datos.get("dispone_codigo_personal") is False and datos.get("codigo_personal"):
                self.add_error("dispone_codigo_personal", "Se ha indicado un código personal en los datos del estudiante.")
        if datos.get("encargado_seleccion"):
            from .encargados import validar_encargado
            if self.estudiante:
                self.add_error("encargado_seleccion", "El expediente existente conserva su encargado principal.")
            else:
                try:
                    contacto = validar_encargado(actor=self.actor, seleccion=datos["encargado_seleccion"],
                                      token_registro=datos.get("token_registro"), datos=datos)
                    # El CUI del contacto compartido procede siempre del registro validado.
                    datos["encargado_cui"] = None
                    if self.exigir_cui_nuevo and not contacto.cui:
                        self.add_error("encargado_seleccion", "Este encargado no tiene CUI registrado. Debe completarse mediante el procedimiento autorizado antes de inscribir.")
                except ValidationError as error:
                    _model_errors(self, error)
        if datos.get("sire_seleccion") and not self.estudiante:
            from apps.estudiantes.sire import validar_seleccion
            try:
                validar_seleccion(actor=self.actor, seleccion=datos["sire_seleccion"],
                    token=datos.get("token_registro"), datos=datos)
            except ValidationError as error:
                _model_errors(self, error)
        if datos.get("familia") and not self.estudiante:
            from .encargados import validar_encargado
            try:
                if not datos.get("encargado_seleccion"):
                    raise ValidationError({"familia": "Selecciona un encargado registrado para usar su familia."})
                contacto = validar_encargado(actor=self.actor, seleccion=datos["encargado_seleccion"],
                    token_registro=datos.get("token_registro"), datos=datos)
                if not FamiliaEncargado.objects.filter(familia=datos["familia"], encargado=contacto).exists():
                    raise ValidationError({"familia": "La familia no está vinculada al encargado seleccionado."})
            except ValidationError as error:
                _model_errors(self, error)
        if self.estudiante:
            if datos.get("encargado_cui"):
                self.add_error("encargado_cui", "El CUI de un encargado existente se registra en su ficha autorizada.")
            if datos.get("estudiante_existente") != self.estudiante.numero_expediente:
                self.add_error(None, "El expediente seleccionado no coincide con la solicitud.")
            if not has_institutional_permission(self.actor, "usuarios.consultar_inscripciones"):
                self.add_error(None, "No tienes autorización para reutilizar expedientes existentes.")
            if oferta and Inscripcion.objects.filter(estudiante=self.estudiante, ciclo_escolar=oferta.ciclo_escolar).exclude(estado=Inscripcion.Estado.ANULADO).exists():
                self.add_error("oferta", "El estudiante ya tiene una inscripción vigente en este ciclo escolar.")
            if not self.estudiante.encargados.filter(principal=True).exists():
                self.add_error(None, "El expediente existente no tiene encargado principal; requiere revisión autorizada.")
            return datos
        if datos.get("estudiante_existente"):
            self.add_error(None, "Busca y selecciona el expediente existente antes de reutilizarlo.")
        fecha = datos.get("fecha_nacimiento")
        if fecha and fecha > timezone.localdate():
            self.add_error("fecha_nacimiento", "La fecha de nacimiento no puede ser futura.")
        for name in ("nombres", "apellidos", "encargado_nombres"):
            if name in datos:
                datos[name] = " ".join(datos[name].split())
                if not datos[name]:
                    self.add_error(name, "Este campo es obligatorio.")
        datos["posee_telefono_propio"] = bool(datos.get("telefono_propio"))
        if datos.get("parentesco") == "OTRO" and not datos.get("especificacion_parentesco"):
            self.add_error("especificacion_parentesco", "Especifica la relación del otro encargado.")
        if datos.get("parentesco") != "OTRO":
            datos["especificacion_parentesco"] = ""
        if all(datos.get(name) for name in ("nombres", "apellidos", "fecha_nacimiento")):
            posibles = Estudiante.objects.filter(nombres__iexact=datos["nombres"], apellidos__iexact=datos["apellidos"], fecha_nacimiento=datos["fecha_nacimiento"])
            if posibles.exists() and not datos.get("confirmar_nuevo"):
                self.add_error("confirmar_nuevo", "Hay un posible expediente coincidente. Revisa antes de crear uno nuevo.")
                if has_institutional_permission(self.actor, "usuarios.consultar_inscripciones"):
                    self.posibles_duplicados = list(posibles.order_by("pk")[:10])
        requeridos = ("nombres", "apellidos", "fecha_nacimiento", "sexo", "direccion")
        if all(name in datos for name in requeridos):
            estudiante = Estudiante(**{name: datos[name] for name in STUDENT_FIELDS if name in datos and name != "fotografia"})
            try:
                estudiante.full_clean()
            except ValidationError as error:
                _model_errors(self, error)
        if not datos.get("encargado_seleccion") and all(name in datos for name in ("encargado_nombres", "encargado_apellidos", "encargado_telefono")):
            encargado = Encargado(nombre_completo=datos.get("encargado_nombre_completo", ""), nombres=datos["encargado_nombres"], apellidos=datos["encargado_apellidos"], primer_apellido=datos.get("encargado_primer_apellido", ""), segundo_apellido=datos.get("encargado_segundo_apellido", ""), telefono=datos["encargado_telefono"], telefono_alternativo=datos.get("encargado_telefono_alternativo", ""), cui=datos.get("encargado_cui"))
            try:
                encargado.full_clean()
            except ValidationError as error:
                _model_errors(self, error, {"nombres": "encargado_nombres", "apellidos": "encargado_apellidos", "telefono": "encargado_telefono", "telefono_alternativo": "encargado_telefono_alternativo", "cui": "encargado_cui"})
        return datos


class FiltrosInscripcionForm(forms.Form):
    q = forms.CharField(label="Buscar", max_length=150, required=False, widget=forms.TextInput(attrs={"placeholder": "Nombre, código o expediente"}))
    ciclo_escolar = forms.ModelChoiceField(label="Ciclo escolar", queryset=CicloEscolar.objects.none(), required=False, empty_label="Todos los ciclos")
    jornada = forms.ModelChoiceField(label="Jornada", queryset=Jornada.objects.none(), required=False, empty_label="Todas las jornadas")
    nivel = forms.ModelChoiceField(label="Nivel", queryset=NivelEducativo.objects.none(), required=False, empty_label="Todos los niveles")
    carrera = forms.ModelChoiceField(label="Carrera", queryset=Carrera.objects.none(), required=False, empty_label="Todas las carreras")
    grado = forms.ModelChoiceField(label="Grado", queryset=Grado.objects.none(), required=False, empty_label="Todos los grados")
    estado = forms.ChoiceField(label="Estado", choices=(("", "Todos los estados"), *((valor, "Histórico sin formalizar" if valor == "PREINSCRITO" else etiqueta) for valor, etiqueta in Inscripcion.Estado.choices)), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo, model in (("ciclo_escolar", CicloEscolar), ("jornada", Jornada), ("nivel", NivelEducativo), ("carrera", Carrera), ("grado", Grado)):
            self.fields[campo].queryset = model.objects.all()
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"


class InscripcionPagoForm(PreinscripcionForm):
    exigir_cui_nuevo = True
    exigir_cui_estudiante = True
    from apps.pagos.mensual_models import MESES
    primer_ingreso_escolar = forms.BooleanField(label='Es su primer ingreso a un establecimiento educativo', required=False)
    es_traslado = forms.BooleanField(label='Es traslado', required=False)
    meses_pago = forms.TypedMultipleChoiceField(label='Mensualidades que desea pagar', choices=MESES,
        coerce=int, required=False, widget=forms.CheckboxSelectMultiple)
    documentos_confirmados = forms.Field(label='Documentación necesaria', required=False,
        widget=forms.CheckboxSelectMultiple)
    revision_cobro = forms.CharField(required=False, widget=forms.HiddenInput, max_length=8000)
    accion_registro = forms.ChoiceField(choices=(('REVISION','Revisar total'),('PAGO','Confirmar inscripción y efectivo'),
        ('DOCUMENTOS','Mostrar documentación')), widget=forms.HiddenInput)
    foto_revisada = forms.BooleanField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        from apps.pagos.policy import puede_registrar_mensualidad
        from .origen_formulario import simplificar_origen
        if args and args[0] is not None:
            args = (simplificar_origen(args[0], kwargs.get('estudiante_existente')), *args[1:])
        elif kwargs.get('data') is not None:
            kwargs['data'] = simplificar_origen(kwargs['data'], kwargs.get('estudiante_existente'))
        self.puede_cobrar_meses = puede_registrar_mensualidad(kwargs['actor'])
        super().__init__(*args, **kwargs)
        self.fields['meses_pago'].widget.attrs['class'] = 'monthly-selection'
        oferta = self.cleaned_data.get('oferta') if self.is_bound else None
        if oferta:
            self.fields['meses_pago'].choices = [(mes, f'{nombre} Q{oferta.tarifa_vigente.mensualidad:.2f}') for mes,nombre in self.MESES]
        self.fields['verificacion_traslado'].widget = forms.HiddenInput()
        for nombre in ('telefono_propio', 'encargado_nombre_completo'):
            self.fields[nombre].help_text = ''
            self.fields[nombre].widget.attrs.pop('aria-describedby', None)

    def clean(self):
        datos = super().clean()
        from .ingreso import es_prekinder, permite_primer_ingreso
        oferta = datos.get('oferta')
        if oferta and es_prekinder(oferta):
            if datos.get('estudia_en_colegio') or datos.get('es_traslado') or datos.get('verificacion_traslado'):
                self.add_error(None, 'Prekínder no requiere antecedentes escolares ni traslado.')
        if datos.get('primer_ingreso_escolar'):
            if not permite_primer_ingreso(oferta):
                self.add_error('primer_ingreso_escolar', 'Esta opción corresponde solo a Kínder, Preparatoria y Primero Primaria.')
            if datos.get('estudia_en_colegio') or datos.get('es_traslado') or datos.get('verificacion_traslado'):
                self.add_error('primer_ingreso_escolar', 'El primer ingreso sin estudios no puede combinarse con reingreso o traslado.')
            if datos.get('establecimiento_origen') or datos.get('tipo_establecimiento'):
                self.add_error('primer_ingreso_escolar', 'Un primer ingreso sin estudios no tiene establecimiento anterior.')
        if not self.puede_cobrar:
            self.add_error(None, 'Tu cuenta no está habilitada para registrar inscripciones con pago.')
        if datos.get('meses_pago') and not self.puede_cobrar_meses:
            self.add_error('meses_pago', 'Se requiere habilitación de mensualidades para incluir meses.')
        if any(k not in {*self.fields, 'csrfmiddlewaretoken'} for k in self.data):
            self.add_error(None, 'El formulario contiene campos no permitidos.')
        if datos.get('accion_registro') == 'PAGO' and datos.get('foto_revisada') and not datos.get('fotografia'):
            self.add_error('fotografia', 'Selecciona nuevamente la fotografía revisada antes de confirmar.')
        from .ingreso import fecha_local
        oferta = datos.get('oferta')
        if oferta and datos.get('tipo_ingreso') != 'TRASLADO':
            limite = CicloEscolar.objects.values_list('fecha_limite_ordinaria', flat=True).get(pk=oferta.ciclo_escolar_id)
            if limite and fecha_local() > limite:
                self.add_error(None, 'La fecha límite de inscripción ordinaria ha vencido. Solo puede formalizarse un traslado válido y verificado.')
        return datos

    def clean_documentos_confirmados(self):
        from apps.documentacion.services import normalizar_seleccion_inicial

        return normalizar_seleccion_inicial(self.cleaned_data['documentos_confirmados'] or [])


def edad_en_fecha(nacimiento, hoy=None):
    """Valor informativo compartible, sin almacenar la edad en el expediente."""
    hoy = hoy or timezone.localdate()
    if not isinstance(nacimiento, date):
        return None
    return hoy.year - nacimiento.year - ((hoy.month, hoy.day) < (nacimiento.month, nacimiento.day))
