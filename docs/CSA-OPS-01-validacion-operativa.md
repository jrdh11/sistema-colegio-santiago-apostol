# CSA-OPS-01 — Validación operativa integral

Fecha: 19 de octubre de 2026, America/Guatemala.

**Actualización CSA-OPS-01.1:** OPS-I01 está corregido; el reporte general ya muestra
las conciliaciones de cada entrega. La sección 7 documenta la corrección y sus
verificaciones. Las secciones 1–6 conservan la validación operativa anterior; para
apertura y cierre rige posteriormente CSA-CAJA-02, sin aprobación obligatoria de
Dirección y sin alterar la jornada real pendiente.

Los flujos existentes de inscripción, documentación, cobros, caja, custodia,
reportes y dashboard funcionan en el recorrido aislado. La operación real tiene
una jornada anterior **EN ARQUEO** que debe resolver Dirección. Se identificó
también una omisión de presentación en el historial del reporte general de caja;
su reproducción y medida provisional se detallan abajo. No se modifica código
del producto ni se incorporan funcionalidades o políticas nuevas.

## 1. Cierre del dashboard

Se verificaron directorio, rama `main` y los diez archivos pendientes, todos de
CSA-DASH-01. Se revisaron permisos, recursos, consultas compartidas y exclusiones.
Las once pruebas focalizadas de dashboard y reportes financieros aprobaron en
8.250 segundos. La auditoría previa no detectó secretos ni archivos privados.

Se creó exclusivamente el commit local autorizado:

```text
ee1653c93157937bb6dd5cb4f8d7105d0bbcc835
CSA-DASH-01: dashboard institucional con indicadores reales
```

Se comprobó que contiene las diez rutas revisadas y que dejó limpio el árbol.
No incluye SQLite, `.env`, fotografías, logotipo cargado, respaldos o temporales.
No hubo push ni escrituras en la base principal.

## 2. Entorno y recorrido de integración

Se utilizaron SQLite en memoria, medios temporales, un logotipo ficticio y cuentas
individuales ficticias de Dirección, Coordinación, Docente y dos cajeros de
Secretaría. Un control de conexión impidió conectar Django con la base principal.
Se prepararon las 23 ofertas de 2027 y el catálogo de seis documentos y diez
reglas en esa base aislada. Las migraciones necesarias para construirla se
ejecutaron únicamente allí; no se migró la base institucional.

El recorrido HTTP con POST, CSRF y sesiones independientes aprobó **39
comprobaciones**:

- Dirección creó las dos cuentas desde la administración ordinaria. Cada una
  completó su cambio inicial de contraseña. Se habilitaron por separado
  inscripción y mensualidades; una revocación mensual impidió el cobro siguiente
  sin retirar la habilitación de inscripción. Dirección no recibió facultades
  automáticas de cobro.
- Se guardó una preinscripción con encargado, oferta y tarifa histórica, sin caja
  abierta. Conservó cinco documentos pendientes, incluido diploma por procedencia.
  Los reenvíos no duplicaron expediente ni inscripción. Un cobro sin jornada fue
  rechazado sin formalización, pago o movimiento parcial.
- Con caja abierta y fondo explícito, el primer pago parcial de inscripción
  formalizó como `INSCRITO`, conservó la fecha original y generó las obligaciones
  mensuales permitidas. El abono posterior conservó el saldo correcto. Se verificó
  además registro compuesto con pago total y reenvíos idempotentes.
- Se cobraron mensualidades completas y anticipadas. Una solicitud de parcialidad
  no creó dinero; el cobro se habilitó tras aprobación de Dirección con vigencia
  expresa. La autorización se utilizó una sola vez y se completó el saldo restante.
  No se generaron mora, recargos o vencimientos supuestos.
- Se recibió físicamente un documento después de formalizar, con fecha, responsable
  e historial, conservando los pendientes y los valores financieros.
- Un control por trece denominaciones dejó la jornada abierta. Dirección inicializó
  expresamente la custodia. Durante una entrega pendiente, el otro cajero cobró sin
  ser custodio; el corte original permaneció intacto. La recepción desactualizada
  fue rechazada. El emisor contó los ingresos posteriores separados y el receptor
  confirmó esa conciliación desde su propia sesión. No hubo autoconfirmación,
  duplicidad de ingresos ni movimientos por la transferencia.
- El arqueo final detuvo los cobros y conservó su versión. Dirección, distinta de
  quien contó, aprobó una sola vez el cierre. Una nueva preinscripción sin pago
  siguió disponible después del cierre.

### Cotejo de cifras ficticias

| Dato al terminar el recorrido | Resultado |
| --- | --- |
| Inscripciones / formalizadas / preinscritas | 3 / 2 / 1 |
| Pagos de inscripción / mensualidad / entradas físicas | 4 / 4 / 8 |
| Inscripciones recibidas / mensualidades recibidas | Q420.00 / Q420.00 |
| Recaudación académica vigente | Q840.00 |
| Fondo inicial / efectivo esperado y contado | Q100.00 / Q940.00 |
| Saldo de inscripción: alumno A / B / preinscripción C | Q80.00 / Q0.00 / Q250.00 |
| Saldo total de inscripción / mensualidades habilitadas | Q330.00 / Q2,380.00 |
| Recaudación del cajero A / B | Q430.00 / Q410.00 |
| Diferencia del arqueo | Q0.00 |

Ficha, estado de cuenta, reportes de inscripción y mensualidades, recaudación por
cajero, resumen de Caja General y dashboard coincidieron. El fondo no se contó
como ingreso académico ni la custodia como cobro. El estado de cuenta del alumno A
mostró Q80.00 de inscripción y Q980.00 mensuales; las otras obligaciones mensuales
explican el total institucional. La tercera preinscripción agregó Q250.00 al saldo
de inscripción, sin generar mensualidades.

Coordinación recibió indicadores académicos y documentales sin cifras financieras
en el HTML. Secretaría consultó su recaudación propia y los expedientes autorizados;
el reporte financiero global respondió 403. Las matrículas formalizadas tenían
pagos vigentes. No se modificaron las definiciones financieras de los reportes.

## 3. Navegador e impresión

Chrome completó **48 comprobaciones** con WSGI real y la misma base en memoria,
en 1440, 1024, 390 y 320 px. Se revisaron ficha, pendientes documentales, avisos
de caja, parcialidad, estado de cuenta, control, entrega antes y después de
conciliar, revisión de cierre, reportes y dashboards por rol. Se siguió el enlace
de la ficha al estado de cuenta y se guardó una observación documental mediante
el formulario real del navegador. El formulario también estuvo disponible sin
JavaScript.

No se detectaron desbordamientos horizontales, imágenes o recursos rotos, IDs
duplicados, referencias inválidas de errores ni errores JavaScript. Las
comprobaciones de contraste utilizadas no detectaron fallos; no constituyen una
certificación completa de accesibilidad.

Se generaron y renderizaron tres PDF de QA, tamaño carta de 612 × 792 puntos:
comprobante de inscripción y mensualidad de una página cada uno, y reporte de
cierre de cuatro páginas. Se inspeccionaron las imágenes de las páginas. Los
comprobantes conservaron importes, referencias, responsables, leyenda no fiscal y
su saldo histórico: el primer pago de Q100.00 sigue mostrando Q150.00 pendientes
en aquel momento, aunque el estado de cuenta actual indique Q80.00. El encabezado
reutiliza la identidad institucional; el logotipo ficticio nunca sustituyó al real.

La revisión completa del reporte de cierre permitió detectar OPS-I01. Sus totales
generales son correctos, pero no basta como evidencia impresa de la conciliación
de una entrega. Servidor, Chrome y perfil temporal quedaron cerrados.

## 4. Hallazgos y decisiones

### OPS-B01 — Bloqueante operativo: jornada anterior pendiente

La consulta institucional de solo lectura encontró una jornada activa en estado
`EN_ARQUEO`, de fecha anterior a la revisión, y ninguna jornada abierta de la fecha
actual. Existe un último arqueo y una cuenta ordinaria de Dirección distinta de
quien contó. Esta condición explica el rechazo de nuevos cobros; corresponde al
control vigente, no a un defecto del servicio.

Dirección debe revisar efectivo, arqueo e incidencias y resolver el cierre,
incluyendo la justificación exigida por realizarlo fuera de fecha. Si el conteo
necesita corregirse, el personal autorizado registra otra versión sin borrar la
anterior. Después podrá abrirse la jornada correspondiente con un fondo inicial
expreso. Esta revisión no contó efectivo real ni aprobó ese cierre.

### OPS-I01 — Importante: conciliación omitida en el reporte general

**Resuelto en CSA-OPS-01.1; ver sección 7.** Se conserva la reproducción original.

Reproducción aislada: abrir una jornada con Q100.00; confirmar el conteo de una
entrega por Q100.00; registrar después un cobro de Q20.00; contar esos Q20.00
físicamente separados y confirmar bilateralmente la conciliación. La transferencia
aceptada y el efectivo esperado son Q120.00, sin agregar movimientos ficticios.

Al consultar `/pagos/caja/jornada/<id>/reporte/`, el historial incluye el conteo
original de Q100.00, pero omite la conciliación aceptada y sus Q20.00 adicionales.
El reporte individual de la entrega sí muestra la conciliación, su aceptación y
Q120.00. Se reprodujo también durante el cierre integrado con Q920.00 más Q20.00.

Alcance: presentación web e impresa del historial de jornada. La evidencia existe,
la nueva custodia es correcta y los saldos, entradas y total de cierre coinciden.
La vista general no aporta al fragmento compartido el contexto de conciliaciones
que sí proporciona la vista individual. No se modificó esa vista ni código
financiero en esta etapa.

Medida provisional de CSA-OPS-01, levantada con esta corrección: adjuntar el **Reporte imprimible** de la entrega al resumen de
jornada cuando existan ingresos conciliados posteriores al corte. Queda pendiente
una corrección acotada del reporte general, con cobertura de regresión.

### OPS-I02 — Importante para entregas: segunda cuenta y custodia inicial

Hay una sola cuenta ordinaria de Secretaría activa, con cambio inicial completado,
evidencia vigente y asignación coherente para ambos tipos de cobro. No existen
eventos de custodia institucionales. Esto permite operar cobros cuando se resuelva
la jornada, pero todavía no permite una entrega bilateral real. Dirección deberá
crear o habilitar expresamente otra cuenta individual y registrar la custodia
inicial antes de utilizar entregas. No se crearon cuentas ni eventos reales.

### Mejoras futuras y políticas pendientes

En la impresión del desglose por cajero algunos títulos e importes pueden partirse
en líneas por el ancho disponible; permanecen completos, pero conviene mejorar su
lectura en una revisión visual posterior. No se alteró el diseño actual.

Siguen pendientes las políticas institucionales de ingresos tardíos y vencimientos,
la conciliación física de anulaciones y las excepciones ante ausencia del custodio.
No se deducen devoluciones físicas de una anulación administrativa ni se autoriza
suplantar confirmaciones. El catálogo documental puede revisarse institucionalmente;
las listas ya aplicadas conservan su historial y no se reemplazan automáticamente.
No se inventan fechas límite de entrega documental. CSA-07 permanece pospuesta.

## 5. Guía breve de operación

### Dirección

1. Entrar con su cuenta individual y revisar Caja General. Resolver primero la
   jornada anterior pendiente; comprobar el último arqueo y que otra persona contó.
2. En administración de usuarios, crear Secretaría si corresponde. Desde su cuenta,
   configurar separadamente **Puede cobrar inscripciones** y **Puede cobrar
   mensualidades**, confirmando cada cambio. Modificar o revocar desde la misma
   pantalla. El rol por sí solo no habilita cobros ni habilita a Dirección.
3. Asegurar que cada persona complete su cambio inicial de contraseña. Abrir o
   autorizar la apertura de la jornada actual con el fondo efectivamente entregado;
   no se arrastra automáticamente el cierre anterior.
4. Revisar las solicitudes de parcialidad y sus vigencias antes del cobro. Aprobar
   una solicitud no registra dinero. Consultar reportes y dashboard del ciclo 2027.
5. Para custodia formal, disponer de dos cajeros habilitados e inicializarla
   expresamente. Supervisar diferencias y conciliaciones. Al final, revisar el último
   arqueo y aprobar el cierre siendo persona distinta de quien contó. Si hay ingresos
   posteriores conciliados, conservar también el reporte individual de la entrega.

### Secretaría

1. Elegir ciclo y oferta; registrar estudiante y encargado, y comprobar la tarifa
   informativa. **Guardar preinscripción** funciona sin caja ni documentación recibida.
2. Con habilitación y jornada actual abierta, usar **Inscribir y registrar pago** o
   abrir la ficha de una preinscripción y registrar su primer abono. Confirmar solo el
   efectivo realmente recibido. Un primer pago parcial formaliza y deja saldo; no
   volver a crear el expediente para registrar otro abono.
3. Consultar el comprobante interno, imprimirlo y verificar el saldo actual desde la
   ficha o estado de cuenta. Para mensualidades, elegir la obligación habilitada;
   solicitar y esperar la aprobación antes de una parcialidad. No reutilizarla.
4. Recibir documentos físicos posteriormente desde Documentación. Registrar recibido
   u observado; consultar fecha, responsable e historial. Las correcciones protegidas
   y `NO_APLICA` requieren autoridad y motivo. Nunca simular una recepción.
5. El relevo temporal puede cobrar con su propia cuenta habilitada sin recibir antes
   la custodia. Para una entrega formal, confirmar cada persona desde su sesión.
   Separar y conciliar nuevos ingresos después del corte; si se mezclaron, cancelar
   e iniciar un corte y recuento nuevos. La reserva de cinco minutos no detiene cobros,
   pero el cierre espera a que termine la entrega. Caducar no cambia de custodio.
6. Usar **Realizar control de caja** para verificar sin cerrar. Para terminar la
   jornada, registrar **Realizar arqueo de cierre** con trece denominaciones y
   justificación de diferencias. Esto detiene cobros hasta la revisión de Dirección;
   no intentar cuadrar editando movimientos ni aprobar el propio conteo.

## 6. Comprobaciones y conservación

Además de las once pruebas iniciales, aprobaron **52 pruebas focalizadas** de caja,
denominaciones, custodia, relevos, habilitaciones, mensualidades, anulaciones y
administración de personal en 143.024 segundos. Total: **63 pruebas focalizadas
aprobadas**, sin agregar métodos nuevos ni modificar los 353 existentes. No se
repitió la suite integral porque no se modificó código del producto. El último
cierre integral sigue siendo el de 353 pruebas, no una ejecución nueva de esta etapa.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py migrate --plan
```

Resultados: sin problemas, sin cambios de modelos y sin operaciones pendientes.
Se conservan **37 migraciones aplicadas**. No se crearon ni aplicaron migraciones
sobre SQLite principal. La reproducción del hallazgo también utilizó memoria y
datos ficticios; no se agregó una prueba permanente para una corrección no realizada.

Las huellas de SQLite, `.env` y logotipo oficial permanecen iguales. Se cotejaron
las filas de las 50 tablas iniciales; integridad `ok`, cero infracciones de claves
foráneas. No se creó otro respaldo porque no hubo escrituras institucionales.
Se preservan cuentas, permisos, sesiones, expedientes, pagos, jornadas y custodias.

Git: `main`, HEAD `ee1653c`. Los 373 archivos previos conservan sus huellas. Solo
este informe queda sin rastrear para revisión, sin cambios preparados. La auditoría
de candidatos y exclusiones no detectó secretos o archivos privados; `git diff
--check` aprobó. No se crea commit de CSA-OPS-01 ni se realiza push.

Evidencia local privada excluida: `tmp/csaops01/integracion-results.json`, diagnóstico
agregado, reproducción del hallazgo, auditoría y `visual/` con capturas y PDF.
No se añadieron dependencias, pruebas permanentes, cambios de permisos, datos
ficticios reales, despliegues o modificaciones a WordPress. Se detiene para revisión.

## 7. CSA-OPS-01.1 — Corrección del historial de conciliaciones

Fecha: 19 de octubre de 2026, America/Guatemala.

### Versionado de las etapas anteriores

Se verificaron rama `main`, diferencias, exclusiones y la auditoría de los 376
candidatos anteriores. Los cambios funcionales correspondían exclusivamente a
CSA-CAJA-02; el informe operativo era el único documento adicional sin rastrear.
Las 17 pruebas focalizadas de cierre autónomo, relevos y custodia aprobaron en
8.043 segundos. `check`, comprobación de modelos y plan de migraciones aprobaron.

Se crearon y verificaron dos commits locales separados:

| Etapa | Commit | Contenido |
| --- | --- | --- |
| CSA-CAJA-02: apertura y cierre autonomos de caja | `f2bb00a0441001417e61e0b7e88a0ba4ce8df5ba` | 30 rutas de código, pruebas, plantillas y documentación. |
| CSA-OPS-01: validacion operativa integral y guia institucional | `3082678d6a094d744b0c8c9d462af9377e3704d0` | Únicamente este informe, en su versión anterior. |

El árbol quedó limpio antes de corregir OPS-I01. No se incluyeron SQLite, `.env`,
logo cargado, fotografías, respaldos o evidencia temporal. No hubo push ni
escrituras institucionales.

### Fuente compartida y significado de los estados

El reporte individual ya recuperaba las propuestas y la conciliación vinculada
al evento de custodia confirmado. El reporte general incluía la entrega, pero
no aportaba esos datos al fragmento compartido. Ahora ambos utilizan
`datos_entrega` de `custodia_presentacion.py` y el mismo componente documental.
El reporte general carga las relaciones de propuestas, responsables y evento de
custodia y entrega un contexto independiente a cada operación.

Cada conciliación aparece junto a su entrega con referencia, conteo original,
ingresos posteriores, total considerado, responsable del recuento, fecha,
observaciones, movimientos incluidos y trece denominaciones. La propuesta aceptada
identifica también al receptor y la fecha efectiva de su confirmación. La entrega
conserva sus confirmaciones originales y su estado.

**Aceptada** procede exclusivamente de la relación persistida desde el evento
bilateral de custodia. Una propuesta por sí sola no prueba aceptación. La
presentación distingue la pendiente vigente, la que perdió validez para recepción
por un corte desactualizado, las propuestas de entregas canceladas o caducadas y
las propuestas históricas no aceptadas. Los rótulos de vigencia y estado derivan
de la evidencia existente; no añaden estados almacenados ni cambian operaciones.

Las consultas no caducan reservas mediante escrituras ni modifican custodia,
pagos, arqueos o cierres. Se conservan las autorizaciones de servidor: Dirección
ve su alcance institucional y otro cajero no obtiene referencias de una entrega
ajena mediante el reporte general. Las respuestas mantienen `no-store`.

No se modificaron servicios de cobro o custodia, modelos, permisos, cálculos de
recaudación o saldos. Una jornada sin conciliaciones conserva su información
anterior y no muestra secciones vacías. No se añaden dependencias o migraciones.

### Reproducción y pruebas focalizadas

En una base aislada se abrió una jornada con Q100.00; se contó la entrega original,
se registró un ingreso posterior de Q20.00, se propuso su conciliación como efectivo
separado y se confirmó bilateralmente. Ambos reportes muestran:

| Evidencia | Importe |
| --- | --- |
| Conteo original conservado | Q100.00 |
| Ingresos posteriores conciliados | Q20.00 |
| Total original más lo separado, recibido | Q120.00 |
| Recaudación de la jornada | Q20.00 |
| Efectivo esperado, incluido el fondo | Q120.00 |
| Entradas físicas | Una, por Q20.00. |

Las conciliaciones se presentan como evidencia, sin sumarlas nuevamente a la
recaudación. Las propuestas pendientes o canceladas no se muestran como recibidas.
Se comprobó también un historial con varias entregas: la aceptación de una no se
propaga a las propuestas de otra.

Se agregaron exactamente dos pruebas agrupadas: visibilidad en ambos reportes y
aceptación real; historial sin conciliación, cortes desactualizados, cancelación,
caducidad y ausencia de doble contabilización. Las pruebas comparan la evidencia
antes y después de consultar, verifican ausencia de INSERT/UPDATE/DELETE y el
alcance de un tercer cajero. Las 358 pruebas anteriores no se modificaron.

Aprobaron 14 pruebas focalizadas de historial, relevos y custodia en 7.827 segundos.
Después de los ajustes de impresión, las seis de historial y relevos aprobaron en
5.379 segundos, incluyendo la consulta de una propuesta caducada sin cambiar su
estado persistido.

### Chrome e impresión

Chrome temporal completó **40 comprobaciones** con WSGI real y SQLite en memoria,
en 1440, 1024, 390 y 320 px. Se revisaron ambos reportes sin conciliación, con
propuesta pendiente, aceptada, desactualizada y cancelada. Cada consulta y cada
impresión conservaron la evidencia ficticia. No se detectaron desbordamientos,
IDs duplicados, imágenes o recursos rotos, errores JavaScript ni fallos en las
comprobaciones de contraste utilizadas. No se declara certificación completa de
accesibilidad. La herramienta integrada de navegador no ofrecía ejecutor utilizable;
la comprobación se realizó con Chrome local y un perfil temporal propio.

Se generaron cuatro PDF temporales de tamaño carta, 612 × 792 puntos: reporte
general e individual de una entrega aceptada, de tres y dos páginas; y general e
individual de una entrega cancelada, de cinco y tres páginas. Se renderizaron e
inspeccionaron páginas con identidad, original, conciliación, confirmaciones y
observaciones. El logotipo fue ficticio y estuvo únicamente en medios de QA.
No se cambió el oficial.

Los bloques imprimibles completos utilizan secciones abiertas con título y
contenido juntos. El detalle interactivo conserva sus desplegables. Se compactó
exclusivamente la impresión de operaciones con conciliaciones para eliminar
páginas con una nota aislada y evitar separar innecesariamente sus datos. Si una
entrega necesita más de una página, cada conciliación conserva la referencia y el
importe del conteo original. No se ocultan denominaciones u observaciones para
reducir páginas. La revisión siguió la habilidad de PDF y utilizó el renderizador
temporal ya disponible, sin añadir una dependencia al proyecto.

Chrome, servidor y perfil temporal quedaron cerrados. Evidencia privada excluida:
`tmp/csaops011/visual/results.json`, capturas y PDF.

### Verificaciones finales y conservación

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

`check` sin problemas; modelos sin cambios y plan sin operaciones pendientes.
Se conservan **37 migraciones aplicadas**, sin crear ni ejecutar migraciones
institucionales. No se necesita un nuevo respaldo porque esta corrección realiza
únicamente consultas sobre la base principal.

La única suite integral final aprobó **360 pruebas en 104.136 segundos**,
conservando las 358 anteriores y agregando dos. No se repitió la suite integral.

La auditoría final confirmó las mismas huellas completas de SQLite principal,
`.env` y logo oficial y la igualdad por fila de sus 50 tablas. Integridad `ok` y
cero infracciones de claves foráneas. La jornada real sigue en `EN_ARQUEO`;
no se abrieron o cerraron jornadas reales, crearon cuentas, modificaron permisos
o registraron movimientos ficticios institucionales. El historial y las cifras
financieras permanecen fuera de las escrituras de esta etapa.

Git: `main`, HEAD `3082678`. CSA-OPS-01.1 queda sin commit ni archivos preparados;
no hubo push. Los servicios financieros, datos privados, respaldos y evidencias
temporales permanecen intactos o excluidos según corresponda.

Se revisaron 378 candidatos sin secretos ni archivos privados. Los 369 archivos
previos fuera del alcance mantienen sus huellas, incluidos todos los servicios
financieros, modelos, permisos y archivos de las 358 pruebas anteriores. Los
métodos anteriores se conservaron por AST y se añadieron únicamente dos.
`git diff --check` aprobó y el índice permanece vacío.

OPS-I01 queda resuelto. Ya no es necesario adjuntar otro reporte para suplir esa
omisión del historial general. Continúa pendiente resolver la jornada real desde
la interfaz ordinaria, según la política de CSA-CAJA-02, y las decisiones
institucionales previas sobre conciliación física de anulaciones. No se implementan
depósitos, devoluciones, documentos digitales, despliegues o CSA-07. Se detiene
para revisión.
