# CSA-AJ-03 — Becas, inscripción directa y comprobante

Fecha: 4 de noviembre de 2026, America/Guatemala.

Esta etapa simplifica la captura de becas, elimina el paso obligatorio de revisión
del total y recupera el diseño anterior del comprobante interno. Conserva la Caja
General única, los pagos individuales y el historial anterior. CSA-07 sigue
pospuesta. CSA-AJ-03 permanece sin commit.

## Cierre de CSA-AJ-02

Se confirmó `main`, HEAD inicial `b5c223e`, y se revisaron las 31 rutas pendientes:
retiro autorizado, suspensión mensual, reportes y tarifas 2027. Aprobaron seis
pruebas focalizadas de esa etapa en 7.323 segundos, `git diff --check`, la
auditoría de exclusiones y la conservación de nueve matrículas y 23 versiones
tarifarias anteriores. Se creó únicamente el commit local
`a87634a524f34280453dfb313af8b187df77c924`, **CSA-AJ-02: retiro de
estudiantes y tarifas 2027**. El árbol quedó limpio antes de CSA-AJ-03.
No se repitió la actualización tarifaria ni se hizo push.

## Becas externas

En inscripción, **Beca externa** es una casilla sin campos de porcentaje, monto,
financiador, vigencia o motivo para Secretaría. La clasificación nueva utiliza
el ciclo de la matrícula y no reduce inscripción o mensualidades ni registra
efectivo. Conserva actor, fecha y eventos. Desde la ficha se puede activar o
desactivar con POST, CSRF, revisión de versión y autoridad institucional; el
cambio deja historial. La autorización de Dirección no es un paso de la
clasificación externa.

Las becas externas históricas con cobertura o financiador conservan sus datos y
su procedimiento de corrección. Los aportes reales de terceros siguen
registrándose únicamente cuando se recibe efectivo. No se genera un pago por
marcar la casilla.

## Becas internas

**Tipo de beneficio** presenta alternativas excluyentes: porcentaje entero de
1 a 100, o monto fijo mensual entero de quetzales entre 1 y la mensualidad
oficial. El servidor conserva una sola modalidad; el navegador muestra la
equivalencia informativa. El porcentaje puede producir centavos, por ejemplo
33 % de Q250.00 equivale a Q82.50. La modalidad fija no se convierte en un
porcentaje redondeado para el cálculo.

La beca interna continúa como solicitud hasta que Dirección la apruebe con
separación entre solicitante y aprobador. Una solicitud pendiente no disminuye
el efectivo de la inscripción. Las aplicaciones expresas y sus instantáneas
históricas permanecen disponibles; los registros aprobados anteriores no se
reescriben.

## Inscripción directa

El formulario muestra una sola acción **Inscribir**. El total de matrícula y
meses seleccionados se actualiza en la pantalla con los importes publicados por
el servidor. La casilla de confirmación expresa del efectivo permanece. Al abrir
el formulario se firma una referencia temporal de tarifas, calendario, actor y
token, sin crear expediente ni cobros. El POST recalcula bajo el mutex de Caja,
revalida jornada, habilitaciones, oferta, meses y traslado. Si cambió un importe
o el calendario, muestra el valor nuevo, conserva los datos y exige confirmar
otra vez antes de un nuevo intento.

No se usa como autoridad ningún importe editable del navegador. Los reenvíos
conservan la referencia original y no duplican pagos. Una inscripción y sus
mensualidades se guardan dentro de la misma transacción, con un movimiento físico
por concepto y ninguno adicional por el total. Una falla revierte todo, incluida
la matrícula, y compensa un archivo fotográfico privado nuevo. La captura por
cámara, encargados compartidos y traslado verificado continúan disponibles.

El formulario también acepta un envío directo sin JavaScript. Las opciones de
oferta muestran matrícula y tarifa mensual; el servidor calcula y valida el
total en el POST. La actualización instantánea del total exige JavaScript, una
limitación propia de una página sin ejecución de scripts. No se restablece un
paso obligatorio de «Revisar total».

## Comprobante e impresión

El consolidado recupera la estructura del comprobante de inscripción anterior:
identidad institucional, datos en cuadrícula, conceptos compactos, importes
destacados y leyenda interna no fiscal. Cada concepto conserva su referencia y
enlace al comprobante individual. Los descuentos y la mora aparecen cuando
corresponden. La fecha, cajero, ciclo, estudiante, grado y efectivo total quedan
visibles. No se cambian comprobantes históricos, de eventos o de Caja.

En impresión se ocultan navegación y acciones mediante `@media print`; se usa
papel carta y se evitan cortes dentro de importes y referencias. Para imprimir
desde Chrome sin encabezado, URL o número de página añadidos por el navegador,
desactivar **Encabezados y pies de página** en su diálogo de impresión. CSS no
puede imponer esa preferencia del navegador.

## Migración, conservación y verificaciones

La migración `pagos.0014_beca_externa_clasificacion_interna_fija` ajusta la
restricción de modalidades de beca. No contiene cargas de estudiantes, becas,
pagos o permisos. SQLite reconstruye únicamente la tabla de becas, copiando sus
columnas existentes. El SQL y sus dependencias se revisaron antes de aplicarla.

Se creó un respaldo consistente de solo lectura antes de cualquier migración:

```text
backups/csaaj03-20261105-011632-888b21e3/previo.sqlite3
1,712,128 bytes
SHA-256 3b24d4b16c53b92b50de273ca08a570ce44e5caf58dc1a3c109b41cee8e53461
```

El nombre del respaldo utiliza UTC. El ensayo sobre una copia aislada aplicó
solo `pagos.0014`, preservó las filas de las 65 tablas existentes, la integridad
SQLite y las claves foráneas. Tras revalidar las huellas del respaldo y la
migración, se aplicó únicamente `pagos.0014` a la principal: **52 migraciones
aplicadas**, sin pendientes. Todas las filas anteriores permanecen iguales, salvo
el registro técnico de la migración y su secuencia. No se cargaron becas ni pagos.

Las 424 pruebas anteriores conservan sus métodos y se añaden seis: tres de
becas, dos del cobro directo y una del comprobante con diez meses. Las 18 pruebas
focalizadas finales de becas, recepción y comprobante aprobaron en 17.756 s;
`check`, `makemigrations --check --dry-run`, `migrate --plan` y `git diff --check`
aprobaron. La auditoría cotejó 482 archivos candidatos, la igualdad de filas
anteriores, nueve matrículas, cero retiros y las huellas de `.env`, fotografías
y logotipo. Las pruebas utilizan bases y medios privados temporales; no registran
casos ficticios en la base principal.

Chrome 157 completó 14 grupos de comprobación con WSGI real, SQLite en memoria,
medios y perfil temporales, a 1440, 1024, 390 y 320 px. Verificó totales
dinámicos, casilla externa, ambas equivalencias de beca interna, teclado,
inscripción con y sin JavaScript, ficha y recibos. No detectó desbordamientos,
imágenes rotas o errores JavaScript. Una inscripción con dos meses generó un pago
de matrícula, dos mensuales y tres movimientos; la vía sin JavaScript generó
matrícula, un mes y dos movimientos. Los PDF carta de QA se renderizaron y
revisaron: dos mensualidades ocupan una página y diez, dos, sin cortes de importes
o referencias. La evidencia aislada permanece excluida en
`tmp/csaaj03/visual-68012c65/`. No se utilizó el logotipo institucional real.

La suite integral se ejecutó una sola vez sobre el código final: **430 pruebas
aprobadas en 443.610 segundos**, sin fallos ni errores. Conserva los 424 métodos
anteriores y agrega exactamente seis. No hubo cambios funcionales posteriores.

CSA-AJ-03 queda sin commit ni push. Continúan pendientes las decisiones
institucionales sobre reintegro o conciliación física de anulaciones y retiros;
esta etapa no introduce devoluciones ni otros movimientos para resolverlas.
