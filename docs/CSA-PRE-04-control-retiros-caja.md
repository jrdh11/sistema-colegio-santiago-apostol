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
