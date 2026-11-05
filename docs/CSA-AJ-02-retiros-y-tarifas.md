# CSA-AJ-02 — Retiro de estudiantes y tarifas 2027

Fecha: 4 de noviembre de 2026, America/Guatemala.

Se implementa el retiro académico con suspensión trazable de mensualidades
posteriores. Se actualizan las 23 tarifas de 2027 mediante revisiones nuevas,
conservando los expedientes y operaciones anteriores. No se ejecuta ningún retiro
en la base principal. CSA-07 continúa pospuesta.

## 1. Revisión y cierre anterior

Se confirmó `main`, HEAD inicial `edf8f97` y los 25 archivos de CSA-AJ-01.
La auditoría de archivos privados y `git diff --check` aprobaron. Las cuatro
pruebas focalizadas aprobaron en 10.948 segundos. Se creó exclusivamente el commit
local **`b5c223e`**, `CSA-AJ-01: correcciones de formulario y busqueda`, y se comprobó
el árbol limpio antes de comenzar esta etapa. No hubo push.

Se revisaron estados y formalización, correcciones académicas, obligaciones,
becas, mora, bloqueos de caja, reenvíos, anulaciones, reportes, dashboard,
destinatarios de eventos y versiones tarifarias. Las facultades de Dirección y
Coordinación para autorizar correcciones académicas cubren la nueva operación;
no se añade un permiso ni se cambia ninguna cuenta o grupo.

La consulta inicial encontró **nueve matrículas** —siete INSCRITO y dos
PREINSCRITO—, no seis. Todas se conservan. La aclaración anterior de que los datos
son de prueba no autoriza a borrarlos ni reajustarlos.

## 2. Procedimiento de retiro

Dirección o Coordinación Académica, con cuenta activa, contraseña inicial
completada, rol real y permisos vigentes de consulta y autorización académica,
abre la ficha y selecciona **Retirar estudiante**. Secretaría, Docente y cuentas
técnicas no obtienen esta facultad. El botón solo aparece para INSCRITO.

El formulario identifica estudiante y ciclo, solicita fecha efectiva, motivo y
confirmación expresa. El responsable y la hora de registro proceden del servidor.
La fecha debe encontrarse entre la formalización efectiva y la fecha local actual;
no se admiten retiros futuros ni anteriores a la inscripción. Abrir el formulario
no ejecuta el retiro. Solo POST con CSRF confirma la acción.

`RetiroInscripcion` conserva identificador, token, inscripción, fecha efectiva,
responsable, hora, motivo y evidencia de cuotas posteriores, pagos y mora. La
matrícula pasa a **RETIRADO**. No se borran expediente, procedencia, fotografía,
documentación, becas, pagos o comprobantes. El retiro es inmutable y único por
inscripción; repetir la misma operación devuelve su evidencia, y otro retiro se
rechaza. Las nuevas tablas no tienen permisos de escritura en Admin.

La suspensión y el estado académico se guardan en una misma transacción breve,
con el mutex y orden de bloqueo usados por los cobros. Si existe una corrección
académica pendiente incompatible, se exige resolverla antes de retirar.

## 3. Mes del retiro, suspensión y anticipos

La comparación utiliza el año del ciclo y el mes de cada obligación frente al
año/mes de la fecha efectiva. El mes del retiro y los anteriores conservan su
obligación. Los posteriores reciben un vínculo `suspension_retiro`; no se cambia
su importe histórico, descuento, financiamiento, habilitación original o calendario.

Por ejemplo, el retiro del 15 de mayo de 2027 conserva enero-mayo y suspende
junio-octubre. En octubre no quedan meses posteriores de cobro. Un retiro anterior
al año del ciclo suspende sus meses posteriores; uno después de octubre no inventa
cuotas nuevas. Las obligaciones se conservan aunque estén pagadas o cubiertas por beca.

Una cuota suspendida no admite otro cobro, incluso con POST manipulado. Su saldo
exigible y mora exigible son cero; el cálculo conserva por separado el saldo
histórico y los cargos registrados. No se calcula nueva mora sobre ella. Los
meses anteriores no se condonan y mantienen el procedimiento vigente de liquidación.
No se generan nuevas obligaciones de una matrícula retirada.

Los pagos anticipados, abonos históricos y movimientos de caja permanecen intactos.
Se señalan para revisión administrativa sin presentarlos como cuotas impagadas.
También se conserva y señala cualquier cargo de mora previo de una cuota suspendida.
El retiro no devuelve efectivo, anula cobros, crea comprobantes ni cambia custodia.

Si un cobro y un retiro concurren, el bloqueo común serializa su confirmación.
Si primero se confirmó el cobro, se conserva y el retiro registra su incidencia.
Si primero se confirmó el retiro, el cobro de la cuota suspendida se rechaza.
Un reenvío del pago ya confirmado recupera el original sin otro movimiento.

## 4. Consultas y conservación académica

La ficha muestra RETIRADO, fecha efectiva, responsable, hora, motivo y cuotas
suspendidas con incidencias. Listado y reportes permiten filtrar retirados sin
perder la búsqueda progresiva. El resumen conserva el total histórico y separa
retirados de inscritos activos. Excel y dashboard muestran la categoría correspondiente.

Estado de cuenta, reporte mensual y saldos institucionales excluyen cuotas
suspendidas de la deuda exigible, pero muestran sus pagos y tarifas históricas.
La recaudación académica y por cajero permanece derivada de los cobros originales;
no se resta dinero por retirar. La mora registrada en una suspensión se conserva
para revisión, sin presentarla como exigible. Las anulaciones y su conciliación
física continúan separadas.

El selector de destinatarios de eventos ya exige INSCRITO con respaldo vigente;
los retirados quedan fuera de nuevas incorporaciones. Las invitaciones, participantes
y pagos anteriores no se modifican. No hay reincorporación automática, eliminación
de matrícula ni una segunda inscripción del mismo estudiante en el mismo ciclo.

## 5. Oferta y matriz tarifaria

Diseño Gráfico y Perito en Mecánica Automotriz ya carecían de ofertas disponibles
en la matriz 2027. Se verificó que no aparecen en el formulario nuevo. Sus carreras
permanecen en el catálogo histórico; no se elimina ni desactiva ninguna otra carrera.
Se conservan exactamente las **23 combinaciones** disponibles.

| Nivel o carrera oficial | Grados | Inscripción | Mensualidad | Ofertas |
| --- | --- | ---: | ---: | ---: |
| Preprimaria | Prekinder, Kinder, Preparatoria | Q265.00 | Q155.00 | 3 |
| Primaria | Primero a Sexto | Q275.00 | Q165.00 | 6 |
| Básico | Primero | Q290.00 | Q215.00 | 1 |
| Básico | Segundo y Tercero | Q290.00 | Q240.00 | 2 |
| Magisterio Infantil Intercultural | Cuarto | Q365.00 | Q240.00 | 1 |
| Magisterio Infantil Intercultural | Quinto y Sexto | Q365.00 | Q265.00 | 2 |
| Perito Contador con Orientación en Computación | Cuarto | Q365.00 | Q240.00 | 1 |
| Perito Contador con Orientación en Computación | Quinto y Sexto | Q365.00 | Q265.00 | 2 |
| Perito en Administración de Empresas con Orientación en Computación | Cuarto | Q365.00 | Q240.00 | 1 |
| Perito en Administración de Empresas con Orientación en Computación | Quinto y Sexto | Q365.00 | Q265.00 | 2 |
| Bachillerato en Ciencias Biológicas | Cuarto y Quinto | Q390.00 | Q365.00 | 2 |

Dirección accede desde **Inscripciones → Tarifas 2027**. La pantalla compara valores
actuales y nuevos, solicita motivo y confirmación, y muestra el historial. Usa la
autoridad existente de configuración académica de Dirección, sin habilitarla para cobrar.
La revisión firmada identifica actor, token y las 23 versiones examinadas; un cambio
concurrente obliga a revisar de nuevo. GET nunca aplica tarifas.

Se reutiliza `TarifaAcademica`: se desactiva la versión anterior y se crea otra
revisión. La matriz vive en la configuración de actualización, no en los formularios
de cobro. `ActualizacionTarifaria` guarda autoridad, fecha, motivo y versiones
anteriores/nuevas. Un reenvío no duplica revisiones. Otra confirmación de una matriz
ya vigente deja evidencia sin crear nuevas tarifas.

El usuario indicó expresamente la cuenta **`direccion`** como autoridad. Se verificó
su habilitación institucional y se aplicó la matriz con el motivo **«Actualización
de tarifas 2027 autorizada para CSA-AJ-02»**. Quedaron 23 tarifas nuevas activas y
23 versiones anteriores conservadas. Ningún expediente, obligación, pago o comprobante
anterior cambió de importe. No se alteraron otros ciclos.

## 6. Respaldo y migraciones

Antes de escribir se creó un respaldo consistente mediante SQLite `mode=ro` y
`Connection.backup()`, verificando esquema, filas, integridad y claves foráneas:

```text
backups/csaaj02-20261105-003329-0646d2cc/previo.sqlite3
1,658,880 bytes
SHA-256 d622f8a7cd9a4031c49e40acd0c3e32f90211f53c095c5a9b4a1b9d5f935e97d
```

El nombre del respaldo utiliza UTC. Se revisaron SQL y dependencias de:

- `academico.0003_actualizaciontarifaria`: tabla de auditoría tarifaria.
- `inscripciones.0005_retiroinscripcion_and_more`: evidencia de retiro y ampliación
  de restricciones para RETIRADO con formalización conservada.
- `pagos.0013_mensualidad_suspension_retiro`: vínculo opcional de la cuota al retiro.

SQLite reconstruye la tabla de inscripciones para actualizar sus restricciones,
copiando todas sus columnas. Un ensayo en copia aislada conservó todas las filas
anteriores. Solo después se aplicaron las tres migraciones a la principal: **51
aplicadas**. No se cargaron retiros ni se asignaron suspensiones históricas.
Se añadieron dos ContentTypes, sin permisos nuevos ni asignaciones a cuentas.

Antes de aplicar las tarifas se creó y verificó otro respaldo:

```text
backups/csaaj02-20261105-005126-cd01754c/previo.sqlite3
1,712,128 bytes
SHA-256 cdfdedc2d66ef8bc82bb04dd6dde4a537d8fe241f7bce5f92c5762805a322b8d
```

La actualización utilizó el servicio autorizado y comprobó dentro de la transacción
que las demás tablas permanecían intactas. El primer verificador comparó fechas
convertidas por Django con texto SQLite y rechazó esa diferencia de tipos; la
transacción se revirtió completa. Se normalizó únicamente la comparación de lectura,
se comprobó la misma huella previa y se aplicó una sola actualización efectiva.
No se corrigieron datos para superar esa verificación.

## 7. Pruebas y revisión visual

Se conservan los 418 métodos anteriores, sin modificar sus archivos. Se añaden
seis escenarios agrupados: autoridad/CSRF/fechas/auditoría; meses y saldos;
anticipos/becas/mora; carrera concurrente y reenvíos; carreras excluidas; matriz
tarifaria y conservación histórica. Incluyen retiro en enero, mayo, octubre y
noviembre, rechazo de futuras fechas, retiro repetido, beca interna del 100 %,
financiamiento externo, estado de cuenta, dashboard, eventos y otro ciclo sin cambios.

Las 18 focalizadas de retiro/tarifas y ambos reportes aprobaron en 71.026 segundos.
Las seis nuevas finales aprobaron en 24.952 segundos. Durante el desarrollo se
ajustaron el detalle vacío de un retiro sin meses posteriores, el resumen Excel
para conservar sus nueve columnas y el formato ISO de la fecha HTML. Los errores
de preparación de QA se corrigieron sin alterar registros institucionales.

Chrome 157.0.8103.38 completó diez grupos de comprobaciones con WSGI real, SQLite
en memoria, medios y cuentas ficticias: 1440, 1024, 390 y 320 px; ficha, acción,
fecha inválida, POST con CSRF, suspensión, anticipos, filtros/búsqueda y tarifas.
Se confirmó una actualización ficticia y la lectura de Q265/Q155 en una inscripción
nueva. Se inspeccionaron capturas. No hubo desbordamientos en las pantallas revisadas
ni errores JavaScript. La corrección de fecha se revalida adicionalmente a 320 px.
No se declara certificación completa de accesibilidad.

La suite integral se ejecutó una sola vez: **424 pruebas aprobadas en 520.150
segundos**, sin fallos ni errores. No hubo cambios funcionales posteriores.
Las pruebas, incluyendo la carrera de dos conexiones,
usan exclusivamente bases aisladas. No se probaron pagos ni retiros sobre la principal.

## 8. Cierre y límites

`manage.py check` no detectó problemas; `makemigrations --check --dry-run` no
detectó cambios y `migrate --plan` no presenta operaciones pendientes. Permanecen
**51 migraciones aplicadas**. `git diff --check` aprobó.

La auditoría revisó 479 archivos candidatos sin secretos ni datos privados. Los
448 archivos anteriores fuera del alcance mantienen sus huellas, incluidos todos
los archivos de las 418 pruebas anteriores. El índice está vacío.

La comparación contra el respaldo preservó las columnas originales de las 61
tablas anteriores ajenas a tarifas y registros técnicos de migración. Las diferencias
autorizadas corresponden al catálogo tarifario, su auditoría, las nuevas estructuras
y los registros técnicos previstos. SQLite conserva la huella obtenida después de
la actualización tarifaria; su integridad es correcta y no hay infracciones de
claves foráneas. No se modificaron datos institucionales durante las pruebas.

La principal conserva nueve matrículas y cero retiros. `.env`, fotografías y logo
se conservan. No se abren o cierran jornadas, no se reciben pagos ni se cambian
custodios o habilitaciones. Los respaldos, SQLite y evidencia privada de
`tmp/csaaj02/` permanecen excluidos de Git.

Git queda en `main`, HEAD `b5c223e`, con CSA-AJ-02 sin staging ni commit. No se
ejecutan push, flush o despliegues. Quedan fuera de alcance devoluciones,
reincorporación, resolución financiera automática de anticipos o mora y CSA-07.
Las incidencias requieren revisión institucional; señalarlas no representa una
autorización para anular o devolver efectivo. La concurrencia se comprobó en
SQLite; otros motores requieren sus propias comprobaciones antes de adoptarlos.
