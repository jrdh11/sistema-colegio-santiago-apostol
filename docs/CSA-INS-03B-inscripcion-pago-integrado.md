# CSA-INS-03B — Inscripción con pago completo y mensualidades integradas

Fecha: 3 de noviembre de 2026, America/Guatemala.

La nueva inscripción requiere liquidar matrícula y confirmar el efectivo. Puede
incluir mensualidades completas habilitadas de enero a octubre. Las consultas y
la revisión del resumen no crean estudiantes, pagos ni movimientos. Los registros
anteriores, aunque son de prueba según el usuario, se conservan.

## 1. Cierre anterior y dependencias

Se confirmó rama `main`, HEAD inicial `9147cf8`, y se revisaron los 22 archivos de
CSA-INS-03A: teléfono opcional, nombre canónico del encargado, selección integrada
y navegación Ir arriba. Las cuatro pruebas focalizadas aprobaron en 3.458 s.
La auditoría de exclusiones y `git diff --check` aprobaron. Se creó únicamente:

```text
c0e59db CSA-INS-03A: formulario de inscripcion simplificado
```

El árbol quedó limpio antes de esta etapa. No hubo push. Se conserva el informe
de eventos y el límite expresamente indeterminado de su diagnóstico histórico
de SQLite; esta etapa no atribuye retrospectivamente aquella actividad.

Se inspeccionaron registro, encargados, calendario, procedencia, formalización,
tarifas históricas, mensualidades, becas, mora, caja, custodia, anulaciones,
documentación, fotografías, reportes y dashboard. La dependencia principal era
la creación de una preinscripción antes del primer cobro y, para traslados, antes
de la verificación administrativa. El usuario autorizó expresamente una
**verificación previa de traslado sin matrícula** para conservar esa autoridad.

## 2. Flujo de Secretaría

1. Comprobar habilitación de inscripción y jornada vigente. El aviso inicial
   distingue caja cerrada, jornada anterior y EN_ARQUEO. El acceso a Caja se
   muestra según autoridad y permite abrir otra pestaña. No abre caja por sí solo.
2. Capturar estudiante, encargado, oferta y procedencia. Permanecen teléfono
   opcional, encargado compartido con selección validada, cámara privada e Ir arriba.
3. Seleccionar, opcionalmente, mensualidades. Ninguna está marcada inicialmente.
   Todo el año marca enero-octubre; desmarcarlo limpia y desmarcar un mes lo desactiva.
4. Usar **Revisar total**. El servidor muestra matrícula, meses, tarifa, descuento,
   principal, mora y total. No hay escrituras de negocio en esta revisión.
5. Confirmar explícitamente el efectivo total y pulsar **Confirmar inscripción y
   efectivo**. La inscripción termina INSCRITO únicamente después de todos los pagos.

La habilitación mensual es adicional e independiente. Sin ella se permite cobrar
solo matrícula y no se muestran casillas mensuales ejecutables. Dirección no
obtiene facultades de cajero por su rol. No se cambian permisos de cuentas existentes.

Se retira Guardar preinscripción. El servicio público anterior también rechaza
nuevas altas sin pago; no basta con manipular el POST. El escritor interno se usa
solo dentro de la transacción integrada. Su estado transitorio PREINSCRITO no se
confirma en la base si falla el cobro.

## 3. Importes, calendario e historial

Se usan Decimal y los servicios existentes de saldo, formalización y mensualidades.
El navegador estima; el servidor vuelve a calcular. La revisión firmada se vincula
a actor, token, oferta, tarifa, fecha, calendario y meses. Caduca a los 30 minutos
para operaciones nuevas. Si cambia el importe o calendario se exige otra revisión.
Un reenvío de una recepción existente devuelve su evidencia original, sin recobrar.

El pago de inscripción exige exactamente el saldo completo. No se aceptan nuevas
parcialidades. Los PREINSCRITO históricos permanecen: desde su ficha se utiliza
**Liquidar inscripción**, con tarifa histórica, fecha original y documentos
conservados. Las obligaciones se generan mediante el servicio existente cuando
se formaliza. Los pagos parciales anteriores y sus comprobantes no se reescriben.

Todo el año no anula restricciones de ingreso: requiere que los diez meses estén
habilitados. En un traslado se seleccionan solo los meses permitidos; una selección
anterior al ingreso se rechaza. No se inventan obligaciones ni vencimientos.

Una inscripción nueva todavía no posee una beca interna aprobada: solicitarla no
reduce el efectivo de esa operación. Una beca externa tampoco lo reduce. Para
expedientes históricos, los servicios conservan los descuentos internos aprobados,
incluida cobertura del 100 %, sin crear un pago de cero ni un movimiento ficticio.

La mora conserva su política previa: activación institucional, cinco días hábiles,
sexto día, enero exento y Q25 una vez por cuota. No se modifica su configuración.
Las obligaciones nuevas nacen al formalizar y la regla existente impide generar
mora retroactiva. Antes de pagar se reconsulta el saldo y la mora de cada cuota;
una discrepancia con el resumen provoca reversión completa y nueva revisión.

## 4. Traslados sin preinscripción

Dirección o Coordinación, con la autoridad existente de correcciones, puede abrir
**Verificar traslado antes de inscribir**. Registra nombre, nacimiento, oferta,
origen, fecha de traslado, referencia y confirmación. Se valida el calendario.
Solo crea evidencia de verificación, sin estudiante, matrícula, obligación o dinero.

Secretaría introduce su código en la inscripción. El servidor exige coincidencia
exacta del contexto revisado, revalida calendario y consume el código una sola vez
en la misma transacción del cobro. Conserva autoridad y fecha originales; no
transfiere esa facultad a Secretaría ni permite reutilizar la aprobación para otra
identidad u oferta. Un fallo del cobro revierte también el consumo del código.
No se asignan aprobaciones retrospectivas a expedientes existentes.

## 5. Atomicidad, archivos y comprobante

La confirmación es una transacción durable y utiliza el mutex institucional,
permisos actuales, jornada vigente y bloqueos existentes. Crea un pago de matrícula
y uno por cada mes con importe positivo; sus movimientos suman exactamente el
efectivo confirmado. **No hay otro movimiento por el total general.**

`RecepcionInscripcion` conserva una referencia común, revisión y desglose inmutables
en una relación uno a uno con el pago de inscripción. Los tokens mensuales se
derivan de la operación y mes. Los reintentos no duplican conceptos. Un fallo en
cualquier componente revierte expediente, encargado nuevo, obligaciones, pagos,
movimientos y comprobante; el servicio compensa el archivo privado nuevo.

El comprobante consolidado reutiliza el encabezado institucional y contiene
estudiante, ciclo/grado, fecha, cajero, conceptos, descuentos, mora, efectivo y
enlaces a comprobantes individuales. También se puede recuperar desde el
comprobante de matrícula con autorización para todos sus conceptos. Incluye la
leyenda **No constituye factura fiscal**. Una reversión posterior conserva el
importe histórico y se consulta en el comprobante individual y estado de cuenta;
no representa devolución física.

Los reportes y dashboard siguen utilizando los pagos y movimientos originales.
La recepción común no se suma como otro ingreso. No se modifican sus cálculos,
la caja compartida, custodia, becas, tarifas, eventos o reglas de anulación.

## 6. Formulario y seguridad

POST y CSRF, sesión activa, contraseña inicial completada y permisos se conservan.
Los campos y parámetros admitidos son cerrados. El ID del encargado mantiene su
selección firmada y no permite sobrescribir datos compartidos. Las nuevas tablas
no tienen permisos nativos de edición ni formularios de escritura en Admin.

El formulario conserva datos y meses ante errores. Con JavaScript la revisión y
errores se incorporan sin perder el archivo seleccionado o capturado. La cámara
mantiene la validación y almacenamiento privado anteriores. Sin JavaScript se
pueden elegir meses, revisar y confirmar; si se adjuntó fotografía en la revisión,
el navegador debe seleccionarla nuevamente antes del POST final. Se informa y
valida expresamente, evitando descartarla silenciosamente o almacenarla antes
del cobro. La foto sigue siendo opcional cuando no se seleccionó.

Una caja cerrada durante la captura rechaza la confirmación y conserva el formulario;
no hay alta parcial. No se ofrece una preinscripción alternativa. Las respuestas
privadas usan no-store; las rutas quedan cubiertas por la redacción privada existente.

## 7. Pruebas y revisión visual

Se conservan los 408 métodos anteriores y se agregan seis, con variantes de pago
completo, ausencia de caja/autoridad, meses individuales, diez meses, atomicidad y
fotografía, tarifas cambiantes, beca histórica, permisos, traslado autorizado y
comprobante. Se comprueba concordancia de recaudación y dashboard con la operación.

Las expectativas afectadas por la antigua creación sin pago se adaptan. Las
preparaciones históricas utilizan utilidades de pruebas que rechazan conexiones
no aisladas; conservan escenarios de pagos parciales antiguos, anulaciones y
preinscripciones sin reabrir esas facultades en servicios de producción. Los
métodos anteriores no se borran ni se duplican por herencia.

Las once pruebas focalizadas de integración y dashboard aprobaron en 7.544 s.
Las seis nuevas finales aprobaron en 3.972 s después del acceso al comprobante.
Además se comprobaron 35 escenarios HTTP/UX y las integraciones históricas durante
el desarrollo. Los errores de preparación detectados se corrigieron antes del cierre.

Una comprobación separada con dos conexiones y SQLite temporal verificó dos
reenvíos simultáneos: una inscripción, tres pagos y tres movimientos. En la carrera
contra inicio de arqueo, el cobro se rechazó sin operaciones parciales. Las huellas
institucionales permanecieron intactas durante esas pruebas.

Chrome 157.0.8103.38 verificó 1440, 1024, 390 y 320 px contra WSGI real y SQLite
en memoria: selección individual, Todo el año, desmarcado, total, revisión sin
escrituras, confirmación con CSRF, ficha y operación sin JavaScript. No hubo
desbordamientos ni errores JavaScript en el recorrido. Se inspeccionaron capturas
de móvil y escritorio. No se declara certificación completa de accesibilidad.

Se imprimió un comprobante ficticio de Q530, con matrícula y dos mensualidades,
en PDF carta de una página (612 × 792 puntos), con logo ficticio. Se renderizó y
revisó: identidad, conceptos, referencias y total completos. El logo real no se
utilizó ni sustituyó. Chrome, perfil y servidor temporales quedaron cerrados.
Evidencia privada excluida: `tmp/csains03b/`.

## 8. Migraciones y conservación

Se revisó el SQL de `inscripciones.0004_verificacion_previa_traslado` y
`pagos.0012_recepcion_inscripcion_integrada`. Crean exclusivamente dos tablas de
evidencia y sus restricciones; no reconstruyen ni actualizan tablas anteriores.
No cargan matrículas, pagos, verificaciones, permisos o recepciones ficticias.

Respaldo consistente mediante SQLite `mode=ro` y `Connection.backup()`, con
directorio de acceso local restringido:

```text
backups/csains03b-20261103-231049-be0632f7/respaldo-previo.sqlite3
Tamaño: 1.617.920 bytes
SHA-256: 3569c8aeb9cb95daceadb6befdb38f722180f1e580c5454317c5d8185375581e
```

Se compararon esquema y filas contra el origen, integridad y claves foráneas;
la base conservó su huella al respaldar. Un ensayo sobre copia aislada aplicó
ambas migraciones y confirmó tablas anteriores intactas y nuevas vacías.

Después de revalidar las huellas se aplicaron solamente ambas migraciones. Quedan
**48 migraciones aplicadas**, sin operaciones pendientes. La comparación de las
63 tablas anteriores conservó filas y esquema de negocio, cuentas, sesiones,
permisos, pagos, jornadas, fotografías y relaciones. Solo se agregan dos registros
de migración, dos ContentTypes y sus secuencias técnicas. Ambas tablas nuevas
permanecen vacías. Integridad `ok` y cero infracciones de claves foráneas.
`.env` y todos los archivos de `media/`, incluido el logotipo, conservan sus huellas.

## 9. Cierre y pendientes

La suite integral se ejecutó **una sola vez: 414 pruebas aprobadas en 97.698 s**,
sin fallos ni errores. Conserva los 408 métodos anteriores y agrega seis. La
comprobación AST confirmó su conservación. No hubo cambios funcionales posteriores.
Las bases de pruebas fueron aisladas y un control de conexión rechazó SQLite
principal; se utilizaron medios temporales.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
git diff --check
```

Los comandos se ejecutaron mediante los envoltorios de aislamiento o solo lectura
documentados en `tmp/csains03b/`. Resultado: check sin problemas, modelos sin cambios,
suite aprobada, plan sin pendientes y diff sin errores de espacios. Solo aparecen
avisos habituales LF/CRLF. La única escritura sobre la base principal fue la
migración estructural verificada; no se simularon operaciones institucionales allí.

Git permanece en `main`, HEAD `c0e59db`; CSA-INS-03B queda sin staging ni commit.
La auditoría revisó 463 candidatos, sin secretos locales, claves privadas o datos
excluidos. Los 411 archivos anteriores fuera del alcance conservan sus huellas.
SQLite, `.env`, fotografías, logo cargado, respaldos y evidencia temporal siguen
fuera de Git. No se ejecutan push, flush ni despliegues. CSA-07 sigue pospuesta.

Condiciones operativas: habilitaciones individuales, jornada vigente y calendario
validado. Los traslados requieren verificación administrativa previa; Todo el año
solo corresponde cuando los diez meses son elegibles. Sin JavaScript debe
reseleccionarse una fotografía después de revisar el resumen, si se adjuntó una.
Los expedientes históricos se regularizan desde su ficha, sin convertirlos de
oficio. La prueba concurrente corresponde a SQLite; otros motores requieren
verificación propia antes de adoptarlos. La etapa se detiene para revisión.

## 10. CSA-INS-03B.1 — Revisión operativa y consolidación

Fecha: 3 de noviembre de 2026, America/Guatemala. Las referencias anteriores a
"sin commit" describen el cierre original de implementación. Esta revisión
consolida exclusivamente CSA-INS-03B en el commit local autorizado
`CSA-INS-03B: inscripcion pagada y mensualidades integradas`.

Se confirmó `main`, HEAD previo `c0e59db`, y las 52 rutas de la etapa: 40
modificadas y 12 nuevas. Se revisaron servicios, formularios, vistas, evidencia,
dos migraciones, recursos, ajustes de pruebas históricas y este documento.
La auditoría de 463 candidatos no encontró datos privados ni secretos; SQLite,
`.env`, medios, fotografías, logo cargado, respaldos y temporales siguen excluidos.

Las diez pruebas focalizadas de pago integrado y formulario simplificado aprobaron
en **12.313 segundos**, sin fallos. Incluyen rechazo de parcialidades, permisos,
ausencia de caja, tarifas cambiantes, fallo del segundo concepto con reversión
completa, compensación fotográfica y reenvíos idempotentes. No se modifica código
funcional ni se añaden pruebas permanentes; no se repite la suite integral de 414.

Chrome temporal completó nueve grupos de comprobaciones sobre WSGI real, SQLite
en memoria, perfiles y medios privados de QA. Se recorrieron 1440, 1024, 390 y
320 px, resumen, selección/desmarcado de Todo el año, POST con CSRF, confirmación,
comprobante y formulario sin JavaScript. La cámara simulada utilizó getUserMedia:
captura, confirmación del archivo, liberación de transmisión y foto visible en
la ficha. Un error de validación conservó captura y datos sin crear registros.

El recorrido confirmó cuatro inscripciones: dos meses, un mes sin JavaScript,
solo matrícula con fotografía y Todo el año. Un encargado se reutilizó para tres
estudiantes sin duplicarlo ni modificar sus relaciones anteriores. Se generaron
cuatro listas documentales configuradas, con documentos pendientes, sin marcar
recepciones ficticias. Todas las matrículas terminaron INSCRITO con pago completo.

Se cotejaron **Q2,820.00** ficticios: cuatro pagos de inscripción y trece pagos
mensuales, exactamente **17 movimientos**. El resumen de caja coincide con esos
ingresos más su fondo y el reporte financiero muestra el mismo bruto académico.
La recepción común no agregó otro movimiento. No se crearon nuevas preinscripciones.

Se inspeccionaron capturas y PDF carta de los comprobantes: dos meses en una
página y año completo en dos, con los diez conceptos, referencias, logo ficticio
y total de Q1,650.00. No se detectaron desbordamientos ni errores JavaScript en
el recorrido. Al terminar Chrome apareció un aviso de conexión cerrada del
servidor temporal; las comprobaciones finalizaron con salida 0 y el servidor se
cerró. La evidencia queda excluida en `tmp/csains03b/cierre031/`.

**Hallazgos menores de presentación, sin impacto financiero:** en una posición de
desplazamiento móvil el botón Ir arriba se superpone a parte de la etiqueta de
confirmación, sin cubrir la casilla; en el PDF anual la referencia de mayo continúa
en la página siguiente. La información permanece completa. Se documentan para
una revisión visual posterior, sin rediseño ni corrección en esta consolidación.
No se identificaron defectos financieros o bloqueantes en los casos ejecutados.

`check`, `makemigrations --check --dry-run`, `migrate --plan` y `git diff --check`
aprobaron. Permanecen **48 migraciones aplicadas**, ninguna pendiente; no se
ejecutaron migraciones sobre la base principal. Su huella y las de `.env` y medios
coinciden con el cierre anterior. Se revalidaron filas, integridad y claves foráneas.
No se modifican cuentas, tarifas, pagos, estudiantes, caja o permisos institucionales.
No se ejecutan push, despliegue, flush ni CSA-07.
