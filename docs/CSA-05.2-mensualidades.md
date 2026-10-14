# CSA-05.2 — Mensualidades y autorizaciones

Fecha: 14 de octubre de 2026, America/Guatemala.

Resultado: mensualidades de enero a octubre, cobros completos y anticipados,
parcialidades autorizadas, abonos, saldos derivados y comprobantes internos.
Los cambios de esta etapa quedan sin commit, pendientes de revisión.

## 1. Revisión y punto de restauración

Se verificó exclusivamente el directorio del proyecto CSA y la rama `main`.
Antes de implementar, `check` y la comprobación de migraciones aprobaron;
las **271 pruebas existentes aprobaron en 162.371 segundos**.

La cuenta ordinaria de Dirección conserva únicamente su grupo institucional,
`is_staff=False`, `is_superuser=False`, cero permisos directos y 12 heredados.
No se modificaron asignaciones reales de usuarios o grupos.

Después de auditar archivos y exclusiones se creó el commit autorizado del
estado estable anterior:

```text
85ce363419c8a8456c032b018c8d48543a6ae055
CSA-04 y CSA-05.1: expedientes, autorizaciones y cobros de inscripcion
```

Contiene el código acumulado de CSA-04 y CSA-05.1. No contiene SQLite, secretos,
fotografías, entornos ni respaldos. No se creó un commit de CSA-05.2 ni se hizo push.

## 2. Modelos, importes y estados

| Modelo | Responsabilidad |
| --- | --- |
| `pagos.Mensualidad` | Una obligación por inscripción y mes, ciclo, importe histórico GTQ, habilitación de cobro y vencimiento opcional. |
| `pagos.PagoMensualidad` | Movimiento confirmado inmutable, UUID, referencia y token únicos, receptor, efectivo, fecha del servidor y autorización parcial cuando corresponde. |
| `pagos.SolicitudParcialMensualidad` | Monto solicitado, saldo original, cajero, motivo, autoridad, resolución, vigencia y evidencia de uso o cierre. |
| `pagos.NotificacionMensualidad` | Aviso persistente privado, sin datos estudiantiles, único por destinatario, solicitud y tipo. |

Las relaciones históricas utilizan `PROTECT`. Los modelos financieros bloquean
edición y eliminación ordinarias; Django Admin permite exclusivamente consulta
técnica. No se crean permisos nativos innecesarios para los cuatro modelos:
se reutiliza el catálogo institucional existente.

El primer pago de inscripción prepara diez obligaciones dentro de su misma
transacción, después de formalizar. No registra dinero mensual. Si falla la
preparación se revierte también el pago y la formalización. El registro compuesto
conserva la compensación existente de fotografías nuevas ante una reversión.

Para matrículas formalizadas antes de esta etapa existe una preparación explícita
por POST autorizado. Abrir fichas, historiales o bandejas no genera obligaciones.
Un estudiante únicamente `PREINSCRITO` no puede pagar mensualidades.

Los importes proceden de `Inscripcion.costo_mensualidad`, nunca de una tarifa nueva.
Importe histórico menos movimientos confirmados determina el saldo actual como
`Decimal`. No existe una columna de saldo actual duplicada. Los importes anteriores
y posteriores de cada comprobante constituyen evidencia inmutable de ese pago.

Estados derivados: **Programada**, **Pendiente**, **Parcial** y **Pagada**.
Sin fecha de vencimiento, una cuenta sin pagos permanece Programada, incluso si
su mes ya pasó. Pendiente requiere una fecha establecida y alcanzada. Esta etapa
no asigna vencimientos, multas, descuentos o recargos.

Al formalizar dentro del ciclo, los meses anteriores al ingreso quedan sin
habilitar para cobro mientras se define la política institucional. No se declaran
exonerados ni exigibles. Formalizar antes de 2027 permite recibir anticipadamente
los diez meses. No se generan pagos automáticamente.

## 3. Cobros, autorizaciones y personal

Caja registra el saldo mensual completo con confirmación expresa del efectivo.
Un monto inferior exige una solicitud con justificación y aprobación previa.
Dirección elige una fecha y hora futuras de caducidad; no existe un plazo
automático inventado. Rechazar exige motivo. Nadie resuelve su propia solicitud.

Aprobar no registra dinero. Al cobrar se comprueban nuevamente cajero, mes,
importe exacto, saldo original, vigencia y ausencia de uso anterior. La fecha
de validación y la del movimiento son el mismo instante del servidor.
Cada abono inferior al saldo restante requiere una autorización nueva; completar
el saldo no requiere una parcialidad.

Estados de solicitud: `PENDIENTE`, `APROBADA`, `RECHAZADA`, `UTILIZADA`,
`CADUCADA` e `INVALIDADA`. Solo se admite una pendiente o aprobada por mensualidad.
Un pago completo invalida solicitudes pendientes o aprobadas del mismo mes.
Una autorización vencida siempre se rechaza; su estado persistido se actualiza
en una operación posterior, sin escrituras durante una consulta GET.

| Actor | Consulta financiera | Cobro mensual | Resolver parcialidades | Habilitar caja |
| --- | --- | --- | --- | --- |
| Dirección | Sí, mediante su grupo | No automáticamente | Sí, con rol y permiso reales | Sí, sobre Secretaría ordinaria de su alcance |
| Secretaría | Con habilitación expresa | Solo con habilitación mensual auditada | No | No |
| Coordinación / Docente | Sin concesión financiera predeterminada | No | No | No |
| Superusuario técnico | Consulta técnica | No automáticamente | No sin autoridad institucional real | No desde el portal institucional |

Se reutilizan `usuarios.consultar_pagos`, `usuarios.registrar_cobro_mensualidad`,
`usuarios.solicitar_mensualidad_parcial` y `usuarios.aprobar_mensualidad_parcial`.
Consulta de fichas también exige `usuarios.consultar_inscripciones`.

`HabilitacionCaja.tipo_cobro` separa Inscripción y Mensualidad. Dirección concede
o revoca cada operación mediante POST con CSRF y confirmación. La mensualidad
concede solo consulta, cobro mensual y solicitud de parcialidad; no habilita
aprobaciones, anulaciones, flags técnicos o permisos arbitrarios. Revocar una
operación conserva la otra y su permiso de consulta compartido. Las cuentas
correctamente habilitadas permanecen dentro del alcance de administración de
Dirección; permisos ajenos siguen protegiéndolas de esa administración ordinaria.

Las notificaciones se integran con las existentes: Dirección recibe nuevas
solicitudes y el solicitante recibe su resolución. Se entregan con
`transaction.on_commit`, son idempotentes y solo las consulta o marca como leídas
su destinatario, incluso desde Admin. No contienen nombres, importes ni expedientes.

## 4. Interfaz y organización

La ficha incluye diez filas con importe, abonado, saldo, estado y acciones
autorizadas. Hay cobro completo, solicitud, bandeja de Dirección, detalle de
resolución, abono autorizado, historial paginado y comprobante imprimible.
La navegación incorpora Parcialidades y los avisos propios. La tarjeta general
Pagos sigue deshabilitada; el login flotante permanece intacto.

Rutas bajo `/pagos/`:

| Ruta | Función |
| --- | --- |
| `mensualidades/inscripcion/<id>/preparar/` | Preparación explícita mediante POST. |
| `mensualidad/<id>/pago/`, `parcial/`, `historial/` | Cobro completo, solicitud e historial. |
| `parcialidades/` y `parcialidades/<uuid>/` | Bandeja y detalle autorizado. |
| `parcialidades/<uuid>/aprobar/`, `rechazar/`, `cobro/` | Resolución POST y recepción posterior de efectivo. |
| `mensualidad/comprobante/<uuid>/` | Comprobante privado e imprimible. |
| `mensualidades/notificacion/<id>/leer/` | Lectura de un aviso propio mediante POST. |

Los comprobantes conservan referencia UUID, colegio, estudiante, ciclo y mes,
importe recibido, saldo posterior, fecha, receptor y Efectivo. Se identifican como
**comprobantes internos, sin carácter de factura fiscal**.

Archivos nuevos: `apps/pagos/mensual_{models,services,policy,notifications,admin,
forms,views,urls}.py`, `test_mensualidades.py`, dos migraciones, plantillas
`templates/pagos/mensualidades/`, recursos CSS/JS del módulo y parcial de caja.
Se integraron los modelos, admin, servicios y rutas de pagos; la habilitación y
administración institucional de caja; ficha, navegación y notificaciones existentes.
Se actualizaron `README.md` y este reporte. No se añadieron dependencias.

## 5. Respaldo, migraciones y conservación

Respaldo consistente mediante `sqlite3.Connection.backup()`, origen de solo
lectura y destino nuevo con acceso local restringido:

```text
backups/csa052-20261014-152336-07c8be57/respaldo-previo.sqlite3
Tamaño: 491520 bytes
SHA-256: 595b7dbdfc60b6c938544f95f6c75c2258fab4c48c4f9b045eb12435d02e6f2a
```

Se comprobaron esquema y filas idénticos, integridad `ok`, cero infracciones de
claves foráneas y origen intacto. Inmediatamente antes de migrar se verificaron
nuevamente las huellas de SQLite, `.env` y la copia. El respaldo queda excluido.

Migraciones revisadas mediante plan y SQL, y aplicadas correctamente:

```text
usuarios.0004_habilitacioncaja_tipo_cobro_and_more
pagos.0002_mensualidad_solicitudparcialmensualidad_and_more
```

La primera añade el tipo de cobro, índice y restricción. SQLite reconstruye la
tabla de habilitaciones copiando sus columnas y asignando Inscripción a la
evidencia previa; no elimina sus registros. La segunda crea cuatro tablas y sus
restricciones. No se insertan datos de negocio ni se cambian asignaciones reales.

Comparación por fila de las columnas anteriores contra el respaldo:

| Comprobación | Resultado |
| --- | --- |
| Conjuntos anteriores de datos de negocio y permisos | 24 tablas intactas. |
| Usuarios y grupos | 2 usuarios, 4 grupos, conservados. |
| Permisos directos / relaciones grupo–permiso | 0 / 25, sin cambios. |
| Dirección | 0 directos, 12 heredados, cuenta ordinaria activa. |
| Ofertas y tarifas | 23 / 23, intactas. |
| Migraciones / ContentTypes / objetos Permission | 29 / 25 / 97. |
| Nuevas obligaciones, solicitudes, pagos y notificaciones reales | 0 en las cuatro tablas. |
| Integridad y claves foráneas | `ok`, cero infracciones. |

Se conservan cuentas, hashes de contraseñas, sesiones, expedientes, pagos de
inscripción y evidencia anteriores. `.env`, configuración, catálogo académico,
roles, login y Bootstrap conservan sus huellas. No se crearon cuentas, estudiantes,
cobros ni habilitaciones ficticias en la base principal.

## 6. Verificaciones

Se añadieron exactamente **ocho pruebas** reutilizando `RegistroHTTPBase`:
generación y reversión al formalizar; tarifas históricas y pago anticipado;
solicitudes y privacidad de avisos; autoridad, CSRF y separación de funciones;
parcialidad atómica, uso único y abonos; importes, caducidad, invalidación e
idempotencia; caja independiente y Admin inmutable; compatibilidad con correcciones.

Las 63 pruebas focalizadas de pagos, usuarios y roles aprobaron. Tras el último
ajuste, las ocho nuevas aprobaron nuevamente en 5.807 segundos.

Comandos finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- Suite completa final: **279 pruebas aprobadas en 179.105 segundos**, conservando
  las 271 anteriores y agregando ocho. Se ejecutó una sola vez al finalizar.
- `migrate --plan`: ninguna operación pendiente.

Una comprobación adicional con servicios reales y SQLite temporal verificó:
dos cobros completos simultáneos producen uno; un token simultáneo produce un
pago y un reenvío; una autorización parcial se utiliza una vez; aprobación contra
cobro completo conserva saldo cero y solicitud invalidada. Integridad `ok` y
claves foráneas sin infracciones. No añadió métodos a la suite ni usó datos reales.

Chrome revisó vistas y plantillas reales sobre SQLite en memoria: 60 casos en
1440, 768, 390 y 320 px, incluyendo texto al 200 %, más cinco casos de compactación.
Sin desbordamientos, errores JavaScript, recursos rotos, IDs duplicados o fallos
detectados de contraste. Ocho controles recorridos por teclado presentaron foco
visible. Menú móvil, vista imprimible, previsualización de saldo y operación sin
JavaScript verificados. Se inspeccionaron capturas de escritorio y móvil.

Chrome requirió ejecución autorizada fuera de las restricciones de procesos;
servidores y perfiles temporales quedaron cerrados o retirados. SQLite y `.env`
conservaron sus huellas durante la revisión. Evidencia privada excluida de Git:
`tmp/csa052-visual/results.json`, `compact-results.json` y capturas.

## 7. Seguridad, Git y pendientes

Los servicios revalidan cuenta activa, contraseña inicial cambiada, permisos y
habilitación. Los formularios rechazan campos arbitrarios, archivos y repeticiones;
la confirmación usa POST, CSRF y tokens de sesión por actor, mes y operación.
Se aplican transacciones atómicas, restricciones únicas y revalidación de saldo
dentro del bloqueo. No se editan movimientos desde Admin ni se registran cuerpos
de formularios, importes o datos personales en logs. Las respuestas privadas usan
`no-store`. Se conserva la redacción de rutas financieras existente.

SQLite obtiene el bloqueo de escritor antes de leer saldos; los motores con
bloqueo por fila bloquean actor, inscripción, mensualidad y solicitud. Antes de
migrar a PostgreSQL o MariaDB habrá que comprobar aislamiento, deadlocks,
orden de bloqueos y reintentos. No se declaran probados otros motores.
Referencias: [Django: bloqueos por fila](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update)
y [acciones posteriores a commit](https://docs.djangoproject.com/en/5.2/topics/db/transactions/#performing-actions-after-commit).

Git: `main`, cinco commits, último `85ce363`; CSA-05.2 modificada o sin rastrear,
sin preparar cambios en el índice, sin remotos ni push. SQLite, `.env`, `.venv`,
fotografías, respaldos y evidencia temporal permanecen excluidos. Las migraciones
sí son versionables.

La auditoría final revisó 214 archivos candidatos: no incluyen la clave local,
claves privadas ni rutas sensibles. `git diff --check` aprobó; Git muestra
únicamente sus avisos habituales de conversión LF/CRLF en Windows.

Pendientes: política para ingresos tardíos y fechas de vencimiento; anulaciones,
reversiones, mensualidades con otros medios, reportes de caja y pagos en línea.
No se modifican tarifas históricas ni se inventan multas o exoneraciones.
La entrega de avisos mantiene el mecanismo posterior al commit y reintento técnico
idempotente, sin cola automática. Una invalidación posterior de una solicitud ya
resuelta no duplica su aviso de resolución; el detalle muestra el estado actual.

Se conserva el bloqueo de cambios de oferta tras pagos de inscripción; las
correcciones personales autorizadas siguen disponibles con mensualidades pagadas.
No se implementan ajustes financieros por corrección académica.

Se detiene la etapa para revisión antes de continuar con anulaciones o reportes.
