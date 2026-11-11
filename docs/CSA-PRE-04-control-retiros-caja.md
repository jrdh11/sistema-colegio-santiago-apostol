# CSA-PRE-04 — Supervisión, cortes y retiros de Caja General

Fecha: 8 de noviembre de 2026, America/Guatemala.

La etapa conserva una sola Caja General. Las entradas por matrícula, mensualidad
y evento siguen siendo movimientos positivos individuales. Los retiros son otro
tipo explícito de `MovimientoCaja`: depósito bancario o pago a proveedor. No se
registran como ingresos negativos ni como anulaciones o devoluciones. Una
anulación administrativa continúa sin restar efectivo físico por sí sola.

## Apertura y fondo físico

La primera jornada sin cierre anterior conserva el fondo de inicialización
declarado y confirmado por el cajero habilitado. En aperturas posteriores, el
servidor propone el **último conteo físico de una jornada cerrada**, aunque la
fecha no sea consecutiva. El campo se presenta sin edición libre y el importe
no se suma a la recaudación del nuevo día. La validación se repite dentro del
mutex de Caja. Una diferencia exige una autorización excepcional de Dirección
con importe y motivo; se vincula una sola vez a la nueva jornada. La apertura
adicional del mismo día mantiene su confirmación y motivo independientes.

## Cortes y retiros

El corte es manual, opcional y no cierra la jornada. Las 16:00 de los días
hábiles son referencia operativa; no existe temporizador ni corte automático.
Cada corte inmutable registra actor, hora, huella de movimientos, ingreso y
retiro desde el corte anterior, y efectivo esperado acumulado. No genera
movimientos de dinero. Los controles y entregas de custodia anteriores conservan
su huella original cuando aún no existen retiros.

Un cajero habilitado registra la salida física con tipo, importe, destinatario,
referencia, motivo, observaciones opcionales, fecha del servidor y token único.
Si hay custodio asignado, solo él puede registrar el retiro. Se rechaza una
entrega de custodia pendiente, una jornada fuera de fecha o en arqueo, y un
retiro que deje menos de **Q500.00**. El máximo se recalcula dentro de la
transacción bajo el mutex de Caja: `max(efectivo esperado − Q500, Q0)`. La
restricción de token y el bloqueo evitan retiros duplicados o simultáneos por
encima del máximo. El depósito queda «Pendiente de comprobante» hasta registrar
después una referencia bancaria y fecha válida en evidencia separada; esa
confirmación no crea otro movimiento ni afirma que el banco recibió dinero
antes de su fecha. La salida a proveedor no inventa una factura contable.

## Cierre supervisado y arqueo

El cajero inicia el arqueo final y registra las trece denominaciones. Esa
transición a `EN_ARQUEO` detiene cobros y retiros. Si falta conteo, la revisión
ofrece el enlace **Realizar Arqueo**. Cuadrado, faltante y sobrante tienen texto
y colores diferenciados, también en el resultado dinámico.

El cajero solicita el cierre de la última versión; la solicitud conserva su
resumen, huella de caja, diferencias, justificaciones, actor y fecha. Una
persona distinta con permiso institucional real `aprobar_cierre_caja` aprueba
o rechaza. Dirección conserva su permiso de grupo; Coordinación Académica y
Docente requieren asignación individual explícita. El cambio de contexto
familiar no permite entrar a Caja. No se asignan permisos en esta etapa.
El supervisor vuelve a consultar importes, anulaciones, movimientos, custodia
y última versión antes de cerrar; una revisión desactualizada no se aprueba.
El cajero puede cancelar con motivo el procedimiento pendiente y reanudar la
jornada para un nuevo corte. La aprobación conserva solicitud y supervisor en
un resumen de versión 3. Los cierres autónomos y aprobados anteriores mantienen
su evidencia, responsables y formato histórico.

## Reportes y seguridad

Los resúmenes separan fondo inicial, ingresos por tres conceptos, depósitos,
pagos a proveedores, anulaciones, neto administrativo, esperado y diferencias.
El reporte de jornada muestra cada retiro, estado bancario, cortes y decisiones
de cierre. El informe por intervalo suma ingresos y retiros, pero presenta el
fondo de la primera jornada y el efectivo esperado de la última para evitar
sumar varias veces un fondo trasladado. Las listas de operaciones ajenas
mantienen el alcance de consulta institucional. Las rutas de escritura son POST
con CSRF, sesión activa y verificación de permisos en el servidor.

## Migración y conservación

Se creó el respaldo consistente excluido de Git
`backups/csa-pre04-20261108-150922/previa.sqlite3`, SHA-256
`b254fdc93230eaddef5bbb9cb2b0f8e4e5f7545ddc3d1396679323ab1ce49e0d`.
El SQL de `pagos.0016_pre04_control_caja` no contiene UPDATE ni DELETE;
SQLite reconstruye tablas para ampliar restricciones y copia todas sus columnas
anteriores. El ensayo en copia conservó las 74 tablas de datos anteriores,
con integridad `ok` y cero claves foráneas huérfanas. Se aplicó solo esa
migración a SQLite local. El cotejo posterior preservó las filas y columnas
previas de las **75 tablas anteriores** (incluida la de migraciones, cuyos
registros previos no cambiaron). Las cuatro tablas nuevas están vacías.
Permanecen intactas la jornada en arqueo y la evidencia anterior. Son **58
migraciones aplicadas**. No hubo retiros, cierres, autorizaciones o cortes
operativos en la base principal, ni acceso al VPS o PostgreSQL.

## Pruebas y estado

Las pruebas nuevas usan SQLite y medios aislados. Cubren traslado de fondo,
excepción, corte, dos retiros, límite Q500, evidencia bancaria, separación de
supervisor, cancelación, permiso individual, reversión posterior y rutas de
consulta. Un ensayo concurrente con SQLite temporal confirmó una sola salida
cuando dos retiros de Q1,500 competían por Q2,000 retirables; el segundo se
rechazó. Las 100 pruebas focalizadas del módulo Pagos aprobaron; las pruebas
históricas de cierre se ajustaron a la política supervisada conservando sus
métodos. Una primera suite integral detectó una expectativa histórica que
permitía a Dirección aprobar un arqueo contado por esa misma cuenta. Se ajustó
la prueba para exigir un supervisor distinto con permiso explícito; la prueba
focalizada pasó. La suite integral final aprobó **462 pruebas en 129.763 s**,
sin fallos ni errores: 456 anteriores y seis nuevas.
Después solo se ocultó en la revisión el enlace de aprobación a quien había
contado el arqueo; las seis pruebas focalizadas nuevas volvieron a aprobar.

`manage.py check` no encontró problemas, `makemigrations --check --dry-run`
no detectó cambios y `migrate --plan`, con SQLite principal abierto en solo
lectura, no mostró operaciones. `git diff --check` aprobó. El cotejo final de
solo lectura confirmó las 75 tablas anteriores conservadas, cuatro nuevas
vacías, integridad `ok` y cero claves foráneas huérfanas. La concurrencia se
ensayó sobre SQLite temporal; el bloqueo de PostgreSQL deberá comprobarse
antes de operar allí. No se ejecutaron pruebas ni migraciones en el VPS.

## Revisión final de cierre

Se verificó que el servidor devuelve 403 al POST directo de aprobación tanto
al solicitante como al contador del arqueo, incluso si después reciben un rol
y el permiso supervisor efectivos. En un cierre ficticio con Q100 de faltante,
la diferencia permaneció en el arqueo y el resumen histórico después de la
siguiente apertura con fondo excepcional autorizado. Un depósito ficticio
quedó visible como pendiente después de cerrar la jornada; su evidencia
bancaria se registró posteriormente por POST y el reporte mostró el cambio de
estado, sin otro movimiento. El servicio rechazó un retiro que habría dejado
menos de Q500. Las once pruebas focalizadas de PRE-04 y cierres históricos
aprobaron con SQLite aislada. No se cambió lógica funcional tras la suite
integral de 462 pruebas.

La implementación se preparó en `main` sobre HEAD `bd772aa`, sin push ni
despliegue. SQLite, `.env`, fotografías, logotipo, medios, respaldos y
evidencia temporal permanecen excluidos de Git. CSA-07 sigue pospuesta.

## Compatibilidad PostgreSQL preparada — 9 de noviembre de 2026

La sexta prueba PRE-04 utilizaba `self.registrar()`, que llama a
`preinscripcion_historica`, y después `pago_inscripcion_historico`. Estas fixtures
rechazan correctamente PostgreSQL porque solo reproducen datos anteriores a
la política de inscripción pagada en SQLite en memoria. La prueba ahora crea
una inscripción y su pago completo mediante el formulario vigente, con nombres
ficticios y la Caja abierta. Después solicita el cierre, ejecuta una reversión
administrativa y comprueba que la evidencia de reversiones cambia aunque el
efectivo físico esperado no cambie; el cierre rechaza la revisión anterior.
`testing_historico.py` no se modificó.

La prueba adicional `RetirosPostgreSQLTests` usa `TransactionTestCase`, dos
conexiones PostgreSQL con procesos distintos y la transacción real del servicio
de retiros. Ambas intentan retirar Q1,500 de una jornada ficticia con Q2,500.
Debe quedar un solo retiro y Q1,000 en caja; el segundo intento debe rechazarse.
Las clases comprueban antes de crear datos que la base sea SQLite en memoria o
PostgreSQL con nombre exacto `test_csa_test`. La carrera PostgreSQL se omite
deliberadamente en SQLite, que conserva sus pruebas anteriores.

En Windows, las siete pruebas focalizadas descubiertas terminaron con **seis
aprobadas y una omisión PostgreSQL**, usando SQLite en memoria y medios
temporales. `manage.py check`, `makemigrations --check --dry-run` y
`git diff --check` aprobaron. Hay un servicio PostgreSQL local activo, pero
no existe una conexión de prueba `test_csa_test` configurada en este entorno;
por ello no se ejecutó ni se atribuye un resultado local a ese motor.

En Ubuntu, con las demás variables seguras de prueba ya cargadas y un usuario
de PostgreSQL de pruebas **sin acceso a la base institucional**, ejecutar desde el
proyecto:

```bash
DJANGO_SETTINGS_MODULE=config.settings_production CSA_DB_NAME=csa_test \
  .venv/bin/python manage.py test \
  apps.pagos.test_pre04_control_caja apps.pagos.test_pre04_postgres \
  --keepdb --noinput
```

Django utiliza `csa_test` como nombre base y `test_csa_test` como base efectiva
del test runner. No configurar `CSA_DB_NAME=test_csa_test`, que produciría otro
prefijo. El nombre efectivo se valida en las clases antes de sus fixtures.
La prueba PostgreSQL queda pendiente de ejecución en Ubuntu; no se atribuye un
resultado a ese motor. No se requieren migraciones adicionales ni despliegue.

## CSA-PRE-04.2 — Retiros nuevos solo para depósitos bancarios

Fecha: 10 de noviembre de 2026, America/Guatemala. La corrección de apertura
anterior quedó en el commit local `32550f7`, sin push. Esta etapa permanece sin
commit. El formulario de retiro ya no ofrece pagos a proveedores ni exige una
referencia bancaria antes de entregar el efectivo al banco. El servicio y la
validación del modelo rechazan nuevos retiros `PROVEEDOR`, también ante POST
manipulado; el fondo mínimo Q500, custodia, token y permisos no cambian. La
categoría y las filas antiguas `PROVEEDOR` se conservan para consulta histórica.

La evidencia posterior pide número de boleta, fecha y monto depositado. El
servidor exige que el monto coincida exactamente con el retiro, normaliza la
boleta y no admite reutilizarla ni añadir otra evidencia al mismo movimiento.
La referencia bancaria y las observaciones son opcionales. El historial anterior
conserva su referencia original: sus nuevos campos quedan vacíos, sin atribuirle
una boleta ni un monto que no registró. El reporte permite completar depósitos
pendientes aun con jornada cerrada y distingue los comprobados; los controles
interactivos añadidos no forman parte de la impresión.

La migración `pagos.0017_pre04_depositos_bancarios` agrega dos columnas
opcionales y únicas donde corresponde. El SQL SQLite revisado conserva todas
las columnas anteriores y reconstruye una vez la tabla de evidencias; el
ajuste `blank/default` de referencia cambia solo el estado Django porque no
altera la columna SQL. No se aplica la migración a SQLite principal ni a
PostgreSQL en esta etapa. Antes de aplicarla a datos institucionales deberán
respaldarse y cotejarse las filas existentes. La prueba en SQLite en memoria
aplicó la migración y comprobó evidencias nuevas y registros históricos
sintéticos. Las doce pruebas focalizadas de Caja y concurrencia descubiertas
terminaron con once aprobadas y una omisión PostgreSQL esperada. `check`,
`makemigrations --check --dry-run` y `git diff --check` aprobaron. La ejecución
PostgreSQL queda pendiente en Ubuntu; no se afirma compatibilidad empírica allí.

## CSA-PRE-04.3 — Corte diario desde las 16:00

Fecha: 10 de noviembre de 2026, America/Guatemala. PRE-04.2 quedó en el
commit local `c7a6111`, sin push. El corte es manual, a partir de las 16:00
de la fecha operativa vigente. Se usa una sola hora local capturada dentro de
la transacción. Si no hubo ingresos, el corte no es obligatorio; puede
registrarse un primer corte sin movimientos. Después no se admite otro corte
del mismo período sin movimientos nuevos. Los movimientos posteriores a las
16:00 siguen permitidos y pueden incluirse en un corte complementario de esa
jornada. No hay cierre automático, bloqueo de cobros ni temporizador.

La vista previa y el historial muestran fecha y hora, saldo anterior,
ingresos, retiros y saldo actual. El saldo anterior se deduce de la instantánea
inmutable del corte: saldo actual menos ingresos más retiros del período. El
servidor vuelve a sumar los movimientos reales y fija la huella dentro del
mutex institucional; el corte no crea movimientos ni altera Caja. Los retiros
posteriores siguen siendo solo bancarios, con mínimo Q500 y evidencia de
depósito separada. Los permisos del cajero y la supervisión distinta para el
cierre de jornada permanecen. La interfaz conserva la distinción de días sin
ingresos y de períodos ya cortados.

No se requieren modelos ni migraciones adicionales para PRE-04.3. La migración
`pagos.0017` de PRE-04.2 permanece preparada, sin aplicarse a la base
principal. Las pruebas nuevas usan SQLite y medios aislados; PostgreSQL y el
VPS no se ejecutaron en esta etapa. Las 14 pruebas focalizadas de PRE-04
terminaron con 13 aprobadas y una omisión PostgreSQL prevista. `check`,
`makemigrations --check --dry-run` y `git diff --check` aprobaron. No hubo
datos reales, push ni despliegue. PRE-04.3 permanece sin commit.

## CSA-PRE-04.4 — Nueve denominaciones para conteos nuevos

PRE-04.3 se cerró en el commit local `ba12218`, sin push. Los formularios de
arqueo final, control y entrega presentan ahora billetes Q200, Q100, Q50, Q20,
Q10 y Q5; y monedas Q1, Q0.50 y Q0.25. No se añade billete Q0.50. El servidor
rechaza las cuatro denominaciones retiradas del POST y de los servicios de
conteo nuevos, incluso si se envían manualmente. Los subtotales de billetes,
monedas, total, diferencia y saldo de cierre continúan en centavos exactos con
Decimal; la vista dinámica usa enteros de centavos. Si el saldo esperado tiene
centavos que la nueva lista no puede representar, el arqueo registra la
diferencia exacta y exige la justificación habitual, sin redondear el saldo.

Los desgloses históricos completos de trece denominaciones y los nuevos de
nueve se reconocen por sus pares de tipo/valor o por sus claves de evidencia.
Se conservan tal como fueron registrados y siguen visibles en reportes, controles
y entregas. Los reenvíos con el token original pueden consultar su evidencia
sin crear un conteo nuevo. Las restricciones SQL de detalle mantienen el
catálogo anterior para no invalidar filas históricas; siguen rechazando tipos,
valores y cantidades fuera de él. La prohibición de usar los cuatro valores
retirados en altas nuevas reside en formulario, servicio y validación del
modelo. No se modifica el esquema ni hace falta migración adicional. La
migración `pagos.0017` continúa pendiente de aplicar a la base principal.

Las pruebas sintéticas con SQLite aislada verificaron conteos de nueve filas,
rechazo de valores retirados, evidencia histórica de trece filas, centavos no
representables, restricciones SQL, custodia, cierre, cortes y retiros. El
conjunto focalizado terminó con **51 pruebas: 50 aprobadas y una omisión
exclusiva de PostgreSQL**. No se ejecutó PostgreSQL ni se accedió al VPS;
esa compatibilidad queda pendiente de ejecución allí. No hubo pruebas
integrales, escrituras institucionales, cambios de impresión, push o despliegue.

## CSA-PRE-04.5 — Documentos de corte y cierre

La simplificación de nueve denominaciones de PRE-04.4 se revisó y se confirmó
por separado en el commit local `fb34c68`. No se publicó. El corte anterior
registraba movimientos, saldos y huella, pero carecía de conteo físico. La
migración preparada `pagos.0018_pre04_corte_conteo`, dependiente de la 0017
todavía pendiente en SQLite principal, agrega desglose, total contado y
diferencia opcionales a `CorteCaja`. Las filas históricas quedan con esos campos
nulos; no se deduce un conteo de su saldo ni de arqueos posteriores. Se revisó
el SQL: agrega columnas y reconstruye la tabla en SQLite copiando las filas
anteriores; no contiene una migración de datos ni cambia pagos o movimientos.
No se aplicó ninguna migración a la base principal.
Un ensayo `0017 → 0018` sobre SQLite en memoria conservó una fila de corte
ficticia, dejó nulos sus nuevos campos y terminó con integridad `ok` y cero
claves foráneas huérfanas.

El formulario nuevo de corte reutiliza las nueve casillas de billetes y
monedas del arqueo. El servicio registra el conteo y la diferencia bajo el
mutex de Caja, junto a la huella y los saldos del período; una diferencia exige
observaciones. El corte no genera movimiento, retiro ni cierre. Los importes
impresos proceden de la evidencia inmutable del corte. Para el cierre se utiliza
el arqueo vinculado al cierre y sus importes históricos. La diferencia aparece
separada del saldo esperado, sin dar por conciliado un faltante o sobrante.
Las justificaciones extensas se abrevian expresamente en papel y permanecen
íntegras en el reporte digital.

Las rutas GET privadas de impresión requieren permiso de consulta y acceso a
la evidencia. El documento carta vertical muestra membrete, saldo anterior,
ingresos, retiros bancarios, saldo esperado, conteo por denominación y dos
espacios de firma física. En cierre se identifica al supervisor registrado;
en corte el visto bueno queda como espacio de firma sin afirmar una aprobación
electrónica. Si un documento anterior carece de desglose, se indica
explícitamente. El logotipo usa la ruta institucional autorizada; los recibos
de matrícula y mensualidad no se modifican.

Chrome local generó PDF de corte, cierre supervisado y un corte de Q6,000,000.25
contados frente a Q6,000,000.00 esperados, con nombre largo y diferencia
visible. Los tres PDF fueron carta vertical de **612 × 792 puntos y una sola
página**. Se renderizaron e inspeccionaron visualmente: nueve denominaciones,
importes completos, firmas y contenido sin cortes ni superposiciones. Se usaron
datos y logotipo ficticios; los archivos HTML, PDF y PNG se guardaron solo en
`tmp/csapre04/visual-print/`, excluido de Git. La impresión real requiere
desactivar los encabezados y pies automáticos del navegador.

Las 15 pruebas focalizadas de Caja General aprobaron sobre SQLite en memoria
y medios aislados; incluyen captura por formulario, saldos de ingresos y
retiros, diferencia, cierre supervisado, permiso de impresión e historial. No se
ejecutó suite integral, despliegue, push ni operación sobre Caja institucional.
PRE-04.5 queda sin commit para revisión.
