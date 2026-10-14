# CSA-05.4 — Control, arqueo y cierre de caja única

Fecha: 14 de octubre de 2026, America/Guatemala.

Resultado: caja institucional única, cobros integrados, arqueo versionado,
cierre autorizado y reportes imprimibles. **295 pruebas aprobadas**. No se crea
un commit de CSA-05.4; los cambios quedan pendientes de revisión.

## 1. Revisión y punto de restauración

Se confirmó exclusivamente el directorio del proyecto CSA y la rama `main`.
Las comprobaciones iniciales de Django y migraciones aprobaron. Las 24 pruebas
existentes de inscripción, mensualidades y anulaciones aprobaron en 5.469 segundos;
la ejecución integral se reservó para una sola vez al finalizar.

La revisión de SQLite confirmó dos usuarios, cuatro grupos, cero permisos directos
y 12 permisos heredados por la cuenta ordinaria de Dirección. No había estudiantes,
inscripciones, pagos ni reversiones reales. No se reclasifican movimientos históricos
ni se inventan jornadas para datos anteriores a esta integración.

Después de revisar candidatos y exclusiones se creó el commit autorizado:

```text
6fb27f65f329fa803a48dabbc94fcf53eb4ab1fc
CSA-05.2 y CSA-05.3: mensualidades y anulaciones autorizadas
```

Contiene únicamente el estado previo de CSA-05.2 y CSA-05.3. No incluye secretos,
SQLite, fotografías, respaldos ni archivos temporales. No se realizó push.

## 2. Modelos y responsabilidades

| Modelo | Responsabilidad |
| --- | --- |
| `CajaInstitucional` | Identidad estable de Caja General — Colegio Santiago Apóstol, moneda GTQ y estado activo. Restricción SQL de identidad y PK fijo impide una segunda caja. |
| `JornadaCaja` | Fecha operativa local, secuencia, fondo inicial, responsable y hora de apertura, excepción autorizada, estado, arqueo aprobado y evidencia del cierre. |
| `MovimientoCaja` | Entrada física de un único pago de inscripción o mensualidad, importe exacto, referencia, fecha y receptor originales. |
| `ArqueoCaja` | Versiones inmutables del efectivo contado, responsable, fecha, valores esperados, diferencia y justificación. |

Las relaciones usan `PROTECT`. UUID, referencias y tokens son únicos. Las
restricciones SQL impiden dos jornadas activas, duplicar un pago como entrada,
importes negativos y estados o evidencias incoherentes. Los modelos bloquean
edición, eliminación y escrituras masivas ordinarias. Django Admin permite solo
consulta técnica; sus permisos no sustituyen la autoridad institucional.

El código nuevo se concentra en `apps/pagos/caja_{models,services,policy,admin,
forms,views,urls}.py`, `test_caja.py`, `testing.py`, plantillas de `pagos/caja/`
y recursos de `static/pagos/`. Se integraron los servicios de cobro y registro
compuesto, modelos y rutas de pagos, navegación, catálogo de roles y preparaciones
de pruebas previas. Se actualizaron README y este reporte. No se añadieron
dependencias ni se modificaron el login flotante, sus recursos o las tarifas.

## 3. Apertura e integración de cobros

Dirección o una cuenta de Secretaría con habilitación auditada vigente puede
abrir caja, indicando fondo inicial y confirmación. Usuario, fecha operativa y
hora proceden del servidor. El fondo no es ingreso académico ni se arrastra
automáticamente del cierre anterior.

La jornada permanece abierta hasta resolverla. Si cambia la fecha local, los
nuevos cobros se bloquean. Cerrar fuera de su fecha exige una justificación y
conserva la hora real. Una segunda apertura del mismo día requiere Dirección,
confirmación y motivo explícitos; crea otra secuencia y conserva el cierre previo.

`confirmar_pago` y `confirmar_pago_mensualidad` exigen jornada ABIERTA de la fecha
actual y generan su entrada de caja en la misma transacción. Esto incluye cobros
completos, parcialidades autorizadas y abonos. La habilitación específica de cada
tipo continúa siendo obligatoria. No hay formulario de movimientos libres.

El registro inicial compuesto toma el bloqueo de caja antes de crear el expediente,
respetando `atomic(durable=True)`. Un fallo revierte registro, formalización, pago
y entrada; se compensa exclusivamente la fotografía nueva. **Guardar preinscripción**
sin pago sigue funcionando con caja cerrada. Los reenvíos idempotentes devuelven
la operación original sin generar otra entrada, incluso después del cierre.

## 4. Efectivo, anulaciones y conciliación

```text
Efectivo esperado = fondo inicial + entradas físicas originales
Neto académico = entradas de cobros − pagos administrativamente revertidos
Por conciliar = importe de esos cobros revertidos sin tratamiento físico documentado
Diferencia del arqueo = total contado − efectivo esperado
```

Todos los cálculos monetarios utilizan `Decimal`. No existe una columna de saldo
actual duplicada. Una reversión administrativa conserva el ingreso físico y no
crea egresos, devoluciones, depósitos o importes negativos ficticios.

Las reversiones se atribuyen a la jornada del cobro original. Si se ejecutan
después del cierre, su resumen histórico y arqueo permanecen intactos. El reporte
muestra separadamente las incidencias posteriores y el neto académico actual.
No se contabilizan como una salida de efectivo de la jornada nueva.

En esta etapa todo importe revertido permanece pendiente de conciliación porque
no existe todavía un procedimiento para documentar su tratamiento físico. El
cierre con esos importes exige revisión expresa, confirmación y justificación;
queda identificado con incidencias, aunque el conteo físico esté cuadrado.

## 5. Arqueo y cierre

Registrar un conteo pasa la jornada a **EN ARQUEO** y bloquea nuevos cobros y
aperturas. Una diferencia exige justificación. Se muestran los resultados
Cuadrado, Sobrante o Faltante. Un conteo corregido crea otra versión, sin editar
la anterior ni ajustar movimientos para forzar el cuadre.

Solo Dirección con permisos reales aprueba el cierre. No puede aprobar su propio
conteo. La vista envía el UUID del arqueo revisado y el servicio verifica dentro
de la transacción que sigue siendo el último; una nueva versión exige revisar
otra vez. Se requieren arqueo, confirmación y, cuando corresponda, motivos de
diferencias, conciliación o cierre fuera de fecha.

El cierre cambia una sola vez a **CERRADA** y conserva fecha, autoridad, arqueo
y resumen financiero con desglose por cajero. Un reenvío no vuelve a aprobar ni
modifica la evidencia. No hay reapertura ni cobros posteriores sobre esa jornada.

## 6. Permisos y pantallas

Se añadieron únicamente `usuarios.consultar_caja_general` y
`usuarios.aprobar_cierre_caja`, declarados para Dirección. El plan de
`configurar_roles --dry-run` se limitó a crear esos dos permisos y asignarlos al
grupo Dirección. Se comprobó el plan exacto y se aplicó transaccionalmente: no
retiró permisos ni modificó asignaciones individuales. La segunda simulación
confirma que no quedan cambios pendientes.

| Actor | Consulta | Apertura / arqueo | Cierre |
| --- | --- | --- | --- |
| Dirección | Todas las operaciones y reportes. | Sí. | Sí, sin aprobar su propio conteo. |
| Secretaría con caja habilitada | Operaciones propias y totales compartidos necesarios. | Sí. | No. |
| Secretaría sin habilitación, Coordinación y Docente | Sin acceso por defecto. | No. | No. |
| Superusuario técnico sin rol institucional | Consulta técnica en Admin. | Sin acceso automático. | No. |

Dirección conserva cero permisos individuales y pasa de 12 a 14 heredados. Sus
dos nuevas capacidades son
heredadas del grupo, sin conceder cobros, flags técnicos o autoridad financiera
adicional a Secretaría. Los controles se ejecutan en vistas y servicios.

Rutas bajo `/pagos/caja/`, namespace `pagos`:

| Ruta | Función |
| --- | --- |
| `/pagos/caja/` | Estado actual y jornadas recientes. |
| `abrir/` | Apertura GET/POST. |
| `movimientos/` | Consulta paginada y filtros de fecha, cajero, tipo y condición administrativa. |
| `jornada/<id>/arqueo/` | Conteo GET/POST e historial de versiones. |
| `jornada/<id>/revision/`, `jornada/<id>/cerrar/` | Revisión y aprobación POST por Dirección. |
| `jornada/<id>/reporte/`, `reportes/` | Resumen por jornada e intervalo, con impresión. |

La navegación muestra Caja solo con acceso autorizado. Los reportes incluyen
responsables, fondo, bruto, tipos de cobro, anulaciones, neto, esperado, contado,
diferencia e incidencias. El desglose por cajero contiene nombre, cantidad y
tipos de cobro; no atribuye diferencias de la caja compartida a una persona.
Secretaría no obtiene detalles o referencias de otros cajeros manipulando filtros.

## 7. Respaldo y migración

Respaldo consistente mediante `sqlite3.Connection.backup()`, origen de solo lectura,
destino nuevo y acceso local restringido:

```text
backups/csa054-20261014-164022-c9b78cb6/respaldo-previo.sqlite3
Tamaño: 770048 bytes
SHA-256: 9697e1ea18353be71e56dc8123f1327fc2a34a7a0de083f86b825609e69b44f2
```

Se verificaron esquema y registros idénticos al origen, integridad `ok`, ausencia
de infracciones de claves foráneas y origen intacto al copiar. El respaldo es
privado y está excluido de Git. Su huella y las de SQLite y `.env` se comprueban
inmediatamente antes de migrar.

La migración `pagos.0004_caja_unica_institucional` crea exclusivamente las cuatro
tablas nuevas y sus restricciones. Su operación de datos prepara la identidad
única de Caja General; no abre jornadas, inserta cobros ni modifica tablas de
negocio anteriores. Se revisaron plan, SQL y carga de identidad.

Se volvieron a verificar las tres huellas e integridades antes de aplicar:

```powershell
.\.venv\Scripts\python.exe manage.py migrate pagos 0004 --noinput
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
```

Resultado: migración aplicada, total **32 migraciones**, sin operaciones
pendientes. Los cuatro modelos nuevos no generan permisos nativos; se añaden
cuatro ContentTypes y únicamente los dos permisos institucionales previstos.

## 8. Pruebas y seguridad

Se añadieron exactamente ocho escenarios: apertura única y autoridades; dos
cajeros y tipos de cobro; bloqueo sin jornada y reversión del registro compuesto;
idempotencia, fallo transaccional y cambio de fecha; conteos versionados; cierre
institucional, versión revisada y apertura excepcional; privacidad y reportes
históricos; anulaciones sin egresos físicos.

Las preparaciones reutilizables de las 24 pruebas financieras previas abren una
jornada mediante los servicios reales en la base aislada. No se eliminaron
escenarios ni aserciones. Las expectativas de roles incorporan las dos nuevas
capacidades de Dirección. No existe un bypass de caja para pruebas en producción.

Las 24 pruebas financieras previas y las 39 de roles aprobaron. Las ocho nuevas
aprobaron después de incorporar la comprobación de versión del arqueo.

Una comprobación concurrente adicional utilizó servicios reales y un archivo
SQLite temporal: dos aperturas produjeron una sola jornada; dos cobros
compartieron la misma caja; cobro contra arqueo y cierre contra cobro respetaron
el bloqueo. Una reversión posterior conservó el cierre original, incluso con
el mismo instante de reloj, y dejó intacta la jornada nueva. Integridad `ok` y
cero infracciones. No añadió métodos a la suite ni datos a SQLite principal.

Chrome revisó las vistas y plantillas reales sobre SQLite en memoria: **72 casos
iniciales y 18 finales**, en 1440, 768, 390 y 320 px, incluyendo texto al 200 %.
Sin desbordamientos, recursos rotos, errores JavaScript ni problemas detectados
de contraste, IDs o descripciones de errores. Menú móvil, impresión y formularios
sin JavaScript comprobados. Se inspeccionaron capturas de escritorio y móvil.
La revisión no equivale a una certificación completa de accesibilidad.

Se verificaron 23 estados HTTP con dos cajeros ficticios, privacidad de referencias
y rechazo de cierre con el UUID de un arqueo anterior. Se corrigieron dos textos
con acentos dañados y se comprobó su contenido UTF-8 exacto. Evidencia local
excluida: `tmp/csa054-visual/results.json`, `final-layout.json` y capturas. Los
servidores y perfiles temporales quedaron cerrados o retirados; las huellas de
SQLite y `.env` se conservaron durante la revisión.

Comandos finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- Suite integral: **295 pruebas aprobadas en 39.393 segundos**; se conservan
  las 287 anteriores y se añaden ocho. Se ejecutó una sola vez al finalizar.
- `migrate --plan`: ninguna operación pendiente.
- Simulación final de roles: sin cambios pendientes, sin escrituras.

Las acciones utilizan POST y CSRF, listas cerradas de campos y confirmación
expresa. Aperturas y conteos tienen tokens de sesión por actor, operación y
objetivo; SQL aplica unicidad. El cierre utiliza transición condicionada e
identidad del último arqueo. Las respuestas privadas no se almacenan en caché y
se conservan los filtros de rutas y parámetros sensibles en logs.

Los servicios toman primero el bloqueo de Caja General y después los de cuenta,
inscripción y entidades del cobro. SQLite obtiene el bloqueo de escritor antes
de leer saldos o estados; los motores con bloqueo por fila usan `select_for_update`.
Cobros, arqueos, cierres y reversiones comparten el control institucional.

## 9. Conservación y Git

Se compararon por fila todas las columnas anteriores contra el respaldo.
Los **29 conjuntos anteriores de datos de negocio y cuentas** conservan sus
valores. Los metadatos anteriores también permanecen íntegros; solo se añaden la
migración, cuatro ContentTypes, dos permisos y sus dos relaciones con Dirección.

| Comprobación | Resultado |
| --- | --- |
| Usuarios / grupos | 2 / 4, conservados. |
| Permisos directos totales / Dirección | 0 / 0. |
| Permisos heredados de Dirección | 14: las 12 capacidades anteriores y las dos de caja. |
| Relaciones grupo–permiso / objetos Permission | 27 / 99. |
| Ofertas / tarifas académicas | 23 / 23, intactas. |
| Migraciones / ContentTypes | 32 / 32. |
| Cajas institucionales | 1, sin apertura real automática. |
| Jornadas / movimientos / arqueos reales | 0 / 0 / 0. |
| Integridad / infracciones de claves foráneas | `ok` / 0. |

Se conservan cuentas, flags, hashes de contraseñas, sesiones, habilitaciones,
expedientes y datos financieros previos. Los 29 archivos protegidos y `.env`
mantienen sus huellas. No se crearon usuarios, estudiantes, pagos o jornadas
ficticios en la base principal. El archivo SQLite cambia por su ampliación y la
asignación declarativa autorizada; no se reemplaza ni reinicializa.

Git permanece en `main`, con seis commits y `6fb27f6` como último. CSA-05.4 queda
modificada o sin rastrear para revisión, sin preparar archivos en el índice,
sin remotos ni push. Las migraciones son versionables. SQLite, `.env`, `.venv`,
fotografías, respaldos y evidencia temporal permanecen excluidos.

La auditoría revisó 263 archivos candidatos sin detectar la clave local, claves
privadas o archivos sensibles. `git diff --check` aprobó. Se comprobó por AST que
los métodos de prueba y cantidades de aserciones anteriores se conservan; solo
cambian las preparaciones de caja y expectativas de las capacidades añadidas.

## 10. Limitaciones operativas

- La operación real requiere personal de caja expresamente habilitado y una
  autoridad de Dirección distinta de quien cuenta. No se crean ni habilitan
  cuentas reales automáticamente. Dirección que haga un conteo necesitará otra
  autoridad autorizada para aprobar ese cierre.
- El arqueo detiene cobros hasta cerrar. Para seguir operando después de cerrar
  el mismo día, Dirección debe autorizar otra jornada, declarando su propio
  fondo inicial; no se reabre ni se arrastra efectivo automáticamente.
- Los importes anulados necesitan un procedimiento institucional posterior para
  su conciliación. No se implementan devoluciones, retiros, depósitos bancarios,
  pagos electrónicos, facturación fiscal ni cajas por empleado.
- Antes de cambiar a PostgreSQL o MariaDB deben probarse restricciones,
  aislamiento, bloqueos combinados con correcciones y administración de cuentas,
  deadlocks y reintentos. La concurrencia de esta etapa se comprueba en SQLite.
- No se modifican WordPress, hosting, tarifas históricas o configuración de
  producción. Las decisiones previas de ingresos tardíos y vencimientos siguen
  pendientes. No se continúa a otra etapa antes de revisión.

Para revisar localmente, iniciar el servidor habitual y acceder a **Caja** con
una cuenta autorizada. Revisar estado y reportes sin introducir efectivo,
aperturas o movimientos ficticios en SQLite real; las pruebas aisladas ya
recorrieron esos flujos. Se detiene la etapa para revisión.
