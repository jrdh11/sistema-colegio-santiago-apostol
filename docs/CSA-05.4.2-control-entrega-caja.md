# CSA-05.4.2 — Controles intermedios y entrega de custodia

Fecha: 16 de octubre de 2026, America/Guatemala.

Control intermedio con corte verificable y entrega bilateral de la custodia de
la misma Caja General. No se crean ingresos, egresos, cajas adicionales ni
entregas históricas supuestas. CSA-05.4.2 queda sin commit para revisión.

## 1. Revisión y versionado anterior

Se confirmó el directorio CSA, rama `main`, HEAD inicial `4862e47`. El estado
previo contiene 321 métodos de prueba y 35 migraciones aplicadas. `check`, la
comprobación de modelos y el plan de migraciones aprobaron al iniciar; las
18 pruebas focalizadas de Caja, denominaciones e identidad también aprobaron.

Se identificaron exactamente 65 rutas pendientes de las tres etapas anteriores.
Los fragmentos compartidos de `test_caja.py`, `caja.css` y el reporte de jornada
se separaron conservando sus dependencias. El versionado de caché corresponde
a denominaciones. No se sobrescribió el árbol de trabajo para separarlos.

Cada árbol preparado se exportó a una copia privada, sin `.env`, SQLite, logo
o datos reales, y se verificó antes de crear su commit local:

| Etapa anterior | Commit | Archivos | Pruebas aisladas |
| --- | --- | --- | --- |
| CSA-REV-03: avisos operativos de cobros | `f2dce6f76722aae4fa813653db2118af213a65cf` | 12 | 24 aprobadas. |
| CSA-UX-02: identidad institucional | `f0591712c20e6ca4cdb24cc862b336fd45819210` | 37 | 52 aprobadas. |
| CSA-05.4.1: denominaciones | `8064b9600949015c5088ad41549bc43f7a463f10` | 19 | 13 aprobadas. |

Las tres rutas compartidas aparecen en dos commits con fragmentos distintos.
El árbol resultante coincide, archivo por archivo, con los 319 candidatos del
estado anterior revisado. No incluye esta etapa ni archivos privados. No hubo
push. La evidencia de separación queda en `tmp/csa0542/commits-previos/`.

## 2. Modelos y evidencia

Se incorporan cuatro modelos dentro de `apps.pagos`:

| Modelo | Responsabilidad |
| --- | --- |
| `OperacionConteoCaja` | Tipo CONTROL/ENTREGA, corte físico, responsables, fechas, cantidades resumidas, vigencia, estado y confirmaciones. |
| `DetalleDenominacionConteo` | Las trece denominaciones y sus cantidades enteras por operación. |
| `HistorialOperacionCaja` | Transiciones con actor, fecha, motivo y token, sin sobrescribir el historial. |
| `EventoCustodiaCaja` | Inicialización autorizada o entrega confirmada, vinculadas en una cadena histórica. |

Las relaciones usan `PROTECT`. Los modelos y sus administraciones técnicas
bloquean edición, borrado y escrituras masivas ordinarias. Los servicios realizan
actualizaciones limitadas y condicionadas a su estado, junto con su historial.
Una restricción única impide dos entregas pendientes por jornada y otra evita
ramificar la cadena de custodia. No se crean permisos nativos adicionales.

La custodia vigente se deriva del último evento. No se añade un responsable
obligatorio a JornadaCaja ni se asignan responsables anteriores automáticamente.
Los arqueos finales y sus trece denominaciones conservan sus modelos y versiones.

## 3. Control intermedio y punto de corte

**Realizar control de caja** inicia mediante POST un corte persistente de la
jornada abierta. Conserva IDs, UUID, referencias e importes de las entradas,
fondo inicial y UUID del último evento de custodia. Su huella SHA-256 permite
comprobar que la referencia física sigue siendo la misma al confirmar.

El personal cuenta usando las trece denominaciones existentes. El navegador
previsualiza con centavos enteros; el servidor normaliza y calcula con Decimal.
Se rechazan cantidades negativas, decimales, campos ajenos y valores repetidos.
Una diferencia exige observaciones. El total nunca procede de un campo editable.

Al confirmar se obtiene el mutex de Caja General y se vuelve a consultar el corte.
Si llegaron entradas o cambió la custodia, se registra INVALIDADA, se conserva
el motivo y se exige otro corte y recuento. No se mantiene una transacción durante
los minutos que necesita una persona para contar. Un control confirmado conserva
sus detalles y la jornada continúa **ABIERTA**, sin cambiar el arqueo final.

Las anulaciones administrativas no cambian el corte físico: el ingreso original
permanece y no existe una devolución automática de dinero.

## 4. Inicialización y entrega bilateral

Sin custodio registrado, Dirección puede asignarlo expresamente a una cuenta
individual habilitada de Secretaría, con motivo y confirmación. El evento guarda
autoridad, responsable y hora real. No representa una entrega pasada ni cambia
fondos, pagos, apertura o responsable original de la jornada.

Para entregar, el custodio vigente selecciona otra cuenta activa y habilitada.
El POST inicia una reserva y un corte. La persona que entrega confirma el conteo
total desde su sesión; la otra persona revisa cantidades, esperado, diferencias
y observaciones y confirma personalmente desde su propia cuenta y sesión.
No se permite recibir en nombre de otra cuenta ni entregar a uno mismo.

El servidor comprueba sesiones Django vigentes, identidad y hash de autenticación.
Solo conserva huellas HMAC de las sesiones, nunca sus claves en texto. Las dos
huellas deben ser distintas. Antes de aceptar se revalidan cuentas, habilitaciones,
custodio, corte y desglose. Solo entonces se registra la nueva custodia.
El receptor no puede sustituir silenciosamente el conteo; debe cancelarse la
operación pendiente y comenzar otra si se requiere un recuento.

La entrega representa la totalidad del efectivo contado. Cualquier diferencia
requiere explicación y queda visible; no se corrige el esperado ni se atribuye
automáticamente un faltante de la caja compartida a una persona.

## 5. Reserva, cancelación y reanudación

Mientras una entrega BORRADOR/PENDIENTE conserve su reserva, se bloquean nuevos
cobros y arqueos finales bajo el mismo mutex. Los reenvíos de pagos ya confirmados
continúan devolviendo su operación original, sin registrar otra entrada.

La reserva técnica predeterminada es de **15 minutos**, configurable mediante
`CSA_CAJA_ENTREGA_MINUTOS`, entero entre 1 y 60. No es una fecha límite financiera.
Confirmar ambas personas, cancelar con motivo o caducar libera la reserva.

El emisor habilitado o Dirección puede cancelar mediante POST con confirmación
y motivo. No se elimina la operación, sus detalles o confirmaciones anteriores.
La caducidad no cambia de custodio ni confirma recepción. La vigencia se determina
por la hora del servidor, incluso antes de persistir CADUCADA. La siguiente
operación de escritura materializa esa transición con auditoría; las consultas
GET no la escriben. Una entrega abandonada no bloquea indefinidamente la caja.

Tras cancelar o caducar se mantiene el custodio anterior. Para volver a intentar
una entrega se requiere nuevo corte y recuento. El personal debe comprobar la
custodia física antes de reanudar; el sistema no inventa una recepción por tiempo.
Si la jornada cambió de fecha o está en arqueo de cierre, continúan aplicándose
sus restricciones anteriores, aunque haya terminado la reserva.

## 6. Acceso, interfaz y reportes

Se reutilizan los permisos y habilitaciones vigentes. Dirección consulta todos
los controles y entregas, supervisa y puede inicializar o cancelar. No recibe
autoridad automática para cobrar, entregar o recibir. Entrega y recepción exigen
habilitación de cobro activa de al menos uno de los dos tipos, independiente de
la facultad de aprobar cierres. Custodia no limita qué otros cajeros autorizados
pueden recibir pagos en la caja compartida.

Caja distingue **Realizar control de caja**, **Entregar caja** y **Realizar arqueo
de cierre**. El estado muestra la custodia, reserva y hora de expiración; un
tercer cajero obtiene el aviso agregado sin referencias privadas de la entrega.
Cada operación tiene detalle, auditoría y reporte imprimible. Dirección también
consulta la evidencia de la inicialización, con autoridad y motivo.

Los reportes reutilizan `includes/encabezado_institucional.html` y el logotipo
configurado. Incluyen jornada, corte, responsables, fechas, denominaciones,
contado, esperado, diferencia, observaciones y confirmaciones. El historial de
jornada diferencia controles, entregas y arqueos finales. Ningún control o entrega
se presenta como cierre, retiro o factura fiscal. El formulario de denominaciones
se comparte con el arqueo final; no se duplica su cálculo.

Las acciones requieren POST, CSRF, formularios cerrados y tokens de sesión ligados
a actor, acción y objetivo. Vistas y servicios repiten los controles de autoridad.
Las respuestas son `no-store` y las rutas y parámetros quedan cubiertos por los
filtros privados existentes, sin registrar cantidades, motivos o sesiones en logs.

## 7. Respaldo, migración y conservación

Respaldo consistente mediante `sqlite3.Connection.backup()`, origen de solo lectura,
destino nuevo y permisos locales restringidos:

```text
backups/csa0542-20261017-053705-1c030c3a/respaldo-previo.sqlite3
Tamaño: 1089536 bytes
SHA-256: 76a754ef1002c5fb2e788fba96ff4be62d4ae59f85f89de79115f32d05b26b26
```

Se comprobaron esquema y filas idénticos, integridad `ok`, cero infracciones de
claves foráneas y origen intacto al copiar. El nombre del respaldo utiliza UTC.
La copia y su manifiesto quedan excluidos de Git.

La migración `pagos.0006_controles_entrega_custodia` depende de `pagos.0005` y del
usuario configurado. Crea cuatro tablas nuevas, sus claves, índices y restricciones.
SQLite reconstruye exclusivamente esas tablas recién creadas y vacías al incorporar
restricciones. El SQL no altera tablas anteriores ni contiene una carga de datos
de negocio. No asigna custodios ni modifica la jornada real abierta.

Antes de aplicar se comprobaron nuevamente las huellas del origen, respaldo,
`.env` y logo oficial, además de la integridad de ambas SQLite. Se ejecutó:

```powershell
.\.venv\Scripts\python.exe manage.py migrate pagos 0006 --noinput
```

Resultado: **36 migraciones aplicadas**. La comparación por fila y esquema confirmó
**42 tablas previas intactas**, incluida la jornada real, pagos, movimientos,
usuarios, permisos, sesiones y configuración institucional. Solo se añadieron
la migración, cuatro ContentTypes y las cuatro tablas nuevas vacías. No se
sincronizaron roles ni se concedieron permisos. Dirección conserva cero permisos
directos y 17 capacidades heredadas. `.env` y logotipo conservan sus huellas.

## 8. Pruebas y límites operativos

Se añaden exactamente ocho pruebas agrupadas: control sin cierre; denominaciones,
diferencias y atomicidad; corte desactualizado; inicialización auditada; entrega
bilateral; bloqueo, cancelación y caducidad; permisos, sesiones, CSRF e idempotencia;
historial, reportes y compatibilidad con el cierre. El octavo escenario también
comprueba que otro cajero vea la reserva sin referencias ajenas y que Dirección
consulte autoridad y motivo de la inicialización. Las ocho nuevas aprobaron en
4.821 segundos tras los últimos ajustes de interfaz y las trece anteriores de
Caja y denominaciones en 7.802 segundos, sin modificar pruebas anteriores.

Una comprobación adicional con conexiones simultáneas y SQLite temporal verificó
control contra cobro, dos entregas, recepción contra cobro, caducidad, cancelación
y recepción contra arqueo. Se conservó un solo efecto por token, trece detalles
por conteo y un cierre coherente e inmutable. Integridad `ok`, cero infracciones;
SQLite principal, `.env` y logotipo conservaron sus huellas. Evidencia privada:
`tmp/csa0542/concurrency-results.json`.

Una reversión administrativa durante una entrega pendiente conservó corte, bruto,
efectivo esperado y entradas originales. Solo redujo el neto académico y dejó el
importe por conciliar. Se confirmó después la recepción y el cierre conservó
esa incidencia. No se inventaron salidas físicas para lograr el resultado.

Chrome verificó **50 casos** contra Django WSGI real con SQLite en memoria, en
1440, 1024, 390 y 320 px: inicialización, control, entrega, sesiones independientes,
POST con CSRF sin JavaScript, diferencia, cancelación, reportes y cierre existente.
No se detectaron desbordamientos, IDs duplicados, descripciones de errores
inválidas, recursos rotos o errores JavaScript. Se inspeccionaron capturas de
escritorio y móvil.

Se generaron y renderizaron **dos PDF carta de 612 × 792 puntos**, una página cada
uno, con encabezado, trece denominaciones y confirmaciones completos. Se revisaron
sus imágenes renderizadas. La identidad ficticia permaneció exclusivamente en
SQLite en memoria y medios temporales: no se sustituyó el logo oficial. Servidores
y perfiles de Chrome quedaron cerrados. Evidencia privada excluida de Git:
`tmp/csa0542/visual/results.json`, capturas y PDF. No se declara una certificación
completa de accesibilidad.

Comprobaciones finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- Comprobación de modelos: ningún cambio pendiente.
- Suite integral: **329 pruebas aprobadas en 255.295 segundos**, conservando las
  321 anteriores y agregando ocho. Una sola ejecución integral al finalizar.
- Plan de migraciones: ninguna operación pendiente.
- SQLite: integridad `ok`, cero infracciones de claves foráneas.

Después de las pruebas, SQLite principal conserva la huella obtenida justo después
de migrar. No se alteraron registros reales durante las comprobaciones.

No se implementan depósitos, devoluciones, retiros, nuevas cajas ni reasignaciones
forzosas de custodia sin ambas personas. Si un custodio deja de estar autorizado,
Dirección puede cancelar la reserva, pero no suplantar su confirmación. Resolver
excepciones de personal ausente requiere un procedimiento institucional posterior.
La prueba de concurrencia corresponde a SQLite; PostgreSQL y MariaDB requieren
comprobaciones propias de aislamiento, bloqueos y reintentos.

La consulta real de solo lectura encontró una cuenta elegible para custodia y
ningún evento de custodia o control nuevo. Para utilizar entregas reales, el
colegio deberá disponer de otra cuenta individual habilitada e inicializar
expresamente la custodia. No se crearon ni habilitaron cuentas para hacerlo.

La jornada real, pagos, tarifas, expedientes, logotipo y permisos permanecen fuera
de las operaciones de prueba. No se crean usuarios, movimientos ni entregas ficticios
en SQLite principal. No se ejecutan `flush`, despliegues, cambios a WordPress o push.
CSA-07 continúa pospuesta. Se detiene esta etapa para revisión.

## 9. Estado final de Git

Rama `main`, último commit `8064b96`. Los tres commits anteriores quedan separados
y verificados; CSA-05.4.2 permanece modificada o sin rastrear, sin preparar archivos
ni crear un commit de esta etapa. No se ejecutó push.

La auditoría revisó **335 archivos candidatos**, sin encontrar la clave local,
claves privadas, SQLite, `.env`, logo cargado, fotografías o respaldos entre los
archivos versionables. Los **311 archivos anteriores fuera del alcance** mantienen
sus huellas; esto incluye todos los métodos y aserciones de las 321 pruebas previas.
`git diff --check` aprobó. Solo aparecen avisos habituales LF/CRLF en Windows.

El respaldo, las fuentes intermedias de separación de commits, copias aisladas de
QA, perfiles y evidencia permanecen excluidos en `backups/` y `tmp/`. No se añadió
una dependencia ni se cambió el catálogo de permisos o la configuración del logo.
