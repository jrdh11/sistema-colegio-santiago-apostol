# CSA-05.3 — Anulaciones autorizadas de pagos

Fecha: 14 de octubre de 2026, America/Guatemala.

Resultado: solicitudes, autorización institucional y ejecución de reversiones
compensatorias de pagos de inscripción y mensualidad. El cobro original permanece
intacto. No se registran devoluciones físicas de efectivo ni facturas fiscales.
Los cambios quedan sin commit para revisión.

## 1. Revisión previa y respaldo

Se confirmó exclusivamente el directorio del proyecto CSA y la rama `main`.
`check` y `makemigrations --check --dry-run` aprobaron antes de modificarlo;
las 16 pruebas existentes de cobros y mensualidades aprobaron en 6.168 segundos.
La suite integral se reservó para una única ejecución al finalizar.

Se revisaron pagos, restricciones de matrícula, habilitaciones, permisos y
correcciones. Dirección conserva cero permisos individuales y 12 de su grupo;
no se modificaron cuentas, contraseñas ni asignaciones reales.

Antes de migrar se generó una copia consistente mediante
`sqlite3.Connection.backup()`, con origen de solo lectura, destino nuevo y
acceso local restringido:

```text
backups/csa053-20261014-160245-e0444854/respaldo-previo.sqlite3
Tamaño: 634880 bytes
SHA-256: 41757e17d543545e70d26aef2c1c47b581a52a4524be57c61a3e8b7b9f9a4f6a
```

Esquema y registros coinciden con el origen. Integridad `ok`, cero infracciones
de claves foráneas y origen intacto al copiar. Inmediatamente antes de aplicar
las migraciones se volvieron a comprobar las huellas de SQLite, `.env` y la copia.
El respaldo permanece privado y excluido de Git.

## 2. Modelos, autorización y ejecución

| Modelo | Evidencia conservada |
| --- | --- |
| `SolicitudAnulacionPago` | UUID, original de inscripción o mensualidad, importe exacto, inscripción, solicitante, motivo, fechas, autoridad, resolución, ejecución y cierre. |
| `ReversionPago` | Original protegido, solicitud única, importe exacto, UUID, referencia y token únicos, ejecutor, autoridad, fecha y saldos históricos anteriores y posteriores. |
| `NotificacionAnulacion` | Destinatario, solicitud, tipo, mensaje breve sin datos personales, fecha y estado de lectura. |

Cada solicitud apunta exclusivamente a un tipo de pago mediante relaciones
explícitas y una restricción SQL. Los estados son `PENDIENTE`, `APROBADA`,
`RECHAZADA`, `EJECUTADA` e `INVALIDADA`. No se admiten solicitudes sin motivo
ni pendientes/aprobadas simultáneas para el mismo movimiento.

Las relaciones históricas usan `PROTECT`. La reversión es única por pago y por
solicitud. Se bloquean modificación, eliminación y escrituras masivas ordinarias;
Django Admin solo permite consulta técnica. Los cuatro permisos nativos existentes
de PagoInscripcion permanecen intactos; los tres modelos nuevos no generan permisos
nativos adicionales y reutilizan el catálogo institucional.

Los servicios específicos son `crear_solicitud_anulacion`, `aprobar_anulacion`,
`rechazar_anulacion` y `ejecutar_anulacion`. Solicitar y aprobar no crean una
reversión. Ejecutar toma el importe del original, sin campos económicos editables,
y confirma movimiento, matrícula y estado de solicitud atómicamente.

| Actor | Solicitar / ejecutar | Aprobar / rechazar |
| --- | --- | --- |
| Secretaría / Caja | Con habilitación expresa de anulación para ese tipo de cobro; ejecuta el solicitante. | No. |
| Dirección | Sin acceso de caja automático. | Con rol real, permiso institucional y cuenta activa; sin autoaprobación. |
| Coordinación / Docente | No por su rol. | No. |
| Superusuario técnico | Sin habilitación de caja automática. | No sustituye a Dirección. |

Se reutilizan `usuarios.solicitar_anulacion_pago` y
`usuarios.autorizar_anulacion_pago`, junto a los permisos de consulta y operación
del tipo correspondiente. Caja y autoridad se revalidan en el servidor. Ejecutar
requiere que el aprobador conserve su autorización institucional vigente.

`HabilitacionCaja.permite_anulaciones` es `False` por defecto. Dirección puede
guardar la autorización específica desde el detalle de Secretaría, separadamente
para inscripción y mensualidades. Solo agrega el permiso de solicitud, nunca
aprobación, anulaciones de otro tipo, `is_staff`, `is_superuser` o permisos arbitrarios.
Revocar conserva las otras habilitaciones y retira el permiso compartido cuando
deja de estar respaldado. Las cuentas ordinarias con evidencia válida permanecen
dentro del alcance administrativo autorizado.

## 3. Saldos y matrícula

El pago confirmado original nunca cambia ni se elimina. Los saldos suman los
pagos originales que no tienen una reversión compensatoria; esto equivale a
descontar del total los movimientos revertidos, siempre completos y únicos.
Se utilizan `Decimal` e importes históricos, sin recalcular tarifas ni mantener
un saldo actual duplicado.

Una reversión mensual restaura el saldo correspondiente y recalcula su estado.
Las solicitudes de parcialidad pendientes o aprobadas que pierden validez se
invalidan. Las autorizaciones parciales utilizadas conservan su estado y evidencia:
no pueden reutilizarse para volver a cobrar.

Al revertir inscripción:

- Si quedan otros pagos de inscripción válidos, se conserva `INSCRITO` y su
  fecha y responsable de formalización.
- Si no queda ninguno y tampoco hay pagos mensuales válidos, el método privado
  `_revertir_formalizacion_por_anulacion` comprueba la reversión autorizada y
  devuelve la matrícula a `PREINSCRITO` dentro de la misma transacción.
- Si quedan mensualidades con pagos válidos, la última anulación de inscripción
  se bloquea. Una autorización que dejó de ser ejecutable se invalida sin reversión.

El retorno a Preinscrito respeta la restricción SQL existente: limpia solamente
los campos de formalización vigente. La fecha y el responsable anteriores quedan
copiados en la reversión, junto a los estados anterior/posterior. La fecha y el
usuario originales de preinscripción no cambian. No se abrió una edición manual
ni una actualización genérica de atributos.

Las diez obligaciones mensuales históricas se conservan, con acceso de consulta
desde la ficha, y los nuevos cobros quedan bloqueados mientras esté Preinscrito.
Un nuevo pago válido puede formalizar nuevamente sin duplicar mensualidades;
la evidencia de las formalizaciones anteriores sigue disponible.

Las correcciones académicas mantienen su protección conservadora cuando existe
historial financiero, incluso si sus cobros fueron revertidos. No se implementó
un cambio de oferta que reescriba obligaciones históricas.

## 4. Interfaz y notificaciones

Los historiales muestran cobros y reversiones diferenciados con sus referencias,
fechas, importes y saldos del momento. El comprobante original indica **Anulado**
y enlaza a una constancia imprimible. Esta incluye colegio, original, estudiante,
concepto, importe revertido, motivo, autoridad y ejecutor, fechas y referencia única.
Se identifica como documento interno sin carácter de factura fiscal y sin
confirmar una devolución física de efectivo.

Rutas con namespace `pagos`, bajo `/pagos/`:

| Ruta | Función |
| --- | --- |
| `anulaciones/` | Bandeja paginada, con filtro de estado. |
| `anulaciones/inscripcion/<uuid>/solicitar/` y `anulaciones/mensualidad/<uuid>/solicitar/` | Solicitud sobre un original. |
| `anulaciones/<uuid>/` | Detalle y evidencia de resolución. |
| `anulaciones/<uuid>/aprobar/`, `rechazar/`, `ejecutar/` | Resolución POST y ejecución confirmada. |
| `anulaciones/constancia/<uuid>/` | Constancia privada e imprimible. |
| `anulaciones/notificacion/<id>/leer/` | Marcar un aviso propio mediante POST. |

Dirección recibe avisos de nuevas solicitudes; el solicitante recibe la resolución.
La entrega posterior al commit es idempotente y no incluye datos estudiantiles,
importes ni identificadores de expedientes. Listado, contador y Admin filtran por
destinatario; los avisos ajenos no se pueden consultar o marcar. Se reutiliza la
bandeja privada de notificaciones existente.

Se mantuvieron paleta y componentes institucionales. El login flotante, sus
recursos y el catálogo académico no cambian. La tarjeta general Pagos continúa
deshabilitada; los flujos se abren desde los historiales del expediente.

## 5. Migraciones y archivos

Migraciones revisadas mediante plan y SQL, aplicadas correctamente:

```text
usuarios.0005_habilitacioncaja_permite_anulaciones_and_more
pagos.0003_anulaciones_autorizadas
```

La primera añade un booleano con valor inicial falso y su restricción. SQLite
reconstruye la tabla de habilitaciones copiando todas las columnas previas;
no habilita anulaciones ni cambia permisos reales. La segunda crea tres tablas
con índices y restricciones, sin datos de negocio. No hay migración de Inscripcion
ni cambios a su restricción de formalización. Total: **31 migraciones**.

El código nuevo se concentra en `apps/pagos/anulacion_*.py`, sus plantillas,
recursos y `test_anulaciones.py`. Se integraron los saldos netos, historiales,
comprobantes, navegación, avisos y habilitación auditada. Se añadió el método
limitado de matrícula y se actualizaron `README.md` y este reporte. No se añadieron
dependencias ni se modificaron pruebas anteriores.

## 6. Pruebas, seguridad y conservación

Se añadieron exactamente ocho pruebas: solicitud/aprobación y avisos privados;
autoridad y habilitación específica; reversión de inscripción con otros abonos;
retorno auditado a Preinscrito y nueva formalización; reversión mensual y
parcialidades; bloqueo del último pago con mensualidades válidas; idempotencia
y doble anulación; reversión atómica ante fallo e inmutabilidad de Admin.

Las 63 pruebas focalizadas de pagos, usuarios y roles aprobaron. Las ocho nuevas,
con fecha de cierre e historial de Preinscrito, aprobaron en 9.754 segundos.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- Suite completa final: **287 pruebas aprobadas en 161.057 segundos**, conservando
  las 279 anteriores y agregando ocho; una sola ejecución integral al finalizar.
- `migrate --plan`: ninguna operación pendiente.

Una comprobación adicional en SQLite temporal confirmó un solo efecto ante
ejecuciones con el mismo token o con tokens distintos. La última reversión de
inscripción y un cobro mensual concurrentes se bloquearon de forma coherente;
un abono de inscripción concurrente conservó el saldo neto y la matrícula.
Integridad `ok`, cero infracciones; no añadió métodos de prueba ni datos reales.

La revisión visual utilizó plantillas reales y SQLite en memoria: 72 casos
iniciales y 18 finales en 1440, 768, 390 y 320 px, incluyendo texto ampliado,
errores e historial tras volver a Preinscrito. Sin desbordamientos, recursos
rotos, errores JavaScript o problemas detectados de contraste y descripciones
de errores. Se verificaron menú móvil, impresión y formularios sin JavaScript.
Las capturas de escritorio y móvil se inspeccionaron. Evidencia excluida de Git:
`tmp/csa053-visual/results.json`, `final-layout.json` y capturas. Servidor y perfil
temporal quedaron cerrados. SQLite y `.env` conservaron sus huellas durante la revisión.

Los servicios comparten el bloqueo de inscripción con cobros y parcialidades.
Saldo y autorización se revalidan dentro de `atomic`, con restricciones únicas,
confirmación expresa y tokens de sesión ligados a actor, objetivo y acción.
Las acciones usan CSRF, los formularios rechazan atributos arbitrarios y las
respuestas privadas son `no-store`. Se conservan los filtros de logs y el ocultamiento
de parámetros privados. No se registran motivos, importes o datos personales en logs.

Comparación de las columnas y filas anteriores contra el respaldo:

| Comprobación | Resultado |
| --- | --- |
| Datos anteriores de negocio y permisos | 28 tablas intactas. |
| Usuarios / grupos / relaciones grupo–permiso | 2 / 4 / 25, conservados. |
| Dirección | Activa, ordinaria; 0 directos y 12 heredados. |
| Permisos directos totales / objetos Permission | 0 / 97, sin cambios. |
| Ofertas / tarifas | 23 / 23, intactas. |
| Migraciones / ContentTypes | 31 / 28. |
| Solicitudes, reversiones y avisos nuevos reales | 0 en cada tabla nueva. |
| Integridad / infracciones de claves foráneas | `ok` / 0. |

Se conservan cuentas, contraseñas almacenadas, sesiones, habilitaciones,
expedientes, obligaciones y pagos anteriores. Los 30 archivos protegidos y `.env`
mantienen sus huellas. No se crean usuarios, estudiantes o movimientos ficticios
en la base principal. No se ejecutan `flush` ni borrados de información.

## 7. Git y pendientes

Git permanece en `main`, con cinco commits y `85ce363` como último. CSA-05.2 y
CSA-05.3 quedan sin commit, con índice sin preparar, sin remotos ni push. Código,
plantillas, documentación y migraciones son versionables; secretos, SQLite,
fotografías, entornos, respaldos y evidencia temporal permanecen excluidos.

La auditoría final revisó 237 archivos candidatos, sin encontrar la clave local,
claves privadas o rutas sensibles. `git diff --check` aprobó. Las dos migraciones
nuevas pueden versionarse; no se prepararon archivos en el índice.

Pendientes: procedimiento institucional de regularización cuando existan
mensualidades válidas; devoluciones físicas, cierres y reportes de caja. No hay
anulaciones parciales ni sustitución del cajero solicitante para ejecutar una
solicitud. La autoridad debe conservar su permiso al ejecutar; de lo contrario,
el flujo se bloquea para revisión institucional.

La entrega de avisos conserva el reintento técnico idempotente, sin cola ni
reintento automático. Un cierre posterior no duplica un aviso de resolución ya
existente; el detalle muestra el resultado y su fecha de cierre. Antes de cambiar
a PostgreSQL o MariaDB deberán verificarse aislamiento, bloqueos y reintentos;
la concurrencia se comprobó únicamente con SQLite.

No se modificaron WordPress, hosting, producción o tarifas históricas.
La etapa se detiene para revisión, sin continuar con devoluciones o reportes.
