# CSA-CAJA-01.1 — Relevo de cajeros sin interrupción de cobros

Fecha: 18 de octubre de 2026, America/Guatemala.

Los cobros de inscripción y mensualidades continúan durante una entrega de
custodia. La entrega mantiene corte verificable, conteos separados, conciliación
bilateral y evidencia histórica. No se crean cajas por empleado ni ingresos o
egresos por transferir custodia. CSA-CAJA-01 y esta etapa permanecen sin commit.

## 1. Revisión y separación de responsabilidades

Se confirmó `main`, HEAD `388139405402f1201cc8b7635a9a1097c549aa05`, y los cinco
archivos pendientes de CSA-CAJA-01. Se conserva la reserva predeterminada de cinco
minutos, su configuración de 1 a 60, las etiquetas de habilitación y el procedimiento
auditado de Dirección. Las once pruebas iniciales de custodia y cajeros aprobaron
en 4.983 segundos. No se creó ningún commit ni se hizo push.

El bloqueo estaba en `jornada_para_cobro`, que invocaba la misma comprobación usada
por arqueos, cierres y nuevas entregas. Ahora invoca
`verificar_disponibilidad_operativa(..., cobro=True)`. Este modo conserva el mutex
institucional, la comprobación de jornada y la materialización auditada de caducidad,
pero permite cobrar con una entrega BORRADOR o PENDIENTE.

El modo restrictivo continúa en arqueo y cierre, y evita entregas simultáneas.
Los servicios originales de inscripción, mensualidad, parcialidades e idempotencia
no se reescriben. Pago y movimiento conservan su transacción, referencia, receptor
y unicidad. Una jornada EN_ARQUEO, cerrada o de otra fecha sigue rechazando cobros.

## 2. Relevo temporal y habilitaciones

Para cobrar no se requiere custodio principal, inicialización de custodia ni entrega
previa. Basta la habilitación individual del tipo de cobro y una jornada operativa
abierta, junto con las validaciones institucionales existentes. Otro empleado
habilitado puede cubrir almuerzo o ausencia sin esperar cinco minutos ni transferir
formalmente la custodia.

Dirección continúa creando Secretaría y gestionando por separado **Puede cobrar
inscripciones** y **Puede cobrar mensualidades** desde Ver cuenta. No se modifican
esos formularios, políticas o servicios. Habilitar, modificar o revocar conserva
auditoría; pertenecer a Secretaría no basta. Dirección, Coordinación, Docente y
superusuario técnico no reciben cobros automáticos.

## 3. Corte original e ingresos posteriores

La entrega conserva su corte original: fondo, movimientos, huella SHA-256 y conteo
por trece denominaciones. Una consulta compara los movimientos actuales con ese
corte y verifica que los originales, fondo y custodia siguen coincidiendo. Identifica
solo las entradas añadidas después, con hora, referencia, tipo, monto y cajero.
Los datos se muestran únicamente a las personas involucradas y Dirección; un tercer
cajero recibe el aviso agregado sin referencias privadas de la entrega.

Si llegan cobros durante el conteo original, el emisor debe declarar expresamente
que esos ingresos permanecieron separados. Su confirmación registra exclusivamente
el conteo correspondiente al corte inicial. No añade el nuevo dinero ni cambia
silenciosamente el esperado original. Si no puede afirmar la separación, debe
cancelar e iniciar otro corte con recuento completo.

Después del primer conteo, el emisor registra una propuesta de conciliación de todo
el efectivo posterior separado, mediante las mismas trece denominaciones. Se exige
confirmación, declaración de separación y justificación. El total físico separado
debe coincidir exactamente con los movimientos posteriores incluidos. Si existe
diferencia o el dinero se mezcló, se requiere otro corte y conteo de la totalidad;
no se cambia un saldo para forzar coincidencia.

`ConciliacionEntregaCaja` conserva propuesta UUID, movimiento/corte de referencia,
cantidades, importe, motivo, emisor, fecha, huella HMAC de sesión y token único.
No se edita ni elimina. Una nueva propuesta conserva todas las anteriores.
La conciliación se vincula al evento de custodia solo al aceptarse válidamente.

## 4. Confirmación bilateral y concurrencia

El receptor revisa el conteo original y la propuesta vigente, y confirma desde su
propia cuenta y sesión la recepción total y los ingresos separados. Ambos actores
deben conservar su habilitación; no se acepta autoentrega ni sesión ajena.

Dentro del mismo mutex de Caja General, el servicio vuelve a consultar todos los
movimientos y exige la última propuesta, su identificador, corte completo y huella
exactos. Si entró otro cobro desde la propuesta, la recepción falla sin cambiar de
custodio. El emisor debe contar nuevamente lo separado y proponer otra versión, o
cancelar y comenzar un corte completo. Los demás cajeros siguen cobrando.

Si la recepción obtiene primero el bloqueo, el cobro siguiente queda registrado
después de ese evento; no se atribuye retrospectivamente al conteo aceptado.
El bloqueo dura solo la transacción, nunca los minutos del conteo humano.

El total transferido se deriva del conteo original más el efectivo posterior contado.
Se conserva cualquier diferencia justificada del conteo original. No se crean pagos,
salidas o cambios de fondos. Esta conciliación de entrega no resuelve ni altera los
importes por conciliar de anulaciones administrativas.

La cancelación y caducidad mantienen su historial y al custodio anterior. Las
propuestas no amplían el vencimiento ni simulan recepción. El periodo de cinco
minutos limita la entrega y el bloqueo de cierre, no la facultad de cobrar.

## 5. Interfaz y reportes

El estado y detalle presentan: **Entrega de custodia pendiente. Los cobros continúan
habilitados para el personal autorizado**. Los ingresos posteriores aparecen solo
cuando existen. Se distingue el corte original, el conteo separado, propuesta vigente,
propuestas históricas y aceptación. Las anteriores están plegadas en pantalla y
pueden consultarse sin JavaScript; el reporte las incluye completas.

Se reutilizan las pantallas, formularios por denominación y encabezado institucional.
El reporte conserva el original y agrega referencias, cantidades, justificación y
total recibido de la conciliación aceptada. No cambia comprobantes de pago,
documentación estudiantil o logotipo.

Chrome temporal verificó **33 casos** con Django WSGI real y SQLite exclusivamente
en memoria: 1440, 1024, 390 y 320 px, cortes sin ingresos nuevos, ingresos durante
el conteo, versiones desactualizadas, propuesta vigente, ambas sesiones, recepción
POST/CSRF sin JavaScript y reporte. No se detectaron desbordamientos, IDs duplicados,
recursos rotos, referencias de error inválidas o fallos de contraste comprobados.
No se declara certificación completa de accesibilidad.

Se generó un PDF carta de tres páginas con logo ficticio, corte original y ambas
propuestas, incluida la aceptada. Se inspeccionaron capturas de escritorio, móvil
y las imágenes renderizadas de impresión. Chrome, perfil y servidor quedaron
cerrados; SQLite principal, `.env` y logo oficial mantuvieron sus huellas durante QA.
Evidencia privada excluida: `tmp/csacaja011/visual/`.

## 6. Respaldo y migración

Se detectó actividad de una sesión respecto al cierre anterior y se conservó.
El punto de comparación de esta etapa se tomó nuevamente antes de migrar; no se
restauró información para recuperar una huella antigua.

Respaldo consistente con origen de solo lectura y `sqlite3.Connection.backup()`:

```text
backups/csacaja011-20261019-011955-b39c0ec1/respaldo-previo.sqlite3
Tamaño: 1220608 bytes
SHA-256: 32b5b31d67462e99451d34280769e7af8054ec89e7088337392e82eb4dbefcbe
```

El nombre usa UTC, correspondiente al día 18 en Guatemala. Se verificaron esquema,
filas, integridad, claves foráneas y origen intacto al copiar. Inmediatamente antes
de migrar se comprobaron las huellas del origen, copia, `.env` y logotipo. El
respaldo y manifiesto permanecen excluidos de Git.

Se revisaron plan, dependencias y SQL de
`pagos.0007_conciliacion_entregas_sin_bloquear_cobros`, y se aplicó correctamente.
Crea la tabla de conciliaciones; agrega un indicador con valor inicial falso al
conteo y una relación opcional, inicialmente nula, al evento de custodia.
SQLite reconstruye esas dos tablas anteriores copiando todas sus columnas;
la comparación posterior confirmó sus valores conservados. No se asignan
conciliaciones, nuevas custodias ni conteos a evidencia anterior.

Se conservan las columnas y filas anteriores de las **46 tablas de negocio y
cuentas**, incluida la jornada real, pagos, movimientos, permisos y sesiones.
Se agregan solo una migración, un ContentType y el esquema nuevo; no se crean
permisos nativos ni se sincronizan roles. Se preservan las secuencias anteriores.
La nueva tabla está vacía en SQLite principal. Total: **37 migraciones aplicadas**;
integridad `ok`, cero infracciones de claves foráneas. `.env` y logo permanecen intactos.

## 7. Pruebas y Git

Se añadieron exactamente cuatro pruebas agrupadas: cobros de ambos tipos por dos
cajeros durante BORRADOR/PENDIENTE; movimientos posteriores, conciliación HTTP
bilateral y evidencia inmutable; propuestas obsoletas, separación y recuento; relevo
sin transferencia formal y respeto del arqueo y permisos.

Se conservan los 338 métodos anteriores. Solo se actualizan las expectativas que
dependían del bloqueo de cobros y los importes resultantes, más el texto del aviso.
Las sesenta pruebas focalizadas de pagos y personal aprobaron en 39.905 segundos.
Tras los ajustes finales, las quince de relevo, custodia y cajeros aprobaron en
7.679 segundos.

Una comprobación adicional con conexiones simultáneas sobre SQLite temporal
confirmó dos cajeros cobrando durante una entrega, un solo movimiento al repetir
el token y una recepción concurrente con otro cobro. Se mantuvo el corte original,
un único cambio válido de custodio, cuatro pagos y cuatro movimientos auténticos
de esa base aislada. Integridad `ok`, cero infracciones; ningún dato de esa prueba
se escribió en SQLite principal. Evidencia: `tmp/csacaja011/concurrencia.json`.

- Suite integral final: **342 pruebas aprobadas en 83.341 segundos**, conservando
  las 338 anteriores y agregando cuatro. Una sola ejecución integral al finalizar.
- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- `migrate --plan`: ninguna operación pendiente.

Git permanece en `main`, HEAD `3881394`, sin preparar archivos, commits nuevos o
push. Se conservan los cambios pendientes de CSA-CAJA-01; esta etapa también queda
sin commit. Se mantienen las exclusiones de datos, `.env`, fotografías, logo,
respaldos y evidencia temporal.

La auditoría final revisó **354 archivos candidatos**, sin secretos o archivos
privados. Los **333 archivos previos fuera del alcance** conservan sus huellas,
incluidos el detalle de habilitación y el reporte histórico de CSA-CAJA-01.
La huella de SQLite permanece igual a la obtenida inmediatamente después de migrar;
las pruebas y QA no cambiaron datos reales. `.env` y logo conservan sus huellas.
Se comprobaron los métodos de prueba anteriores, la modificación única de la
comprobación de caja para cobros y `git diff --check`. El índice está vacío;
solo se presentan los avisos habituales de conversión LF/CRLF.

## 8. Límites operativos

La separación física y ambas declaraciones deben corresponder a lo ocurrido: el
sistema no observa los billetes. Si el dinero se mezcló, hay diferencia o no puede
confirmarse su separación, corresponde cancelar y recontar bajo otro corte, con
los cobros de terceros habilitados. Una sucesión continua de ingresos puede exigir
renovar propuestas o iniciar otra entrega tras vencer el plazo.

La concurrencia se comprobó con SQLite. PostgreSQL y MariaDB requieren pruebas
propias de aislamiento y bloqueos. No se implementan retiros, devoluciones,
depósitos, nuevas cajas, cobros electrónicos, documentos digitales o CSA-07.
No se crean usuarios, habilitaciones, pagos o jornadas ficticias en la base real.
Se detiene esta etapa para revisión.
