# CSA-CAJA-02 — Apertura y cierre autónomos de Caja General

Fecha: 19 de octubre de 2026, America/Guatemala.

El personal de Secretaría con habilitación operativa vigente puede abrir, contar
y cerrar la única Caja General sin aprobación de Dirección ni de otra persona.
Dirección conserva consulta, supervisión y arqueos sorpresivos. La jornada real
anterior permanece intacta en **EN ARQUEO**; deberá resolverla una persona
actualmente habilitada desde la interfaz. No se abren o cierran jornadas reales
durante esta etapa. Los cambios quedan sin commit para revisión.

## 1. Revisión y autorización

Se confirmó exclusivamente el directorio CSA, rama `main` y HEAD `ee1653c`.
El único archivo previo sin rastrear era el informe de CSA-OPS-01 y se conserva
sin modificar ni versionar. Se revisaron modelos, servicios, vistas, formularios,
permisos, custodia, reportes y dashboard.

La política anterior exigía Dirección tanto en `cerrar_caja` como en la vista de
cierre; además rechazaba al contador como aprobador. La apertura adicional del
mismo día también requería Dirección. Estas condiciones se sustituyen por la
habilitación operativa actual del cajero, verificada nuevamente en el servidor.

| Facultad | Personal de caja habilitado | Dirección sin habilitación de cobro |
| --- | --- | --- |
| Consultar Caja | Operaciones propias y totales compartidos necesarios. | Consulta institucional. |
| Abrir, iniciar arqueo final y cerrar | Sí, sin segunda aprobación. | No obtiene estas facultades por consultar. |
| Realizar control intermedio | Sí, según la política operativa existente. | Sí, identificado como arqueo sorpresivo. |
| Entregar o recibir custodia | Mantiene requisitos bilaterales y de custodia vigente. | No obtiene autorización automática. |
| Administrar habilitaciones | No. | Desde Administración de usuarios. |

Operar requiere cuenta individual activa, contraseña inicial actualizada, rol
ordinario autorizado de Secretaría y habilitación auditada vigente de inscripción
o mensualidades, con las asignaciones coherentes de la política existente. Las
dos habilitaciones siguen siendo independientes. Consultar caja, pertenecer a
Secretaría o ser superusuario no basta por sí solo.

No se añaden permisos, se ejecuta `configurar_roles` ni se modifican usuarios,
grupos o habilitaciones reales. El permiso histórico de aprobación permanece en
el catálogo, pero no habilita el nuevo cierre operativo. No se concede a Dirección
facultad automática para recibir pagos.

## 2. Procedimiento cotidiano

1. En **Caja**, seleccionar **Abrir caja**, declarar el fondo realmente recibido y
   confirmar. Se permite Q0.00. Usuario, fecha y hora proceden del servidor. No puede
   existir otra jornada abierta o en arqueo. El fondo no es recaudación académica ni
   se arrastra automáticamente de la jornada anterior.
2. Para terminar, seleccionar **Realizar arqueo de cierre** y confirmar su inicio.
   Este POST pasa la jornada a **EN ARQUEO** y detiene nuevos cobros antes de contar.
   No se mantiene una transacción abierta mientras se cuenta. Si se abandona el
   formulario, la jornada permanece en arqueo; otro cajero habilitado puede terminarla.
3. Contar las trece denominaciones y guardar el arqueo. El servidor calcula contado,
   esperado y diferencia. Los campos vacíos equivalen a cero; solo se admiten
   cantidades enteras no negativas. Una diferencia exige observaciones.
4. En **Confirmar cierre**, revisar el último arqueo, los totales y las incidencias;
   confirmar expresamente. El mismo empleado puede contar y cerrar. Si existen
   diferencias o importes por conciliar, debe justificar y confirmar su revisión.
   No se solicita autorización de Dirección ni se editan importes para cuadrar.
5. Después del cierre, consultar su reporte. La siguiente jornada requiere otra
   apertura y su propio fondo. Una apertura adicional de la misma fecha conserva
   secuencia nueva, confirmación adicional, motivo y responsable; nunca reabre ni
   altera el cierre anterior y tampoco requiere aprobación de Dirección.

La confirmación del cierre es un paso explícito posterior al conteo, dentro de las
pantallas existentes. No se cierra automáticamente por guardar cantidades, por
medianoche, por consultar un reporte o por caducar una entrega.

## 3. Corte, concurrencia y custodia

El formulario de conteo conserva en la sesión la huella del corte de entradas
físicas y custodia, ligada al token del actor y a la jornada. No se acepta como
fuente una cifra esperada enviada por el navegador. Al guardar se revalida ese
corte. Para cerrar se exige el UUID del último arqueo y se comprueba nuevamente
el efectivo esperado contra los movimientos actuales, bajo el mutex de Caja
General. Un arqueo anterior o un esperado distinto exige revisar y recontar.

Apertura, inicio de arqueo, conteo, cierre, cobros y custodia conservan su orden de
bloqueo institucional y sus transacciones breves. Se mantiene la restricción SQL
de una sola jornada activa. El cierre utiliza una transición condicionada desde
`EN_ARQUEO`; los reenvíos del mismo responsable no vuelven a cerrar ni modifican
la evidencia. Otra persona no puede atribuirse un cierre ya ejecutado.

Las entregas pendientes siguen permitiendo cobros de terceros habilitados. Sus
cortes, conciliaciones de ingresos separados y confirmaciones personales desde
sesiones distintas se conservan. Una entrega vigente incompatible debe terminar,
cancelarse con motivo o caducar antes del arqueo final y cierre. No se requiere
tener custodia formal para abrir, contar o cerrar. La caducidad nunca transfiere
custodia ni crea efectivo. No se generan ingresos o egresos al cerrar o entregar.

## 4. Arqueos sorpresivos de Dirección

**Arqueo sorpresivo** reutiliza el control intermedio existente: inicio POST,
corte verificable, trece denominaciones, observaciones, responsable y fecha real.
No exige habilitación de cobro ni aprobación de otra persona. No cambia la jornada
a `EN_ARQUEO`, no modifica custodio y no detiene los cobros ordinarios.

Si llegan ingresos o cambia la referencia de custodia durante el conteo, el
servicio invalida el corte y exige otro corte y recuento. El control desactualizado
conserva su evidencia y no se presenta como confirmado. Las diferencias requieren
justificación y quedan disponibles para investigación posterior sin ajustar saldos.
Dirección puede auditar durante una entrega pendiente; la confirmación también
revalida el corte para detectar sus movimientos o el cambio de custodia.

La finalidad `SORPRESIVO` se registra al crear el control autorizado en el JSON
existente del corte, separada de la huella de sus componentes físicos. No procede
de campos POST elegidos por el navegador ni se recalcula por el rol futuro del
usuario. Los controles antiguos conservan su identificación de control intermedio.

## 5. Evidencia y compatibilidad histórica

No se cambian columnas, relaciones ni restricciones del esquema. Se reutilizan:

| Evidencia | Registro |
| --- | --- |
| Apertura | `abierta_por`, `fecha_apertura`, fecha operativa, fondo y token. |
| Conteo | `ArqueoCaja.contado_por`, fecha, versión, UUID, cantidades y justificación. |
| Cierre actual | `cerrada_por`, `fecha_cierre`, `arqueo_cierre`, incidencias y motivos. |
| Modalidad del cierre actual | Resumen inmutable con versión 2 y `modalidad_cierre=AUTONOMO`. |
| Cierre anterior | Sus campos y resumen originales; se presenta la aprobación histórica de Dirección. |

No se inventa un aprobador de Dirección para cierres autónomos. Los reportes
distinguen **Contado por**, **Cerrado por** y **Aprobado por Dirección (histórico)**
según la evidencia. La fecha antigua de conteo no se reemplaza por la fecha de
cierre. Para aperturas adicionales, la columna heredada `autorizado_por` registra
al cajero que confirma esa nueva apertura, junto con motivo y confirmación; no
afirma que exista una aprobación de Dirección.

Un arqueo anterior sin denominaciones continúa mostrando su importe histórico y
la indicación **sin desglose**, sin cantidades inventadas. Si se requiere otro
conteo, se crea una versión nueva y se conserva el anterior. No se permite editar
o eliminar arqueos, denominaciones, movimientos o cierres confirmados.

Los reportes reutilizan el encabezado y logotipo configurados. El dashboard de
Dirección identifica el último control sorpresivo y conserva avisos de diferencias;
además muestra la cantidad de cierres autónomos con incidencias registradas, de
todos los ciclos, incluso después de abrir otra jornada. Ese indicador expresa
evidencia registrada; no constituye una aprobación ni incorpora un flujo nuevo
para marcar incidencias como resueltas. Secretaría no obtiene cifras globales
adicionales por poder cerrar.

## 6. Jornada real anterior EN ARQUEO

La etapa no la cierra, no registra conteos reales, no altera su fecha operativa y
no abre otra jornada institucional. Para resolverla después:

1. Un cajero con habilitación vigente entra a **Caja → Confirmar cierre**.
2. Revisa el último arqueo, su responsable original, sus detalles o la indicación
   histórica sin desglose y el efectivo esperado. Comprueba físicamente el dinero.
3. Si el conteo requiere corrección, utiliza **Nuevo arqueo** y registra otra
   versión; después vuelve a revisar el cierre. El UUID revisado debe seguir siendo
   el último. El sistema vuelve a consultar los movimientos antes de confirmar.
4. Justifica el cierre fuera de fecha y, si corresponde, las diferencias o importes
   por conciliar, con sus confirmaciones expresas. Confirma el cierre directamente.
5. El registro conserva la fecha y persona del conteo original o de la nueva versión
   utilizada, identifica al cajero que cerró y guarda la hora efectiva del servidor.
   Después puede abrirse la jornada correspondiente con un fondo inicial expreso.

Una diferencia justificada no exige Dirección. Sigue siendo una incidencia de la
caja compartida para supervisión; no se atribuye automáticamente a una persona.
Una anulación administrativa sigue sin equivaler a una devolución física: no se
resta del efectivo esperado ni se inventan movimientos para compensarla.

## 7. Pruebas y verificación visual

Se agregan exactamente cinco pruebas: apertura y cierre HTTP por cajero con CSRF;
conteo y cierre propios con última versión e idempotencia; diferencia justificada
sin cambiar saldos; control sorpresivo de Dirección con corte desactualizado; y
resolución de jornada antigua conservando un cierre aprobado anterior.

Los 353 métodos anteriores se conservan. Se ajustan las expectativas que exigían
la aprobación antigua y las preparaciones que abrían o cerraban con Dirección.
Una preparación documental pasó a habilitar a su cajero antes de abrir; no se
eliminan sus verificaciones documentales o financieras. Las utilidades de prueba
usan servicios reales y cuentas ya habilitadas, sin bypass de producción.

Aprobaron 38 pruebas focalizadas de cierre, caja, denominaciones, custodia, relevos,
habilitaciones y dashboard en 21.225 segundos. Tras ajustar la preparación
documental, aprobaron once pruebas de esa integración, indicadores y los cinco
escenarios nuevos en 8.733 segundos.

Una comprobación adicional con conexiones simultáneas y archivo SQLite temporal
verificó dos aperturas, inicio de arqueo contra cobro, cierre contra nueva versión,
doble reenvío, entrega contra inicio de arqueo y dos cierres por personas distintas.
Se conservaron una apertura y un cierre efectivos, versiones coherentes, integridad
`ok` y cero infracciones. No se agregaron métodos de prueba por esa comprobación.
Los bloqueos e índices de otros motores SQL deberán probarse antes de utilizarlos.

Chrome completó **51 comprobaciones** con WSGI real, SQLite en memoria, cuentas y
logotipo ficticios, en 1440, 1024, 390 y 320 px. Se operaron mediante POST reales
la apertura, control sorpresivo, rechazo de corte desactualizado, inicio del arqueo,
conteo y cierre por la misma persona. Se verificaron errores de incidencia y de
motivo fuera de fecha; la jornada antigua ficticia se cerró sin JavaScript,
conservando al contador original. No se detectaron desbordamientos, recursos o
imágenes rotos, IDs duplicados, referencias de errores inválidas ni errores
JavaScript. No se declara certificación completa de accesibilidad.

Se generaron dos PDF carta de QA, 612 × 792 puntos: cierre autónomo de dos páginas
y arqueo sorpresivo de una. Se renderizaron e inspeccionaron todas sus páginas:
encabezado, responsables, trece denominaciones, diferencias y observaciones. El
caso ficticio conservó Q170.00 esperados, Q169.00 contados y Q1.00 de faltante, sin
alterar sus Q70.00 de recaudación o el fondo de Q100.00. Servidor, perfil temporal
y Chrome quedaron cerrados. La evidencia permanece excluida en `tmp/csacaja02/`.

Comandos finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

`check` sin problemas, modelos sin cambios y plan sin operaciones pendientes.
No se crean ni ejecutan migraciones sobre SQLite principal: permanecen las 37
aplicadas. No se necesita un nuevo respaldo para esta etapa porque no existen
escrituras institucionales; se conservan los respaldos anteriores verificados.

La única suite integral final aprobó **358 pruebas en 68.925 segundos**: se
conservan las 353 anteriores y se agregan cinco. No se repitió la suite integral.

## 8. Conservación, Git y pendientes

La verificación final confirmó las mismas huellas de SQLite principal, `.env` y
logotipo oficial y la igualdad por fila de las 50 tablas iniciales. Integridad
`ok`, cero infracciones de claves foráneas y la jornada real todavía en
`EN_ARQUEO`. La jornada anterior, los pagos,
movimientos, cuentas, permisos, expedientes y configuraciones reales quedan fuera
de las operaciones de prueba. No se restauran ni reinicializan datos.

Git continúa en `main`, HEAD `ee1653c`. CSA-CAJA-02 queda sin commit ni archivos
preparados, junto al informe previo de CSA-OPS-01, que permanece intacto. Los
modelos solo incorporan propiedades calculadas; no generan migraciones. Código,
plantillas, pruebas y documentación son versionables. SQLite, `.env`, medios,
fotografías, logo cargado, respaldos y temporales continúan excluidos.

La auditoría revisó 376 candidatos versionables, sin secretos ni archivos privados.
Los 346 archivos previos fuera del alcance conservan sus huellas, incluido el
informe de CSA-OPS-01. Los 353 métodos anteriores se conservaron por AST; solo se
agregaron los cinco previstos. `git diff --check` aprobó y el índice está vacío.

Pendientes operativos: resolver la jornada real desde la nueva interfaz y aplicar
la supervisión institucional de diferencias. La omisión OPS-I01 del historial de
conciliaciones en el reporte general de jornada continúa pendiente; debe adjuntarse
el reporte individual de entrega cuando haya ingresos posteriores conciliados.
No se introdujo una modificación adicional de ese reporte ajena al cambio de
responsables y modalidad de cierre.

Permanecen pendientes la conciliación física de anulaciones y las excepciones de
custodia por ausencia de personal. No se implementan devoluciones, depósitos,
retiros, pagos electrónicos, CSA-07, despliegues o cambios a WordPress. No se
modifican logo, tarifas, matrícula o servicios de recaudación. No se realiza commit
de esta etapa ni push. Se detiene para revisión.
