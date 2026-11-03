# CSA-EXT-01: aportaciones voluntarias para eventos

Fecha: 28/10/2026. Colegio Santiago Apóstol, rama main.

La sección final CSA-EXT-01.1 documenta la corrección posterior de filtros y el
diagnóstico SQLite del 03/11/2026. Las cifras y verificaciones de las secciones
anteriores corresponden al cierre histórico del 28 de octubre.

## Cierre previo y alcance

Se revisó CSA-PAG-02, su migración y las exclusiones de SQLite, secretos, fotografías, respaldos y temporales. Aprobaron 12 pruebas focalizadas de pagos completos/mora (11.751 s). Se creó únicamente el commit local **6ca47ba**, «CSA-PAG-02: pagos completos y financiamiento externo». CSA-EXT-01 permanece sin staging ni commit; no hubo push ni despliegue.

El módulo permite solicitudes voluntarias para eventos definidos por el usuario. No contiene nombres de actividades hardcodeados. No genera deuda académica ni condiciona inscripción, notas, documentos o servicios educativos. No modifica mensualidades, becas, mora ni tarifas.

Se consultó el [marco oficial de centros educativos privados del MINEDUC](https://www.mineduc.gob.gt/mineduc/es/centroseducativosprivados) y el [Reglamento del régimen de cuotas](https://www.mineduc.gob.gt/mineduc/images/portal/CENTROS_EDUCATIVOS_PRIVADOS/CENTROS_EDUCATIVOS_PRIVADOS/documents/Reglamentos_Centros_Educativos.pdf). El programa no determina por sí solo la legalidad de una actividad: ser voluntaria no constituye una autorización normativa general. Antes de publicar se exige referencia de la revisión institucional de procedencia, declaración de voluntariedad y confirmación de destinatarios. No se implementó una modalidad obligatoria ni una aprobación rutinaria de Dirección para cada evento.

## Evento y destinatarios

Coordinación crea y edita borradores con nombre, descripción, ciclo, fecha opcional del evento, plazo, monto fijo GTQ, modalidad, alcance, ofertas, fundamento y observaciones. Los estados son Borrador, Publicado, Cerrado y Cancelado. Se conservan creador, fecha, versión y auditoría. Un formulario obsoleto se rechaza.

Se reutilizan las ofertas académicas: grado, nivel, carrera y jornada conservan su identidad. General selecciona estudiantes inscritos vigentes del ciclo con formalización respaldada por un pago de inscripción no revertido. Las preinscripciones no se incluyen. El alcance por grados usa exactamente las ofertas seleccionadas del mismo ciclo, sin confundir carreras o jornadas.

- **Por estudiante:** una invitación por evento y estudiante.
- **Por encargado:** una invitación por evento e ID del encargado principal. Varios hijos elegibles comparten el mismo aporte. No se agrupan nombres, teléfonos ni parentescos supuestos.

La vista previa muestra estudiantes, responsables agrupados, solicitudes resultantes, importe total de referencia y conflictos. La falta de encargado principal en la modalidad familiar bloquea la publicación. Publicar requiere confirmación y una vista previa firmada; se revalida dentro de la transacción. Cambios en destinatarios desde la revisión obligan a revisar de nuevo.

Las solicitudes y participantes conservan nombres, oferta original, inscripción y encargado original como evidencia de publicación. Una inscripción posterior no añade invitaciones automáticamente. Coordinación dispone de incorporación explícita, auditada e idempotente. Si un encargado ya tiene solicitud no pagada, un hijo nuevo elegible puede incorporarse sin duplicar el aporte. Una incorporación que alteraría una solicitud pagada se bloquea. Cambios de encargado detectados al incorporar se señalan para revisión, sin reasignación arbitraria ni pérdida de historia.

## Participación, cambios y plazos

Las invitaciones comienzan en **Invitada**. Coordinación o Secretaría registra la decisión comunicada: **Aceptada** o **No participa**, con motivo, actor y fecha. No se presume consentimiento por publicar. El cobro deja la solicitud **Pagada**; una reversión ejecutada deja **Anulada** y conserva el pago original.

Después de publicar no se permite editar silenciosamente monto, modalidad, alcance o destinatarios existentes. Coordinación puede cerrar, cancelar o extender el plazo mediante POST, confirmación, motivo y control de versión. La extensión debe ser posterior al plazo anterior y pertenecer al ciclo. Cancelar no elimina solicitudes, pagos o comprobantes; cerrar/cancelar impide nuevos cobros. Los cambios sustanciales requieren cancelar explícitamente y preparar otro evento, sin trasladar pagos automáticamente.

El plazo es inclusivo en fecha local de Guatemala. Pasado ese día no se cobra sin una extensión explícita. Los eventos nunca generan mora, recargos, abonos ni deuda académica. El reporte distingue referencia solicitada, invitaciones sin respuesta, aceptaciones, no participación y aportes pagados; los no realizados no se convierten en obligaciones académicas.

## Permisos y habilitación

Coordinación administra y publica, consulta participación y recaudación, pero no recibe facultad de cobrar por crear eventos. Dirección consulta, supervisa y revisa auditoría. Secretaría consulta y registra decisiones comunicadas; para cobrar necesita la habilitación independiente **Puede cobrar cuotas extraordinarias**.

La autorización se integra en la ficha existente de personal. Solo Dirección ordinaria autorizada puede concederla o revocarla, conservando la evidencia de habilitaciones. No existe bypass técnico ni autoasignación. El tipo EVENTO es independiente de INSCRIPCION y MENSUALIDAD. No se habilitó a ninguna cuenta real. Docente y cuentas técnicas no reciben acceso financiero al módulo.

Se reutilizan roles institucionales, controles de sesión, permisos en servidor, POST y CSRF. El permiso técnico nuevo es delegable mediante el procedimiento existente; su creación no lo asigna a usuarios o grupos. Las consultas GET no crean eventos, invitaciones, pagos ni movimientos.

## Cobro y Caja General

Solo una invitación aceptada de un evento publicado y dentro del plazo admite cobro. El servicio exige el importe completo fijado, confirmación de efectivo real, habilitación EVENTO, jornada vigente y controles de custodia existentes. No se registran promesas, anticipos o fracciones.

Cada operación crea **un PagoEvento, una entrada física en MovimientoCaja y un comprobante**. Se amplía la relación del movimiento para reconocer este tercer concepto; continúa siendo excluyente con inscripción/mensualidad. No se crea otra caja. Se utilizan Decimal, el mutex institucional, transacciones atómicas, token único y una relación única de pago por solicitud. Un reintento idéntico devuelve el mismo pago. Otro intento simultáneo se rechaza sin entrada adicional.

Ejemplo sintético: un encargado con tres hijos elegibles recibe una invitación por Q75. Si acepta y entrega Q75, existe un pago de Q75 y una entrada de Q75; no tres cobros. Si solo entrega una fracción, no se registra la operación. Estos importes son ejemplos documentales y no se cargaron en la base principal.

## Comprobante, reportes y anulaciones

El comprobante utiliza el encabezado/logo institucional existente y conserva evento, ciclo, responsable, estudiantes asociados, importe, fecha, cajero y referencia. Se presenta como **comprobante interno no fiscal**. No sustituye una factura autorizada; la facturación fiscal que corresponda debe gestionarse por el procedimiento institucional autorizado. No se generaron NIT, series, FEL ni integración SAT.

El reporte por evento separa importe de referencia, efectivo recibido, pagos vigentes y anulaciones, mostrando cajeros y comprobantes. La recaudación general y por cajero incorporan **Cuotas extraordinarias / eventos** separadamente de inscripción, mensualidad y mora. Un aporte familiar asociado a varios estudiantes se cuenta una sola vez, también al filtrar ofertas. El total de efectivo incluye eventos; el neto académico continúa excluyéndolos. Dashboard conserva la separación y la deuda académica no aumenta por invitaciones.

Caja General incorpora los aportes a efectivo esperado, conteos y cierres con su categoría separada. Los snapshots de cierres anteriores se leen con cero eventos cuando carecen de esa clave, sin reescribirlos. El indicador de anulaciones incluye también las de eventos.

La anulación sigue la política institucional: solicitud del cajero con habilitación explícita de anulaciones EVENTO, aprobación/rechazo de una autoridad distinta con permiso de Dirección y ejecución por el solicitante. Conserva motivo, fechas, responsables, pago original, historial y reversión. No elimina el comprobante ni crea salida física. Un reintento de ejecución no duplica la reversión. La invitación anulada no admite un segundo pago; no se improvisa un procedimiento de recobro o devolución.

## Verificación

Se conservaron los 396 métodos anteriores y se añadieron exactamente seis escenarios con variantes: evento general, encargado compartido, ofertas/carreras, roles/habilitación, cobro/concurrencia y reportes/plazos/anulaciones. Se verifica inscripción posterior, encargado ausente o cambiado, reintentos, importe incompleto, falta de habilitación, cierre/cancelación, conservación del comprobante y GET sin escrituras. Una prueba usa dos conexiones concurrentes y confirma un solo cobro y movimiento.

- Nuevas focalizadas: **6 pruebas, 0 omisiones/fallos/errores, 5.605 s**, salida 0.
- Integración de pagos/usuarios/dashboard: **128 pruebas, 0 omisiones/fallos/errores, 74.376 s**, salida 0.
- Revalidación final de caja/reportes/eventos/dashboard: **25 pruebas, 0 omisiones/fallos/errores, 23.048 s**, salida 0.
- Roles, personal y eventos: **53 pruebas, 0 omisiones/fallos/errores, 9.330 s**, salida 0. La única expectativa anterior ajustada es el catálogo técnico de 22 a 23 permisos; la matriz de facultades de los grupos permanece igual.

Chrome **156.0.8078.48** completó siete comprobaciones: creación con grados, vista previa, publicación con CSRF, participación/consulta, cobro completo sin JavaScript, comprobante/reporte y vista móvil de evento/comprobante a 390 px. La revisión de capturas detectó casillas sobredimensionadas; se corrigieron y se repitió la comprobación visual. Se usaron servidor, SQLite en memoria, medios y perfil temporales. El guion temporal produjo un aviso de escape de expresión regular y, al cerrar Chrome, un aviso de conexión cerrada del servidor; las comprobaciones finalizaron con salida 0. No se usaron datos reales para pruebas.

## Migraciones y conservación

Se revisaron **usuarios.0006_eventos_voluntarios** y **pagos.0011_eventos_voluntarios**. La primera amplía el tipo de habilitación y registra el permiso técnico sin asignarlo. La segunda crea siete modelos de eventos y la tabla de selección de ofertas, amplía MovimientoCaja con referencia opcional a PagoEvento y mantiene la exclusividad del pago original. Las reconstrucciones SQLite copian las columnas históricas; el nuevo vínculo queda NULL en movimientos anteriores. No hay una carga de eventos o cobros.

La comparación previa al respaldo detectó exclusivamente un cambio en django_session durante la etapa. No se atribuye a una operación concreta sin evidencia; no se imprimió su contenido. Se conservó el estado actual y se mantuvieron ambas referencias de huellas. Ninguna tabla de negocio ni archivo privado había cambiado.

Respaldo consistente: **backups/pre_csa_ext01_20261028_165217.sqlite3**, **1.429.504 bytes**, SHA-256 **e98ab9123b577d4631a215fc57ff91adfe5716b6206fbc157368c2a5e4225744**. Integridad correcta, cero claves huérfanas y 43 migraciones previas. Está excluido de Git, al igual que datos privados y evidencias temporales.

La suite integral se ejecutó **una sola vez** sobre el código final: **402 pruebas, cero omisiones, fallos y errores, 132.248 s, salida 0**. Conserva los 396 métodos anteriores y agrega seis. No hubo cambios funcionales posteriores.

Se aplicaron exclusivamente **usuarios.0006_eventos_voluntarios** y **pagos.0011_eventos_voluntarios**: **45 migraciones aplicadas**. La comparación contra el respaldo verificó las filas y columnas anteriores de 53 tablas. Solo se agregaron siete tipos técnicos de Django y el permiso registrar_cobro_evento, sin asignarlo a usuarios o grupos; el registro de migraciones incorpora las dos entradas esperadas. Las ocho tablas nuevas, incluida la relación de ofertas, permanecen vacías. Los movimientos anteriores tienen pago_evento_id NULL.

Se conservan seis estudiantes, seis inscripciones, 40 mensualidades y cero pagos de mensualidad, becas, configuraciones y cargos de mora. No se generaron eventos, solicitudes ni cobros reales. Pagos de inscripción, Caja General, permisos asignados, tarifas, documentos y archivos privados permanecen intactos. Integridad SQLite correcta y cero claves huérfanas. La mora permanece deshabilitada.

El verificador temporal inicialmente utilizó una posición incorrecta de codename en auth_permission; se ajustó para resolver la columna por nombre y la comparación completa aprobó. No fue un cambio de datos ni un fallo de la suite.

Controles finales: **check sin problemas**, **makemigrations --check --dry-run: No changes detected**, **migrate --plan sin operaciones pendientes**, **git diff --check limpio**. Se verificaron UTF-8, sintaxis Python y espacios finales de los archivos intervenidos; no hay archivos privados entre los cambios. Git permanece en **main**, HEAD **6ca47ba**, con CSA-EXT-01 sin staging ni commit. No hubo push ni despliegue.

## Archivos y pendientes

Se añaden evento_models/services/policy/forms/views/urls, seis pruebas en test_eventos, plantillas pagos/eventos, estilos compactos y las dos migraciones. Se integran navegación, habilitaciones de personal, MovimientoCaja, categorías de caja, reportes y dashboard; se adapta una expectativa del catálogo técnico de permisos. No se modifican servicios de mensualidad, matrícula, becas, documentación o fotografías.

Antes de cualquier uso real deben verificarse la naturaleza y procedencia normativa del evento y su tratamiento fiscal. No se habilitó ningún cajero real ni se cargaron eventos, invitaciones o cobros reales. Siguen fuera de alcance devoluciones físicas, recobros posteriores a reversión, SAT/FEL y CSA-07. No hubo flush sobre SQLite principal, despliegue ni push.

## CSA-EXT-01.1 — Filtros financieros y diagnóstico SQLite

Fecha: 3 de noviembre de 2026, America/Guatemala.

### Error, reproducción y corrección

La revisión de cierre encontró que `_pagos_eventos` aplicaba cada condición
académica con un `filter()` separado sobre la relación multivaluada de
participantes. Django generaba uniones independientes: un hijo podía satisfacer
el nivel y otro el grado, carrera o jornada. El `distinct()` posterior eliminaba
filas duplicadas, pero no corregía esa coincidencia falsa.

La reproducción aislada creó un encargado compartido, participantes en ofertas
distintas y una aportación de Q50. Las cuatro combinaciones cruzadas devolvían
Q50 aunque ningún participante cumplía todas las condiciones. La nueva regresión
falló antes de corregir la consulta, incluyendo la presentación HTTP.

La consulta ahora usa `Exists` con `OuterRef("solicitud_id")` y todas las
condiciones académicas sobre la misma fila de `ParticipanteEvento`. Se utiliza
`oferta_original`, conservando la inscripción, estudiante y encargado publicados;
el ciclo continúa filtrándose por el evento. No se consulta cualquier hijo actual
del encargado ni se incorpora automáticamente un estudiante registrado después
de publicar. Una matrícula que cambia de oferta no sustituye el contexto publicado.

Cada pago permanece una sola fila aunque varios participantes coincidan. Se
retira el `distinct()` de esa consulta; no se aplica `DISTINCT` a los importes.
Las combinaciones falsas devuelven Q0; una aportación familiar válida devuelve
Q50 una sola vez. Dos pagos distintos de Q50 suman Q100. La reversión de uno
conserva Q100 recibidos físicamente, Q50 anulados, Q50 netos y Q50 por conciliar.
No se cambian cobros, movimientos, custodia, permisos, límites, filtros de fecha
o cajero ni el tratamiento existente de anulaciones.

### Diagnóstico y conservación de SQLite

Ruta institucional comprobada: `C:\Users\Precision\Documents\sistema-colegio-santiago-apostol\db.sqlite3`.
Huella al iniciar el diagnóstico:

```text
SHA-256: 1ff85c644b8013cfd33e18288e4d01372e3fb0f27a97f136075cbd9f39b9442a
```

Se verificó la huella del respaldo del 28 de octubre indicada arriba y se
compararon, por claves y columnas, sus filas con la base actual mediante conexiones
`mode=ro`. No había archivos `-wal` o `-shm`; la consulta de `journal_mode` devolvió
`delete`. No se cambió ese modo ni se ejecutaron VACUUM, restauraciones o escrituras.

Respecto de ese respaldo hay cambios lógicos, no solamente una diferencia binaria:

- Un estudiante, encargado, relación, inscripción, pago de inscripción y movimiento
  adicionales; una lista documental con cinco documentos y diez mensualidades.
- Una jornada nueva, cierre de una anterior y dos arqueos nuevos con sus 26 detalles.
- Reemplazo de una sesión y actualización de `last_login` de una cuenta.
- Las dos migraciones previstas, siete ContentTypes, un permiso técnico y las
  secuencias correspondientes. Las ocho tablas de eventos permanecen vacías.

Los registros previos de pagos e inscripciones permanecen iguales, sin eliminaciones.
La comparación identificó 37 tablas idénticas al respaldo; las diferencias de jornada
afectan sus campos de cierre. Las asignaciones individuales de permisos no cambian.
Las fechas nuevas de operación están entre el 2 de noviembre a las 18:23 y las
19:18 de Guatemala. No se imprimieron identidades, contenido de sesiones ni secretos.

Se detuvo la escritura de código al detectar esa actividad no confirmada. El usuario
aclaró expresamente que fue de prueba y que toda la información actual del sistema
es de prueba; con esa aclaración se reanudó únicamente la corrección de código.
No se restauró ni se alteró la actividad encontrada.

La causa exacta del cambio de huella **durante la revisión anterior permanece
INDETERMINADA**: no se conserva una instantánea lógica inmediatamente anterior y
posterior a aquel intervalo que permita atribuirlo a una operación concreta.
La comparación contra el respaldo demuestra actividad posterior de prueba y las
migraciones esperadas, pero no identifica qué escritura produjo aquella variación
puntual. La ausencia actual de WAL/SHM tampoco demuestra cómo estaba entonces.

### Regresiones, exportación y alcance

Se añaden solamente dos métodos en `test_eventos_filtros.py`, reutilizando la
preparación existente sin heredar ni duplicar sus pruebas. El primero comprueba
filtros cruzados de nivel, grado, carrera y jornada sin un participante coincidente.
El segundo cubre coincidencias legítimas múltiples, invitaciones históricas,
estudiantes posteriores, modalidad individual y familiar, pagos del mismo importe,
reversión administrativa y conservación de ingresos de inscripción y mensualidad.

Se comprueban los reportes general y por cajero, incluido el alcance propio de
Secretaría. Las vistas de pantalla, impresión y Excel utilizan el mismo servicio;
las pruebas realizan GET, verifican sus totales y referencias, y abren los XLSX
reales con openpyxl. No se modifica el diseño ni se declara una nueva inspección
visual en Chrome o Microsoft Excel.

Aprobaron 22 pruebas focalizadas de eventos, filtros, reportes financieros y Caja
General en 21.876 s. Después de ampliar la comprobación de ingresos mensuales,
las dos regresiones finales aprobaron en 7.304 s. Las 402 pruebas anteriores se
conservan sin modificaciones.

La suite integral final se ejecutó **una sola vez: 404 pruebas aprobadas en
441.316 segundos**, sin fallos ni errores. Se mantienen las 402 anteriores y se
agregan las dos regresiones. No hubo cambios funcionales posteriores a esa ejecución.

Las pruebas se ejecutan con `tmp/csaext01/run.py`, que invoca los comandos Django
con SQLite en memoria, medios temporales y un control de conexión que rechaza
bases distintas de las temporales. Las comprobaciones de Django y del plan de
migraciones institucional se realizan con la base en modo de solo lectura.

No se crean ni aplican migraciones: permanecen las **45 aplicadas**, sin operaciones
pendientes. `check`, `makemigrations --check --dry-run` y `git diff --check` aprobaron.
Las huellas y el diagnóstico agregado quedan excluidos en `tmp/csaext011/`.

La comprobación final confirmó la misma huella binaria de SQLite indicada arriba
y las mismas filas y valores de sus **63 tablas, incluidas secuencias**, respecto
al comienzo de este diagnóstico. Integridad `ok` y cero infracciones de claves
foráneas. `.env` y los archivos de `media/`, incluido el logo, conservan sus huellas.
Esta conservación corresponde a la corrección actual; no se extiende retrospectivamente
al intervalo indeterminado de la revisión anterior.

Esta corrección modifica únicamente `reportes_financieros.py`, añade el archivo
de dos regresiones y actualiza este informe. Los servicios de cobro, modelos,
migraciones y pruebas anteriores se conservan. CSA-EXT-01 y CSA-EXT-01.1 continúan
juntas sin staging ni commit en `main`, HEAD `6ca47ba`; sin push ni despliegue.

Los 444 archivos previos fuera del alcance mantienen sus huellas. La auditoría
de 447 candidatos no detectó la clave local, claves privadas ni archivos de datos;
SQLite, `.env`, medios, respaldos y temporales permanecen excluidos de Git.
La corrección queda técnicamente lista para una futura consolidación autorizada,
con la aclaración del usuario sobre la actividad de prueba y el límite del
diagnóstico histórico expresamente documentados. No se crea ningún commit aquí.
