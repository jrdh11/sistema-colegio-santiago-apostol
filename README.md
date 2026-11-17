# Sistema Integral de Gestión Escolar del Colegio Santiago Apóstol

Proyecto CSA: plataforma Django destinada a evolucionar hacia la gestión integral
del colegio. Actualmente incluye el modelo personalizado `usuarios.Usuario`,
autenticación institucional, dashboard responsivo, grupos, permisos, Django Admin
y el catálogo académico y tarifario 2027. El primer módulo funcional permite
inscripciones formales, consulta de expedientes, correcciones autorizadas y cobros de
inscripción y mensualidades en efectivo, con formalización, autorizaciones,
auditoría, comprobantes internos y anulaciones mediante reversiones autorizadas.
La caja institucional única incorpora apertura, arqueo, cierre de Dirección y
reportes. El seguimiento documental conserva requisitos versionados y recepción
física auditada. No se registran devoluciones físicas de efectivo.

## Tecnologías

- Python 3.12.10.
- Django 5.2.18.
- SQLite para desarrollo local.
- `python-dotenv` para configuración mediante variables de entorno.
- Bootstrap 5.3.8, servido desde archivos locales, y CSS/JavaScript propios.
- Pillow 12.3.0 para validar y reconstruir fotografías privadas.
- Windows 11, PowerShell y Git.

Las versiones instaladas están fijadas en `requirements.txt`, incluyendo las
dependencias de Django y los datos de zonas horarias necesarios en Windows.

## Estructura actual

```text
apps/
  academico/            Catálogos, oferta por ciclo y tarifas versionadas
  core/                 Dashboard, catálogo de módulos y controles de acceso
  correcciones/         Solicitudes, autorizaciones, auditoría y avisos internos
  documentacion/        Catálogo, requisitos versionados y recepción física auditada
  estudiantes/          Expedientes reutilizables, encargados y fotografías privadas
  inscripciones/        Inscripciones, formularios, listados y fichas de consulta
  pagos/                Cobros, autorizaciones, reversiones y caja única compartida
  usuarios/             Usuario, autenticación, cuentas institucionales y admin técnico
config/                  Configuración, URLs, WSGI, ASGI y pruebas del entorno
docs/                    Reportes de las etapas CSA
media/                   Fotografías y documentos privados; excluidos de Git
static/                  Archivos estáticos del proyecto
templates/               Plantillas del proyecto
.env                     Configuración local privada; excluida de Git
.env.example             Variables ilustrativas para nuevas instalaciones
.gitignore               Exclusiones del control de versiones
db.sqlite3               Base local; excluida de Git
manage.py                Comandos administrativos de Django
requirements.txt         Dependencias con versiones fijadas
```

Git no registra directorios vacíos. `static/`, `templates/` y `media/` pueden estar
ausentes en una copia obtenida desde Git hasta que se necesiten.

## Preparación del entorno en Windows

Desde PowerShell, situarse en el directorio del proyecto. Para una instalación
nueva, crear el entorno virtual si todavía no existe:

```powershell
Set-Location "C:\Users\Precision\Documents\sistema-colegio-santiago-apostol"
if (-not (Test-Path -LiteralPath .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Los comandos usan directamente el intérprete del entorno virtual y no requieren
activarlo ni cambiar la política de ejecución de PowerShell.

## Variables de entorno

Si `.env` ya existe, conservarlo. Para una instalación nueva:

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

Reemplazar el marcador de la clave con este comando. Genera una clave aleatoria,
la escribe en `.env` sin mostrarla y conserva una clave existente si el marcador
ya no está presente:

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; import secrets; p = Path('.env'); text = p.read_text(encoding='utf-8'); marker = 'REEMPLAZAR_CON_UNA_CLAVE_GENERADA_LOCALMENTE'; p.write_text(text.replace(marker, secrets.token_urlsafe(64)), encoding='utf-8') if marker in text else None"
```

| Variable | Uso |
| --- | --- |
| `DJANGO_SECRET_KEY` | Clave privada propia; obligatoria. El marcador de `.env.example` se rechaza. |
| `DJANGO_DEBUG` | `True` para desarrollo local. Admite `true/false`, `1/0`, `yes/no` y `on/off`, sin distinguir mayúsculas. Si falta, usa `False`; un valor inválido produce un error claro. |
| `DJANGO_ALLOWED_HOSTS` | Hosts separados por comas, sin esquema ni puerto. El ejemplo usa `localhost,127.0.0.1,[::1]`. Si falta, usa esos hosts locales. |

`config/settings.py` carga exclusivamente el `.env` situado en la raíz del
proyecto. Las variables definidas en el sistema tienen prioridad sobre el archivo.
No compartir `.env` ni guardar claves reales en documentación, código o commits.
Cambiar `DJANGO_SECRET_KEY` puede invalidar sesiones y firmas previas; las cuentas
y sus contraseñas se conservan.

La configuración regional es español, `America/Guatemala` y `USE_TZ=True`.

## Migraciones y ejecución local

En una instalación nueva o cuando existan migraciones pendientes:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
.\.venv\Scripts\python.exe manage.py configurar_oferta_2027 --dry-run
.\.venv\Scripts\python.exe manage.py configurar_oferta_2027
```

La base existente del proyecto contiene 33 migraciones, los catálogos de 2027
y un superusuario creado manualmente. No debe eliminarse ni recrearse.
La base no viaja en Git; una copia nueva comienza con su propia SQLite.

Iniciar el servidor:

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Abrir `http://127.0.0.1:8000/login/` e iniciar sesión con la cuenta existente.
El panel privado está en `/dashboard/`; cerrar sesión utiliza un formulario POST
protegido por CSRF. Django Admin permanece disponible en `/admin/`.
Detener el servidor con `Ctrl+C`.

Solo en una instalación nueva que aún no tenga un administrador, crearlo
manualmente con `manage.py createsuperuser`, utilizando el intérprete del entorno
virtual. La contraseña se introduce de forma interactiva y no se versiona.

## Verificaciones y desarrollo

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

Las pruebas usan una base aislada y configuración ficticia; no crean usuarios en
`db.sqlite3`. Después de un cambio deliberado en modelos, generar y revisar las
migraciones con `manage.py makemigrations`, y aplicar únicamente las revisadas.
Los archivos Python de `apps/*/migrations/` deben versionarse.

La suite conserva las 307 pruebas anteriores y añade cuatro escenarios de
diploma por procedencia y entrega posterior: 311 pruebas en total. El año escolar del panel está fijado en
2027 mediante `apps/core/constants.py`. El catálogo de módulos y los controles
para sus futuras vistas se encuentran en `apps/core/modules.py` y
`apps/core/permissions.py`; únicamente Inscripciones está habilitado, con acceso
según los permisos del usuario.

## Roles institucionales

`apps/core/role_catalog.py` declara los 21 permisos, sus autoridades y la matriz
de Dirección, Coordinación Académica, Secretaría y Docente. Los permisos se
asocian al ContentType existente de `usuarios.Usuario`; no hay migraciones nuevas.

Para consultar y aplicar la configuración:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
```

El comando es idempotente y transaccional. Sincroniza únicamente los permisos de
este catálogo en los cuatro grupos, preservando otros grupos y permisos ajenos.
No crea usuarios, no asigna grupos a cuentas ni cambia flags o contraseñas.
La matriz de estos grupos se mantiene en el catálogo; una edición manual de sus
permisos gestionados se reconciliará en la siguiente ejecución.

Dirección recibe 16 permisos, Coordinación 11, Secretaría 5 y Docente 0. Los
usuarios activos autenticados que ya cambiaron su contraseña temporal conservan
acceso al dashboard. Los permisos de
cobro y solicitudes financieras requieren asignación individual explícita al
personal de caja autorizado; no se conceden a los grupos por defecto.

Las futuras vistas deben usar `module_access_required` y, para cada operación,
`institutional_permission_required`. Las autorizaciones financieras requieren
pertenecer a Dirección y una asignación real del permiso específico, incluso
para un superusuario técnico. `can_authorize_correction` impide autoaprobar
correcciones. Los cobros de inscripción y mensualidades están implementados;
las anulaciones requieren autorización institucional y ejecución separadas.

La validación de delegación está en `apps/core/teacher_access.py`: Coordinación
o Dirección solo podrán habilitar consultas académicas permitidas a otro docente
activo cuando exista el módulo funcional. No habilita cobros, aprobaciones o
permisos administrativos. La interfaz y la asignación persistente quedan pendientes.

Usuarios y grupos en Django Admin están reservados al superusuario técnico.
Los grupos institucionales no conceden `is_staff` ni `is_superuser`.

## Control de versiones

La rama inicial es `main`. El commit `e924736` conserva el estado de CSA-01;
`84d62b7` conserva el login y dashboard de CSA-02.1; `8e6566e` conserva roles,
identidad visual y login flotante del estado estable de CSA-02. `d3ea723` conserva
el catálogo académico y tarifas de CSA-03.1. `85ce363` conserva el código estable
acumulado de CSA-04 y CSA-05.1. `6fb27f6` conserva mensualidades y anulaciones de
CSA-05.2 y CSA-05.3. `812dc6c` conserva el control, arqueo y cierre de caja de
CSA-05.4. El cierre de CSA-06 consolida CSA-06.1, CSA-06.1.1 y CSA-06.1.2 en el
commit local `CSA-06: control documental fisico y requisitos 2027`.
Revisar los archivos antes de cualquier incorporación:

```powershell
git status --short --untracked-files=all
git ls-files --others --exclude-standard
git check-ignore -v .env db.sqlite3 .venv media
```

Se versionan el código, las migraciones, `requirements.txt`, `.env.example`,
`.gitignore` y la documentación. Se excluyen los secretos, entornos virtuales,
bases locales, copias de seguridad, cachés y archivos privados de `media/`.
El repositorio no tiene remotos y no se ha realizado push.

Reportes: [CSA-01.6](docs/CSA-01.6-configuracion-inicial.md),
[CSA-01.7](docs/CSA-01.7-configuracion-segura-versiones.md) y
[CSA-02.1](docs/CSA-02.1-login-dashboard.md).

Política institucional: [CSA-02.2](docs/CSA-02.2-roles-permisos.md).

## Catálogo académico y tarifas 2027

`apps/academico/catalogo_2027.py` declara los datos oficiales. El comando
`configurar_oferta_2027 --dry-run` consulta el plan sin escribir. La ejecución
real es atómica e idempotente; cualquier diferencia existente bloquea la carga
sin reemplazar tarifas, reactivar ofertas o alterar usuarios y grupos.

El ciclo tiene 23 ofertas disponibles y 23 tarifas GTQ de inscripción y
mensualidad. Diseño Gráfico y Mecánica Automotriz se conservan como carreras
autorizadas, sin ofertas ni tarifas 2027. La selección futura debe consultar
`OfertaAcademica.objects.disponibles()` y exigir una `tarifa_vigente` antes de
crear obligaciones. Los meses de mensualidad son enero a octubre.

Las tarifas tienen revisiones históricas e importes inmutables. Los futuros pagos
deberán copiar los valores aplicables; referenciar una tarifa no sustituye esa
copia. Los expedientes históricos conservan una copia de los importes de su tarifa.
Los cobros de inscripción utilizan la obligación histórica copiada en la ficha.
Las obligaciones mensuales también conservan el importe histórico de la inscripción.

La administración académica está reservada al superusuario técnico; las tarifas
son de consulta y el borrado académico está bloqueado. Las escrituras deben usar
modelos validados y servicios, evitando `bulk_create`, `bulk_update`, `update`
y modificaciones directas a tablas intermedias que omitan las validaciones.

Antes de aplicar migraciones a SQLite, crear un respaldo consistente con
`sqlite3.Connection.backup()` y verificar su integridad. `backups/` está excluido
de Git. Detalles y resultados: [CSA-03.1](docs/CSA-03.1-catalogo-academico-tarifario.md).

## Expedientes e inscripciones 2027

Entrar en Inscripciones desde el dashboard o visitar `/inscripciones/`.
`usuarios.consultar_inscripciones` permite listar, buscar y consultar fichas;
`usuarios.registrar_preinscripciones` permite abrir y enviar el formulario de
`/inscripciones/nueva/`. Reutilizar un expediente requiere ambos permisos.
Se conservan esos permisos y Docente no recibe acceso por defecto.
El nombre técnico del permiso se conserva por compatibilidad. El colegio no
registra nuevas preinscripciones: la inscripción exige el pago íntegro de su cuota;
las mensualidades son independientes y opcionales durante el registro.
Los estados `PREINSCRITO` anteriores permanecen consultables, sin contarse como
inscripciones vigentes ni convertirse automáticamente.

El formulario selecciona nivel, carrera cuando corresponde y grado. La jornada
se determina automáticamente desde la oferta disponible; si existen varias
jornadas válidas, se solicita elegir una. Ambos importes proceden de SQL.
Sin JavaScript, la selección de oferta completa mantiene
el registro funcional. El servidor determina estado, usuario, fecha y tarifa.
El registro es transaccional, exige encargado principal y protege frente a
reenvíos mediante un token de sesión y restricciones únicas.

Para estudiantes que regresan, usar **Buscar expediente** antes de crear uno
nuevo. Las coincidencias de nombres y fecha de nacimiento generan una advertencia;
no identifican ni fusionan personas automáticamente. El código personal, cuando
se proporciona, debe ser único. Las modificaciones requieren una solicitud y
autorización auditadas; no hay edición libre ni cambios de estado de inscripción.

Las fotografías admiten JPEG/PNG de hasta 5 MiB, 6000 px por dimensión y
16 megapíxeles. Se reconstruyen, reducen hasta 1600 px y almacenan con nombres
aleatorios sin metadatos. Se sirven únicamente mediante una vista autenticada
con permiso de consulta; `media/` no tiene una ruta pública, incluso en desarrollo.
El despliegue futuro debe mantener los archivos fuera del acceso directo del
servidor web y aplicar límites y privacidad equivalentes en sus logs.

No se crean estudiantes ni encargados automáticamente. Las pruebas y la revisión
visual usan datos aislados. Las tarifas informativas no representan un pago,
un saldo ni una inscripción formalizada.

Reporte: [CSA-04.1](docs/CSA-04.1-expedientes-preinscripciones.md).

## Administración institucional de usuarios

Dirección y Coordinación Académica acceden a **Administración de usuarios** desde
el menú o `/usuarios/`, con los permisos correspondientes. Dirección puede crear
y administrar Coordinación, Secretaría y Docente; Coordinación solamente Docente.
No se crean cuentas de Dirección, técnicas o administrativas desde esa sección.
Las cuentas propias, técnicas, con varios grupos, grupos adicionales o permisos
directos quedan fuera del alcance ordinario y requieren revisión del administrador
técnico. No se modifican grupos ni permisos de un usuario existente desde el portal.

La creación y el restablecimiento generan una credencial temporal segura. Se
muestra únicamente en la respuesta inmediata, sin enviarla ni guardarla en
sesión. La persona titular debe cambiarla en `/cambiar-contrasena/` al iniciar
sesión; el servidor bloquea el acceso a módulos hasta completar el cambio.
Un restablecimiento invalida las sesiones anteriores mediante el mecanismo
nativo de Django. El superusuario existente conserva su contraseña y acceso.

El administrador técnico crea manualmente la primera cuenta de Dirección desde
Django Admin: cuenta ordinaria, únicamente grupo Dirección, sin `is_staff`,
sin `is_superuser` y con **debe cambiar la contraseña** marcado. No se crea
automáticamente ninguna cuenta institucional.

Configuración idempotente de los permisos de cuentas:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
```

Reporte y procedimiento completo:
[CSA-04.1.1](docs/CSA-04.1.1-ajustes-formulario-usuarios.md).

## Correcciones y notificaciones internas

Desde una ficha, **Solicitar corrección** requiere consulta y el permiso
`usuarios.solicitar_correcciones_inscripcion`. La bandeja está en `/correcciones/`;
las autoridades necesitan consulta, el permiso de autorización y pertenencia
real a Dirección o Coordinación Académica. El administrador técnico no recibe
autoridad institucional automáticamente y nadie puede aprobar su propia solicitud.

Dirección puede resolver cambios personales y académicos. Coordinación puede
resolverlos cuando no cambian los importes aplicables. Una nueva oferta que cambie
inscripción o mensualidad exige Dirección; nunca modifica las tarifas del catálogo
ni registra dinero. Una inscripción con pagos confirmados no admite cambiar
su oferta por este flujo. El estado de inscripción se conserva. Los datos del encargado
compartido con otro estudiante no pueden corregirse en esta etapa.

Cada aprobación valida los valores originales, aplica solamente campos permitidos
y conserva evidencia y responsable en una transacción. Los cambios obsoletos no se
aplican. Existe como máximo una solicitud pendiente por inscripción; su historial
se consulta desde la ficha. Rechazar exige un motivo. No hay edición directa de
IDs, importes, estados, fechas de registro ni registros de auditoría.

Las notificaciones de `/correcciones/notificaciones/` se consultan únicamente por
su destinatario. Se generan después de confirmar la operación, con mensajes sin
datos personales y una clave que evita duplicados. Un fallo de entrega conserva
la operación principal y admite reintento técnico idempotente; todavía no existe
una cola ni reintento automático. No se envían correos, SMS ni WhatsApp.

Reporte: [CSA-04.2](docs/CSA-04.2-correcciones-notificaciones.md).

## Cobros de inscripción en efectivo

Dirección habilita expresamente una cuenta ordinaria de Secretaría desde su
detalle en **Administración de usuarios**. Esa acción concede únicamente
`usuarios.consultar_pagos` y `usuarios.registrar_cobro_inscripcion`, y conserva
autoridad, fecha y decisión en `usuarios.HabilitacionCaja`. También permite
revocar la caja. No habilita otros cobros, anulaciones, permisos técnicos ni flags.
Las cuentas con permisos ajenos siguen protegidas de la administración ordinaria.

Cobrar exige usuario activo, contraseña obligatoria ya cambiada, habilitación
auditada vigente y permiso real. Ser superusuario o pertenecer a Secretaría no
sustituye esa habilitación. No se habilitan cuentas reales automáticamente.

**Inscribir y registrar pago** exige autorización, confirmación expresa de recepción
del efectivo y pago íntegro de la cuota de inscripción calculada por el servidor.
Las mensualidades pueden quedar pendientes. El cobro formaliza la inscripción en
la misma transacción. Una falla revierte
el registro compuesto y compensa solamente su fotografía nueva.

Desde una ficha autorizada, **Registrar abono** permite completar el saldo.
Costo histórico menos pagos confirmados determina el saldo actual; no se guarda
una columna de saldo. Los comprobantes preservan los importes del momento de
cada pago, aunque se reciban nuevos abonos. Son comprobantes internos de efectivo,
sin carácter de factura fiscal, con vista imprimible y acceso por permiso.

Los tokens evitan reenvíos duplicados. Una corrección académica pendiente impide
cobrar hasta resolverla; después del pago, cambiar oferta requiere un futuro
proceso financiero. Las correcciones personales autorizadas siguen disponibles.
La tarjeta general Pagos del dashboard continúa deshabilitada.

La auditoría de CSA-05.1 detectó 85 relaciones directas excesivas de una cuenta
ordinaria. Su retiro autorizado en CSA-05.1.2 conservó las 12 capacidades de su
grupo Dirección. CSA-05.2 verificó cero permisos individuales y mantiene las
25 relaciones grupo–permiso y los 97 objetos Permission existentes.

Reporte, respaldo y resultados: [CSA-05.1](docs/CSA-05.1-cobros-inscripcion.md).

## Mensualidades y autorizaciones

La primera formalización prepara diez obligaciones, enero a octubre, dentro de
la misma transacción del pago de inscripción. No registra efectivo mensual.
Una matrícula antigua formalizada puede prepararse mediante una acción POST
autorizada desde su ficha; consultar la ficha nunca crea registros.

Dirección habilita **Caja de mensualidades** de forma independiente en el detalle
de una cuenta ordinaria de Secretaría. Concede únicamente consulta de pagos,
cobro de mensualidad y solicitud de parcialidad. Revocar una caja conserva la
otra y su permiso compartido; no habilita anulaciones, flags ni aprobaciones.

Desde la ficha se consultan importe histórico, abonado y saldo por mes. Caja
puede recibir el saldo completo, incluso anticipadamente, con confirmación expresa
de efectivo. Para un monto inferior al saldo debe solicitar autorización indicando
importe y motivo. Dirección aprueba con una vigencia explícita o rechaza con
motivo. No puede resolver una solicitud propia y el superusuario técnico sin rol
no tiene autoridad institucional. Aprobar no recibe dinero.

La autorización sirve una vez, para el mismo cajero, mensualidad, importe y saldo
originales. Cada abono parcial posterior requiere otra autorización. Caducidad,
cambios de saldo y duplicados se comprueban dentro de la transacción del cobro.
Los comprobantes son internos, imprimibles y no constituyen facturas fiscales.
La bandeja está en `/pagos/parcialidades/`; los avisos privados se integran en
la navegación y en `/correcciones/notificaciones/`.

Sin fecha de vencimiento, una cuenta sin pagos permanece **Programada**. No se
declaran multas ni vencimientos automáticos. Los meses anteriores a un ingreso
tardío del mismo ciclo quedan sin habilitar para cobro hasta definir esa política;
no representan exoneración ni deuda exigible. Las cuentas no guardan saldos
actuales duplicados: se derivan de sus movimientos confirmados.

El módulo general Pagos sigue deshabilitado en el dashboard. Caja tiene acceso
propio en la navegación autorizada. No hay pagos en línea ni facturas fiscales.
Antes de cambiar el motor
de base de datos deberán revisarse bloqueos, aislamiento y reintentos concurrentes.

Reporte y verificaciones: [CSA-05.2](docs/CSA-05.2-mensualidades.md).

## Anulaciones autorizadas de pagos

Dirección puede permitir **Solicitar y ejecutar anulaciones autorizadas** al
guardar cada autorización de caja de Secretaría. La delegación se registra por
separado para inscripción y mensualidades, deshabilitada por defecto. Solo agrega
el permiso institucional de solicitud; nunca concede la aprobación, flags técnicos
o permisos arbitrarios. No se modifica la habilitación de cuentas reales al migrar.

Desde un historial, caja solicita anular un pago indicando el motivo. Dirección
resuelve en `/pagos/anulaciones/`, sin autoaprobar. La aprobación no anula el
movimiento: el solicitante ejecuta posteriormente, con sesión, habilitación y
autorización vigentes. La reversión toma exactamente el importe del pago original.
Se conserva el cobro y se añade un movimiento compensatorio inmutable, con
constancia interna imprimible. El comprobante original muestra **Anulado** y su
referencia de reversión. No se registra una devolución física de efectivo.

Los saldos excluyen los cobros revertidos; una mensualidad vuelve a disponer del
saldo correspondiente y las parcialidades obsoletas quedan invalidadas. Una
autorización parcial utilizada conserva su evidencia y nunca vuelve a habilitarse.

Si se revierte el último pago válido de inscripción y no quedan pagos mensuales
válidos, un servicio limitado devuelve la matrícula a Preinscrito. La reversión
conserva fecha y responsable de la formalización anterior; la fecha original de
preinscripción permanece intacta. Las obligaciones y sus historiales se conservan
en consulta, con nuevos cobros mensuales bloqueados hasta formalizar nuevamente.
Si quedan pagos mensuales válidos, esa última anulación se bloquea.

Las notificaciones se integran en la bandeja privada existente. Los tokens,
restricciones únicas y bloqueos transaccionales impiden ejecutar dos veces.
No se ofrecen reversiones parciales ni edición o eliminación de movimientos.
La regularización de casos con mensualidades vigentes exige un procedimiento
institucional futuro; las devoluciones físicas siguen pendientes.

Reporte, respaldo y resultados: [CSA-05.3](docs/CSA-05.3-anulaciones.md).

## Caja institucional única

**Caja** abre `/pagos/caja/`. El personal ordinario de Secretaría con habilitación
auditada vigente de inscripción o mensualidades puede abrir, contar y cerrar sin
aprobación de otra persona. Consulta sus movimientos y los totales compartidos
necesarios para el arqueo. Dirección supervisa, consulta todos los movimientos y
realiza arqueos sorpresivos sin recibir habilitación automática de cobro, apertura
o cierre. El superusuario técnico conserva consulta en Admin.

Antes de cobrar debe existir una jornada abierta de la fecha local actual. El
fondo inicial es efectivo existente declarado expresamente, sin arrastre del
día anterior. Cada pago nuevo y su entrada física se confirman atómicamente.
Sin caja abierta no se puede confirmar una inscripción nueva.

Iniciar el arqueo final mediante POST pasa la caja a **EN ARQUEO** y detiene
cobros antes del conteo humano. Cada corrección conserva una versión nueva. El
mismo cajero puede contar y confirmar el cierre definitivo revisando el último
arqueo. Diferencias e importes por conciliar exigen confirmación y justificación,
sin aprobación de Dirección. Cerrar fuera de fecha requiere motivo y conserva
la hora efectiva. Una segunda apertura del día requiere confirmación adicional,
motivo y su propio fondo inicial. Los cierres permanecen inmutables y distinguen
la aprobación histórica de Dirección de la confirmación autónoma actual.

El arqueo sorpresivo de Dirección reutiliza el control intermedio y su corte
verificable. No detiene cobros, cierra jornadas o cambia custodios; un corte
desactualizado exige otro recuento. Las diferencias quedan disponibles para
supervisión. Procedimiento vigente: [CSA-CAJA-02](docs/CSA-CAJA-02-apertura-cierre-autonomos.md).

El efectivo esperado es fondo inicial más entradas físicas. Una anulación
administrativa reduce los cobros académicos netos y queda pendiente de
conciliación; conserva el ingreso físico. No representa una salida de efectivo.
Una reversión posterior al cierre se muestra como incidencia de la jornada
original, conservando su reporte cerrado y su arqueo. El desglose por cajero
no atribuye automáticamente diferencias de la caja compartida a una persona.

Los reportes por fecha o intervalo son imprimibles. No hay retiros, depósitos,
devoluciones, movimientos libres ni cajas individuales. Una jornada abierta al
cambiar de fecha bloquea nuevos cobros hasta resolverla. No se abren jornadas
reales automáticamente ni se crean movimientos de ejemplo.

Reporte, respaldo y verificaciones: [CSA-05.4](docs/CSA-05.4-control-caja.md).

## Documentación estudiantil

La sección **Documentación** de cada ficha abre su lista de recepción física.
Dirección y Coordinación configuran tipos y requisitos desde **Requisitos
documentales**, en `/documentacion/requisitos/` y `/documentacion/catalogo/`.
Coordinación administra únicamente el ámbito Académico; Dirección también el
Administrativo. La migración deja el catálogo vacío; la configuración inicial
2027 autorizada se aplica expresamente con el comando siguiente:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027 --dry-run
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027
```

Configura seis tipos y diez reglas vigentes: cuatro documentos universales;
certificación de estudios excepto Prekinder; diploma en todos los niveles y grados
solo cuando `Inscripcion.estudia_en_colegio=False`. Para continuidad no se incluye
el diploma. Prekinder recibe cinco requisitos para nuevos y cuatro para continuidad;
los demás grados, seis y cinco respectivamente. Si no existe un nivel anterior
que permita presentar diploma, una autoridad puede registrar No aplica con motivo,
sin simular recepción. El catálogo sigue sujeto a revisión institucional.

Los requisitos obligatorios son necesarios para completar posteriormente el
expediente. No exigen entrega inmediata, no tienen una fecha límite inventada ni
bloquean inscripción formal ni cobros. La recepción posterior
conserva fecha, responsable e historial, sin cambiar la matrícula o sus finanzas.
No se solicita carga digital.

Para una base con las tres reglas anteriores del diploma, crear y verificar antes
un respaldo consistente de SQLite y ejecutar:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027 --actualizar-diploma --dry-run
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027 --actualizar-diploma
```

El procedimiento reconoce exclusivamente los tres alcances anteriores intactos,
crea tres versiones auditadas y conserva las otras nueve reglas. En la base
actualizada quedan quince registros históricos y diez vigentes. Repetirlo no
escribe ni duplica información. Configuraciones ajenas se informan como conflicto
antes de escribir. Las listas ya aplicadas y su historial permanecen intactos.

La simulación solo consulta; la carga es atómica e idempotente. Requiere una cuenta
ordinaria de Dirección autorizada como responsable de auditoría. Se selecciona
automáticamente solo si hay una elegible; con varias se indica `--actor-id`.
No crea cuentas ni cambia permisos. Si difiere una configuración existente,
se detiene sin sobrescribirla ni reactivar reglas retiradas. Las listas históricas
no se regeneran; las futuras reciben la configuración vigente mediante los
servicios existentes. Para revisiones posteriores se usa la interfaz de versiones.

Las reglas permiten ciclo, nivel, carrera, grado y condición Nuevo/Continuidad.
La continuidad se obtiene de la procedencia del mismo colegio registrada en la
inscripción. Los ámbitos académicos se validan en el servidor y se rechazan
reglas superpuestas del mismo documento. Cada cambio de regla crea una versión
con motivo y conserva la anterior. Los cambios de tipos también quedan auditados.

El registro de inscripción genera la lista dentro de su transacción, sin marcar
documentos recibidos. Las inscripciones anteriores o listas inicialmente vacías
se preparan mediante POST autorizado. Consultar nunca genera registros. Una
lista sin requisitos aplicables muestra **Requisitos pendientes de configuración**.
Las listas ya preparadas conservan nombres, obligatoriedad y versiones aplicadas;
los cambios del catálogo no las reescriben. Si cambia su contexto académico,
se señala la necesidad de revisión, sin recalcular ni declarar completa la lista.

Secretaría consulta, registra recepción u observaciones y agrega notas auditadas.
Corregir estados confirmados, volver a Pendiente o establecer No aplica requiere
Dirección o Coordinación, motivo y confirmación. Los cambios se confirman con su
historial en una sola transacción; se comprueba la versión revisada para evitar
sobrescribir cambios recientes. Fecha y responsable proceden del servidor.

Se reutiliza `usuarios.consultar_inscripciones` con rol institucional real. Los
dos permisos nuevos son `usuarios.configurar_requisitos_documentales` y
`usuarios.registrar_documentacion`, concedidos mediante la matriz declarativa,
sin permisos individuales. El administrador técnico conserva consulta en Admin,
sin autoridad institucional automática en las pantallas documentales.

La documentación es independiente de matrícula y dinero: no formaliza, modifica
tarifas, bloquea pagos o cambia caja. Recibido significa recepción física;
**no se adjuntan archivos digitales**. CSA-06.2 preparará su almacenamiento privado
y acceso autenticado; no existe una ruta pública de documentos.

Reportes y verificaciones: [CSA-06.1](docs/CSA-06.1-control-documental.md) y
[CSA-06.1.1](docs/CSA-06.1.1-configuracion-documental-2027.md).

## Reportes administrativos de inscripciones

Desde **Reportes de inscripciones**, Dirección, Coordinación y Secretaría con
`usuarios.consultar_inscripciones` consultan búsqueda, filtros académicos y estado
documental, resúmenes y distribuciones. Se selecciona 2027 inicialmente; se puede
consultar otro ciclo o todos. Cada fila corresponde a una matrícula; los totales
cuentan estudiantes distintos y no se multiplican por pagos o documentos.

La exportación Excel y la vista imprimible incluyen todo el listado filtrado,
independientemente de la página consultada. El Excel conserva los textos como
literales, sin fórmulas o enlaces ejecutables. Requiere `openpyxl==3.1.5` y su
dependencia `et_xmlfile==2.0.0`, incluidas en `requirements.txt`. La impresión
reutiliza el logotipo y encabezado institucional, con páginas tamaño carta horizontal.

No se exportan datos de encargados, fotografías, domicilios ni detalles financieros.
Una matrícula marcada Inscrito sin pago de inscripción confirmado vigente se señala
**Revisar matrícula**, sin modificar su estado ni contarla como formalizada.
Los requisitos sin configurar o con contexto pendiente de revisión no se consideran
documentación completa. No se crean permisos nuevos ni se modifican datos al consultar.

Validación y límites: [CSA-REP-01](docs/CSA-REP-01-reportes-inscripciones.md).

## Habilitación de cajeros y entrega de custodia

Dirección crea la cuenta ordinaria con rol Secretaría desde Administración de
usuarios. En **Ver cuenta** encuentra **Puede cobrar inscripciones** y **Puede cobrar
mensualidades**, cada una con su estado, confirmación y acción independiente de
habilitar, guardar o revocar. Crear una cuenta no concede cobros. La persona debe
cambiar su contraseña inicial antes de operar; los cobros también requieren caja
abierta de la fecha actual. Las anulaciones siguen siendo una autorización aparte.

Desde CSA-CAJA-01, una nueva entrega reserva caja **cinco minutos** por defecto.
El ajuste Django `CSA_CAJA_ENTREGA_MINUTOS`, si está definido explícitamente, conserva
prioridad y debe ser entero entre 1 y 60. No se modifican reservas ya creadas ni
se cambia `.env`. El estado y detalle de entrega muestran su hora de vencimiento.
Desde CSA-CAJA-01.1, esa reserva no bloquea los cobros de ningún cajero autorizado.
El arqueo y cierre esperan a resolverla. No se necesita ser custodio ni recibir
una entrega para cubrir temporalmente a otro cajero.

Los ingresos posteriores al corte se muestran aparte. Si permanecieron físicamente
separados, el emisor los cuenta por denominaciones y propone su conciliación; el
receptor confirma desde su sesión la versión vigente y el total recibido. Un nuevo
cobro obliga a revisar otra propuesta. Si el efectivo se mezcló o no coincide,
se cancela la entrega y se inicia otro corte y recuento completo, sin detener
los cobros. El corte original y las propuestas anteriores permanecen auditados.
La caducidad conserva al custodio anterior y no genera movimientos.

Verificación y procedimiento: [CSA-CAJA-01](docs/CSA-CAJA-01-ajuste-operativo.md).
Continuidad y conciliación: [CSA-CAJA-01.1](docs/CSA-CAJA-01.1-relevo-cajeros.md).

## Reportes financieros institucionales

Dirección consulta recaudación, saldos de inscripción y mensualidades, cajeros y
anulaciones desde **Reportes financieros**, con filtros combinados, Excel e
impresión. La ficha autorizada ofrece **Estado de cuenta** del ciclo. Secretaría
consulta sus cobros y el estado individual dentro de sus tipos habilitados;
una autorización para cobrar no concede acceso a los reportes globales.

Las fechas seleccionan cobros por recepción original y el neto refleja las
reversiones vigentes al consultar. Los saldos siempre usan el historial completo.
Entradas físicas, recaudación académica y pendientes de conciliación se mantienen
separados; una anulación no simula una salida de efectivo. Consultar no crea
obligaciones, movimientos ni cambios de matrícula.

Criterios y límites: [CSA-REP-02](docs/CSA-REP-02-reportes-financieros.md).

## Dashboard institucional

El panel existente permite elegir un ciclo y consultar matrícula, documentación
y distribución académica. Dirección dispone de recaudación y saldos autorizados;
Secretaría ve únicamente su recaudación de los tipos habilitados. Coordinación
no recibe cifras financieras y Docente conserva su panel anterior.

Caja General muestra su jornada real, independiente del ciclo elegido. Las
consultas no generan obligaciones ni operaciones; los indicadores usan
agregaciones de lectura y las definiciones de los reportes existentes.

Alcance y verificación: [CSA-DASH-01](docs/CSA-DASH-01-dashboard-institucional.md).
