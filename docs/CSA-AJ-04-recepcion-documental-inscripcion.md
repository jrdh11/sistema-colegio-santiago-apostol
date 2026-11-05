# CSA-AJ-04 — Recepción documental durante inscripción

Fecha: 4 de noviembre de 2026, America/Guatemala.

La sección **Documentación necesaria** muestra casillas por requisito de la matriz
CSA-DOC-02. Comienzan desmarcadas, incluso en reingresos. Al marcarlas se indica
«En poder del colegio»; las demás conservan «Pendiente». Los requisitos por
definir o que no corresponden no se pueden marcar. El catálogo y las reglas de
exigibilidad no cambian.

La vista previa continúa siendo de solo lectura. Al cambiar la oferta o los
antecedentes, la consulta limitada conserva las selecciones que aún pertenecen
a la lista vigente. Sin JavaScript, **Mostrar documentos** consulta la lista
desde el mismo formulario sin crear registros; después se puede marcar y pulsar
**Inscribir**. Las selecciones también se conservan tras errores de formulario.

Al confirmar el pago completo, el servidor vuelve a comprobar los IDs contra
la lista recién generada. Rechaza IDs ajenos, repetidos, no aplicables o pendientes
de definir. La versión inicial registraba `RECIBIDO` en una lista de entrega y
`VERIFICADO` en un reingreso de archivo; CSA-AJ-04.1 corrige esa atribución.
Las casillas desmarcadas permanecen pendientes y no bloquean el cobro.

La recepción documental y el cobro comparten la transacción de inscripción. Si
falla cualquier concepto, tampoco quedan confirmaciones documentales ni una
matrícula parcial. Un reenvío de la misma operación conserva la selección
original; otra selección exige consultar el expediente. No se modifica ningún
documento histórico, pago, tarifa, beca, comprobante o movimiento de caja.

Se añaden dos pruebas aisladas: alta y reingreso con estados e historial; y
validación, conservación ante errores, reversión al fallar el cobro y reenvío
idempotente. Las 25 pruebas focalizadas de inscripción, pagos y documentación
aprobaron. Chrome temporal comprobó las casillas y su estado a 1440, 1024, 390
y 320 px, sin desbordamientos; también completó consulta, selección y cobro sin
JavaScript. Usó WSGI real, SQLite en memoria y perfil aislado. Las capturas
quedaron excluidas en `tmp/csaaj04/visual-a3385b7c/`.

La suite integral se ejecutó una sola vez sobre el código final: **432 pruebas
aprobadas en 171.314 segundos**. Conserva las 430 anteriores y añade dos.
`manage.py check`, `makemigrations --check --dry-run`, `migrate --plan` y
`git diff --check` aprobaron. La huella de SQLite principal permaneció igual
durante la verificación; pruebas y Chrome usaron exclusivamente bases aisladas.

El alcance inicial no requirió migraciones: había **52 aplicadas**. Git seguía
en `main`, HEAD `88d5d4a`, con CSA-AJ-04 sin commit ni push.

## CSA-AJ-04.1 — Confirmación de tenencia sin procedencia supuesta

La revisión final detectó que la casilla «En poder del colegio» no distingue un
ejemplar verificado en archivo de otro entregado físicamente hoy. El tipo de
lista `ARCHIVO` o `ENTREGA`, y la referencia `evidencia_anterior`, no prueban
la procedencia del ejemplar actual. La decisión institucional define la casilla
solo como confirmación de tenencia física. Por ello, **ambas situaciones** se
registran ahora como `EN_PODER_COLEGIO`, con el usuario, fecha y hora en el
historial. Las casillas y el flujo no añaden otra pregunta o paso.

La ficha y el historial muestran «En poder del colegio». El cálculo de lista
completa, los grupos del checklist, el reporte de inscripciones y su consulta de
pendientes lo reconocen como documento disponible. Los estados anteriores
`RECIBIDO` y `VERIFICADO` conservan sus filas y significado. La revisión de
listas puede enlazar evidencia neutral sin atribuirle una recepción anterior.
Las casillas no marcadas continúan pendientes y un cobro fallido revierte toda
confirmación documental.

La migración `documentacion.0003_en_poder_colegio` amplía únicamente las
restricciones de estados de documento e historial. El SQL de SQLite reconstruye
esas dos tablas copiando todas sus columnas y filas, sin migrar estados antiguos.
Se creó el respaldo consistente
`backups/csaaj041-documentacion/previa.sqlite3`, SHA-256
`673949e4aceca264797ff3b810013ce57a15a62b8c04374f0164e4c6e94d7045`.
El ensayo sobre copia aislada aprobó con integridad y claves foráneas correctas.
La base principal conservaba su huella previa antes de aplicar solo esa
migración. El cotejo posterior confirmó intactas las filas y columnas de las
**63 tablas previas** comparadas; únicamente se agregó la entrada de
migración y avanzó su secuencia técnica. `django_content_type`, `auth_permission`
y las demás secuencias conservaron sus filas. Quedan **53 migraciones aplicadas**.

Las dos pruebas originales de AJ04 se actualizaron para comprobar el estado
neutral en alta y reingreso, incluida la misma confirmación para un ejemplar
archivado y otro entregado ese día. Una prueba nueva comprueba ficha, lista
completa y reporte; las pruebas históricas de `RECIBIDO` y `VERIFICADO`
permanecen. Las **27 focalizadas** de documentación, inscripción y reportes
aprobaron en SQLite aislada. CSA-AJ-04 y esta corrección quedan juntas sin
staging ni commit, sin push ni despliegue.

La suite integral final se ejecutó una sola vez después de la corrección:
**433 pruebas aprobadas en 170.457 segundos**, sin fallos ni errores. `check`,
`makemigrations --check --dry-run`, `migrate --plan` y `git diff --check`
aprobaron; no quedan migraciones pendientes. La decisión institucional resuelve
la ambigüedad y **CSA-AJ-04 puede consolidarse** en un commit posterior; esta
etapa no lo crea.
