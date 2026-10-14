# CSA-05.1 — Pagos de inscripción y formalización

Fecha: 14 de octubre de 2026, America/Guatemala.

Resultado: cobros de inscripción en efectivo, iniciales o posteriores, con
formalización transaccional, saldos derivados, comprobantes internos y
habilitación auditada del personal de caja. Los cambios quedan sin commit.

## 1. Modelos y relaciones financieras

Se verificó exclusivamente el directorio CSA, rama `main`. Antes de modificar
el sistema, `check` y la comprobación de migraciones aprobaron; las **263 pruebas
anteriores aprobaron en 48.143 segundos**. Se conservaron los cambios de CSA-04.

| Modelo | Responsabilidad |
| --- | --- |
| `pagos.PagoInscripcion` | Movimiento confirmado en efectivo, inscripción y tarifa protegidas, UUID, monto Decimal, fecha del servidor, receptor, referencia única, token idempotente y observaciones. |
| `usuarios.HabilitacionCaja` | Evidencia de cada habilitación o revocación: cuenta de Secretaría, autoridad de Dirección, fecha, decisión y UUID. No reemplaza grupos o permisos nativos. |
| `inscripciones.Inscripcion` | Conserva costo y tarifa históricos; incorpora `fecha_formalizacion` y `formalizado_por`, independientes del registro original. |

Los pagos conservan además costo, total abonado anterior y saldo restante del
momento del comprobante. Esos valores son evidencia histórica inmutable;
no constituyen un saldo actual mantenido o actualizado en paralelo.

Las relaciones utilizan `PROTECT`. Hay restricciones SQL de monto positivo,
método Efectivo, estado Confirmado, moneda GTQ, importes no negativos y coherencia
del comprobante. UUID, referencia y token son únicos. La referencia usa UUID,
sin `COUNT(*) + 1`. Pago y habilitación no admiten borrado, edición o escrituras
masivas ordinarias. No existe una anulación o reversión operativa en esta etapa.

## 2. Archivos creados y modificados

Creados:

| Archivos | Propósito |
| --- | --- |
| `apps/pagos/__init__.py`, `apps.py`, `models.py`, `admin.py` | Aplicación financiera, movimientos y administración técnica de consulta. |
| `apps/pagos/services.py`, `registration.py`, `policy.py` | Cobro, saldo, formalización, registro inicial coordinado y autorización de caja. |
| `apps/pagos/forms.py`, `views.py`, `urls.py` | Formularios, tokens de sesión, abonos, historial y comprobante. |
| `apps/pagos/tests.py` | Exactamente ocho pruebas nuevas, reutilizando `RegistroHTTPBase`. |
| `apps/pagos/migrations/__init__.py`, `0001_initial.py` | Migración financiera inicial. |
| `apps/usuarios/caja.py`, `caja_admin.py` | Evidencia y comprobación de habilitación; consulta técnica de auditoría. |
| `apps/usuarios/migrations/0003_habilitacioncaja.py` | Tabla de habilitaciones. |
| `apps/inscripciones/migrations/0002_inscripcion_fecha_formalizacion_and_more.py` | Campos y restricción de formalización. |
| `templates/pagos/base.html`, `abono.html`, `historial.html`, `comprobante.html` | Pantallas financieras e impresión. |
| `templates/pagos/includes/resumen.html`, `tabla.html` | Resumen económico e historial reutilizables. |
| `static/pagos/css/pagos.css`, `static/pagos/js/pagos.js` | Componentes del módulo, saldos informativos y acción de impresión. |
| `docs/CSA-05.1-cobros-inscripcion.md` | Este reporte. |

Modificados:

| Archivo | Cambio |
| --- | --- |
| `config/settings.py`, `config/urls.py` | Aplicación y namespace de pagos. |
| `apps/inscripciones/models.py` | Campos de formalización y coherencia entre estado y evidencia. Las escrituras ordinarias continúan protegidas. |
| `apps/inscripciones/forms.py`, `views.py` | Dos flujos reales de registro, comprobación de autorización y pagos de la ficha. |
| `templates/inscripciones/nueva.html`, `ficha.html` | Pago inicial, saldos, últimos movimientos y abonos. |
| `static/inscripciones/js/preinscripcion.js` | Previsualización en centavos enteros y conservación de la acción al impedir doble envío. |
| `apps/correcciones/services.py` | Comprobación explícita de pagos y coordinación transaccional con correcciones. |
| `apps/usuarios/models.py`, `admin.py` | Importación del modelo y administración de evidencia de caja; UserAdmin y GroupAdmin conservan sus controles. |
| `apps/usuarios/personal_policy.py`, `personal_services.py` | Habilitación limitada y administración de cuentas con el par de permisos de caja auditado. |
| `apps/usuarios/personal_forms.py`, `personal_views.py`, `personal_urls.py` | Confirmación y acción POST de habilitar/revocar caja. |
| `templates/usuarios/personal/detalle.html` | Estado y control autorizado de caja. |
| `apps/usuarios/middleware.py`, `apps/estudiantes/logging.py` | Redacción de datos y rutas privadas del nuevo flujo. |
| `README.md` | Uso, permisos, verificaciones y documentación actualizados. |

No se añadieron dependencias. El login flotante, las 23 ofertas y tarifas y el
catálogo institucional de permisos siguen sin cambios.

## 3. Flujo de pago inicial

**Guardar preinscripción** conserva la operación anterior: expediente,
encargado, relación e inscripción `PREINSCRITO`, sin efectivo ni formalización.

**Inscribir y registrar pago** aparece únicamente para caja habilitada. Exige
además registrar preinscripciones, seleccionar pago total o parcial y confirmar
expresamente la recepción del efectivo. El total se obtiene del costo guardado
por el servidor; el parcial utiliza un importe Decimal positivo de dos decimales.
No se aceptan estados, precios, receptores o fechas enviados por el navegador.

`registrar_inscripcion_con_pago` reutiliza `registrar_preinscripcion` y
`confirmar_pago` dentro de `atomic(durable=True)`. Su frontera transaccional
impide envolver el registro compuesto en otra transacción que revierta después
de retornar. Un fallo revierte expediente, contactos, inscripción y pago, y
compensa exclusivamente la fotografía nueva. Un expediente reutilizado conserva
su fotografía y datos anteriores. Las vistas actuales no utilizan `ATOMIC_REQUESTS`.

El primer pago cambia `PREINSCRITO` a `INSCRITO`, guarda fecha y receptor de
formalización y mantiene fecha y registrador originales. Pago y transición tienen
la misma fecha del servidor y se confirman en una sola transacción.
Se aplica POST/Redirect/GET hacia el comprobante o una ruta que el actor pueda consultar.

El token del registro también identifica el cobro inicial. Repetir la misma
operación no crea otro pago. Un token que ya guardó una preinscripción sin dinero
no puede convertirse en registro con pago: el abono debe usar su propio flujo.

## 4. Abonos posteriores

Una ficha con permiso financiero muestra costo original, abonado, saldo y hasta
diez movimientos recientes. El historial completo pagina a 25 registros.
**Registrar abono** exige consulta de inscripciones, consulta de pagos y caja
habilitada. Si el saldo es cero o la inscripción está anulada no hay nuevos cobros.

El formulario muestra saldo actual, monto en efectivo, saldo resultante,
observaciones opcionales y confirmación obligatoria. El servidor vuelve a validar
saldo y permisos dentro de la transacción. Los abonos no alteran fecha ni receptor
de la primera formalización, ni fecha y usuario originales de preinscripción.

Tokens de abono separados, emitidos para sesión, actor e inscripción, tienen
vigencia de dos horas y un máximo de 16 recientes. Reutilizar un token con otro
monto, inscripción, receptor u observaciones se rechaza. La restricción única
impide duplicación aun con solicitudes simultáneas.

## 5. Estados y saldos

```text
Saldo actual = costo histórico de Inscripcion − suma de pagos confirmados
```

El servicio suma importes Decimal en Python; no utiliza `float` ni tarifas nuevas
para recalcular la obligación. Las previsualizaciones JavaScript trabajan en
centavos enteros y no autorizan ni confirman operaciones.

| Estado de matrícula | Categoría financiera derivada |
| --- | --- |
| `PREINSCRITO` sin pagos | Preinscrito |
| `INSCRITO` con pago parcial | Inscrito con saldo |
| `INSCRITO` con costo cubierto | Inscrito pagado |

Las categorías financieras no se almacenan como estados de matrícula ni columnas
de saldo. Los importes de un comprobante no cambian al recibir abonos posteriores.
Un monto cero, negativo, no finito, con fracciones de centavo, superior al saldo
o correspondiente a una inscripción inexistente/anulada se rechaza.

## 6. Permisos del personal y auditoría especial

Se reutilizan `usuarios.consultar_pagos` y
`usuarios.registrar_cobro_inscripcion`; no se agregan permisos institucionales
ni se ejecuta una sincronización que cambie asignaciones reales.

| Actor | Consultar pagos por defecto | Cobrar | Habilitar/revocar caja |
| --- | --- | --- | --- |
| Dirección | Sí | No por pertenecer a Dirección | Sí, sobre Secretaría ordinaria de su alcance |
| Coordinación Académica | No | No | No |
| Secretaría | Solo con habilitación específica | Solo habilitada y con permiso real | No |
| Docente | No | No | No |
| Superusuario técnico | Consulta técnica nativa | No automáticamente | No desde la administración institucional |

La nueva habilitación operativa se limita a Secretaría ordinaria con grupo único,
cuenta activa y exactamente los permisos individuales de consulta y cobro de
inscripción. Dirección requiere autoridad institucional y permisos de consulta
de personal, gestión de estado y consulta de pagos. No puede habilitarse a sí misma,
cuentas técnicas, grupos mixtos o cuentas con permisos adicionales.

La acción POST con CSRF y confirmación concede o retira únicamente ese par;
no acepta grupos, permisos o flags arbitrarios. Cada cambio conserva evidencia.
Una operación idéntica no duplica el registro de habilitación. Nunca concede
`is_staff`, `is_superuser`, cobro de mensualidades o anulación.

Las cuentas de caja con evidencia vigente permanecen en el alcance de activación,
desactivación y recuperación controlada de credenciales de Dirección. Los demás
permisos individuales siguen protegiendo una cuenta de la administración ordinaria.
Cobrar también exige usuario activo y cambio obligatorio de contraseña completado;
un permiso nativo aislado o el bypass técnico de superusuario no habilitan caja.

**Auditoría previa real:**

| Medida | Inicio | Después de migrar |
| --- | --- | --- |
| Objetos `Permission` definidos | 93 | 97 |
| Relaciones directas `usuarios_usuario_user_permissions` | 85 | 85 |
| Relaciones `auth_group_permissions` | 25 | 25 |

Las **85 asignaciones son relaciones reales**, no una confusión con el número
de objetos Permission. Pertenecen a una cuenta ordinaria; los usuarios técnicos
no tienen asignaciones directas. Su distribución por aplicación es: Académico 28,
Admin 4, Auth 8, ContentTypes 4, Estudiantes 12, Inscripciones 4, Sessions 4 y
Usuarios 21. Incluyen permisos administrativos nativos, cobros de inscripción y
mensualidad y autorizaciones de parcial/anulación. Su justificación no puede
deducirse de los datos y requiere revisión autorizada de mínimo privilegio.

No se muestran nombres o credenciales, se remueven esas asignaciones ni se habilita
automáticamente esa cuenta como caja. Las asignaciones y flags existentes se
conservan. Los cuatro permisos adicionales tras migrar son nativos del modelo
PagoInscripcion, sin concederlos a usuarios o grupos.

## 7. Comprobantes y rutas

Cada pago tiene comprobante interno con colegio, referencia, fecha local,
estudiante, nivel/carrera/grado, ciclo, concepto Inscripción 2027, costo, recibido,
saldo posterior a ese pago, Efectivo y receptor. La vista imprime el documento
ocultando menú, encabezado de navegación y controles. Se identifica expresamente
como comprobante interno de efectivo, **sin carácter de factura fiscal**.

| Ruta | Método | Nombre y autorización |
| --- | --- | --- |
| `/inscripciones/nueva/` | GET, POST | Registro existente; pago requiere además caja habilitada. |
| `/pagos/inscripcion/<id>/abono/` | GET, POST | `pagos:registrar_abono`; consulta de ficha, consulta financiera y cobro. |
| `/pagos/inscripcion/<id>/` | GET | `pagos:historial`; consulta de ficha y consulta financiera. |
| `/pagos/comprobante/<uuid>/` | GET | `pagos:comprobante`; consulta financiera. |
| `/usuarios/<id>/caja/` | POST | `personal:caja`; Dirección y alcance permitido. |

Los comprobantes y respuestas privadas usan `no-store`; las acciones requieren
CSRF. Django Admin permite consulta técnica de pagos y habilitaciones, con
alta, modificación, borrado y acciones masivas bloqueados.
La tarjeta general Pagos permanece deshabilitada; se opera desde Inscripciones.

## 8. Integración con correcciones

Se reemplazó la detección genérica de una aplicación financiera por consulta
explícita de `PagoInscripcion.CONFIRMADO`. Cambiar oferta requiere `PREINSCRITO`
y ausencia de pagos. Incluso una oferta con el mismo precio queda bloqueada
después de cobrar; no se implementan ajustes financieros por cambio de grado.

Una solicitud pendiente que propone otra oferta bloquea el cobro hasta resolverse.
El servicio de correcciones y el de caja comparten protección transaccional;
ninguna aprobación puede modificar la obligación histórica ya cobrada.

Las correcciones personales autorizadas siguen disponibles. Una solicitud
personal creada antes del primer cobro puede aprobarse después: solo se admite
el cambio esperado `PREINSCRITO` → `INSCRITO` respaldado por pago confirmado,
conservando el contexto auditado y comprobando todos los demás valores originales.
No se relajan validaciones de obsolescencia, autoridad o separación de funciones.

## 9. Migraciones y respaldo

Se generaron, revisaron con `migrate --plan` y `sqlmigrate`, y aplicaron:

```text
inscripciones.0002_inscripcion_fecha_formalizacion_and_more
usuarios.0003_habilitacioncaja
pagos.0001_initial
```

SQLite añade dos columnas opcionales a Inscripcion y reconstruye su tabla para
incorporar la restricción de formalización mediante copia de todas las columnas
y recreación de índices. Se revisó esa operación, no un borrado de datos. La tabla
estaba vacía. Las otras migraciones crean dos tablas nuevas sin datos de negocio.
Pagos depende explícitamente del esquema de habilitación de caja.

Respaldo consistente verificado antes de migrar mediante conexión de origen de
solo lectura y `sqlite3.Connection.backup()`, con destino nuevo:

```text
backups/csa051-pre-migraciones-20261014-095548-17299022.sqlite3
Tamaño: 438272 bytes
SHA-256: 2393dfcb2984032d74e5cff9c637207459b592777bb02e10b93002b05c77232c
```

Esquema y filas idénticos al origen; integridad `ok`, sin infracciones de claves
foráneas y origen sin cambios al copiar. Se comprobaron las huellas de SQLite y
`.env` inmediatamente antes de ejecutar `manage.py migrate --noinput`.
Se conservan otros respaldos. `backups/` está excluido de Git.

Resultado: **27 migraciones aplicadas**. No se insertan pagos, habilitaciones,
expedientes o cuentas mediante migraciones; únicamente los metadatos nativos.

## 10. Pruebas y revisión visual

Se añadieron exactamente ocho pruebas que reúnen estos escenarios:

1. Preinscripción sin movimiento ni formalización.
2. Pago total, comprobante privado y reenvío del registro inicial.
3. Pago parcial con obligación histórica y saldo derivado.
4. Abonos posteriores, cierre de saldo, idempotencia y fechas originales.
5. Importes inválidos/excesivos, inexistencia, anulación, inmutabilidad y Admin.
6. Token reutilizado con otros datos o acción distinta.
7. Habilitación limitada, ausencia de escalamiento, cuenta administrable,
   inactivación, contraseña obligatoria, permisos adicionales y CSRF.
8. Corrección académica pendiente, bloqueo tras pago, corrección personal y
   reversión del registro inicial con limpieza de fotografía.

Se reutilizaron las utilidades anteriores y se ejecutaron pruebas focalizadas.
La primera integral encontró dos regresiones del flujo sin pago por una lista
demasiado restrictiva de campos adicionales. Se corrigió su alcance sin alterar
pruebas existentes: preinscripción conserva el comportamiento anterior y los
formularios de cobro rechazan campos ajenos. Las dos regresiones y ocho pruebas
financieras aprobaron juntas en 10.529 segundos.

Comandos finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- `test`: **271 pruebas aprobadas en 152.805 segundos**; se conservan las 263
  anteriores y se añaden ocho. No se eliminaron ni modificaron pruebas previas.
- `migrate --plan`: ninguna operación pendiente.

Una comprobación adicional utilizó los servicios reales y conexiones simultáneas
en un archivo SQLite temporal: dos cobros de Q200 sobre Q250 produjeron solo
uno confirmado; dos envíos del mismo token produjeron un solo movimiento;
aprobación académica y cobro concurrentes conservaron oferta, tarifa y costo
coherentes. Integridad `ok`. Esta comprobación no añadió métodos a la suite ni
utilizó datos de la SQLite principal.

La revisión visual con Chrome headless sobre vistas reales y SQLite en memoria
cubrió **45 casos** en 1440, 768, 390 y 320 px, con errores y texto al 200 %.
Se corrigió el ajuste del título del comprobante ampliado. La revisión final
no encontró desbordamientos, IDs duplicados, recursos rotos, errores JavaScript
o fallos en las comprobaciones de contraste. Se verificaron selección sin
JavaScript, los dos botones reales, total/parcial/saldo, abono, menú móvil e impresión.

Se inspeccionaron capturas de formulario, abono móvil y comprobante. Evidencia
local excluida: `tmp/csa051-visual/results.json` y capturas. El ejecutor de Browser
integrado no estaba disponible; se utilizó Chrome local con perfil propio temporal,
sin acceder a sesiones personales. Servidor y perfil quedaron cerrados o retirados.
Las huellas de SQLite y `.env` no cambiaron durante la revisión.

## 11. Conservación de información y seguridad

Se compararon todas las columnas anteriores y filas con el respaldo. Los registros
de las **24 tablas anteriores** conservan exactamente sus valores. Se añadieron
solamente esquema y metadatos de las nuevas entidades.

| Comprobación al cierre | Resultado |
| --- | --- |
| Usuarios reales | 2, conservados; un superusuario técnico activo. |
| Grupos y asignaciones | 4 grupos, 25 relaciones grupo–permiso y 85 directas, intactos. |
| Ofertas y tarifas 2027 | 23 y 23, intactas. |
| Estudiantes, encargados, relaciones e inscripciones | 0 en cada tabla. |
| Pagos y habilitaciones de caja | 0; no se registra dinero ficticio ni se habilitan cuentas reales. |
| Solicitudes y notificaciones reales | 0. |
| Migraciones, ContentTypes y objetos Permission | 27, 21 y 97. |
| Integridad y claves foráneas | `ok`, cero infracciones. |

Se verificaron 40 archivos protegidos sin cambios, incluidos login, Bootstrap,
catálogo académico, tarifas declarativas, política institucional y reportes
anteriores. `.env` conserva su huella. No se cambian contraseñas, sesiones,
permisos reales, WordPress, hosting o producción.

SQLite no aplica `SELECT FOR UPDATE`; admite un escritor simultáneo. El flujo
obtiene el bloqueo de escritura antes de leer saldo o propuesta, y después
valida y escribe dentro de la transacción. Un bloqueo temporal devuelve un error
de reintento, sin confirmar dinero ni exponer SQL. Es compatible con las
[reglas de bloqueo de Django](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update)
y las [transacciones de SQLite](https://www.sqlite.org/lang_transaction.html).

Las comprobaciones de permiso se repiten contra la cuenta actual dentro del
servicio. Pago y revocación de caja bloquean la cuenta en motores con bloqueo
por fila. Las restricciones únicas y la validación del saldo dentro de la
transacción completan la prevención de dobles cobros.

No se registran cuerpos, datos personales o importes en logs. Las rutas privadas
se redactan y el reporte de excepciones oculta datos de los formularios.
La validación de dinero rechaza floats, valores no finitos y fracciones de centavo.

## 12. Estado de Git

- Rama `main`, cuatro commits; último `d3ea723` de CSA-03.1.
- Sin cambios preparados, commits nuevos, remotos o push.
- CSA-04 y CSA-05.1 continúan modificadas o sin rastrear para revisión.
- Migraciones, código, plantillas y documentación pueden versionarse.
- `.env`, SQLite, fotografías, `.venv`, respaldos y `tmp/` están excluidos.

Se revisaron archivos candidatos: no contienen la clave local ni claves privadas
o archivos sensibles excluidos. No se modificó `.gitignore` ni se eliminaron
cambios anteriores.

## 13. Limitaciones y revisión manual

- Revisar con autorización las 85 asignaciones amplias de la cuenta ordinaria.
  No se han justificado ni corregido automáticamente.
- La caja de esta etapa se limita a Secretaría expresamente habilitada. Extenderla
  a otro rol requiere una política posterior; pertenecer a un grupo no basta.
- No se implementan mensualidades, anulaciones, reversión, cierres/reportes de
  caja, pagos en línea, facturas fiscales o ajustes académicos después del pago.
- La futura reversión deberá conservar el movimiento confirmado y vincular una
  operación compensatoria autorizada, con su evidencia y efecto de saldo.
- Antes de cambiar a PostgreSQL o MariaDB deberán probarse aislamiento, orden de
  bloqueos, deadlocks, reintentos y casos concurrentes. No se declara probado
  otro motor; SQLite puede requerir reenviar el mismo token ante contención.
- Se mantiene la limitación previa de notificaciones sin cola ni reintento
  automático. La prueba concurrente observó un aviso de entrega fallida después
  del commit de una corrección; la operación principal conservó su coherencia.
  Su entrega admite el reintento técnico idempotente documentado en CSA-04.2.
- Un comprobante conserva importes históricos; el nombre personal mostrado puede
  reflejar una corrección autorizada posterior del expediente. No se emite una
  certificación fiscal o firma electrónica.

Para probar localmente:

```powershell
Set-Location "C:\Users\Precision\Documents\sistema-colegio-santiago-apostol"
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Dirección puede crear manualmente una cuenta autorizada de Secretaría desde
Administración de usuarios, activar su acceso y habilitar caja en su detalle.
La persona debe cambiar su contraseña inicial antes de operar. La habilitación
requiere confirmación expresa y queda auditada. No introducir expedientes o
cobros ficticios en SQLite real para esta revisión: los flujos ya se probaron
en bases aisladas. Detener el servidor con `Ctrl+C`.

Se detiene esta etapa para revisión antes de mensualidades, anulaciones y reportes
de caja. No se realiza un commit de CSA-05.1.
