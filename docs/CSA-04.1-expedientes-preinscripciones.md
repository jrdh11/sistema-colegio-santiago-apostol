# CSA-04.1 — Expedientes estudiantiles y preinscripciones 2027

Fecha de cierre: 14 de octubre de 2026, America/Guatemala.
Trabajo realizado entre el 13 y el 14 de octubre.

Resultado: primer módulo funcional de Inscripciones, con expedientes
reutilizables, preinscripción transaccional, consulta paginada y fotografías
privadas. Las 247 pruebas aprobaron. Los cambios de CSA-04.1 quedan pendientes
de revisión, sin commit de esta etapa.

## 1. Verificación previa y alcance

Se confirmó exclusivamente el directorio:
`C:\Users\Precision\Documents\sistema-colegio-santiago-apostol`, rama `main`.

Antes de modificar modelos, `check` no detectó problemas,
`makemigrations --check --dry-run` no detectó cambios y las 136 pruebas anteriores
aprobaron. La simulación del catálogo 2027 no encontró diferencias ni inserciones
pendientes. No se detectaron cambios ajenos al estado aprobado de CSA-03.1.

Se auditaron los archivos versionables y los preparados para el commit, sin
incluir secretos, SQLite, entornos ni archivos privados. Se creó únicamente el
commit autorizado del estado anterior:

```text
d3ea723d1b58c8923063e9f3d90cabc6408a196f
CSA-03.1: catalogo academico y tarifas 2027
```

La preparación del commit no modificó SQLite. No se ejecutaron `flush`, cambios
de contraseñas, creación de usuarios reales, cobros, push ni operaciones sobre
WordPress o hosting.

## 2. Modelos y relaciones

| Modelo | Responsabilidad y relaciones |
| --- | --- |
| `estudiantes.Estudiante` | Identidad permanente, nombres, nacimiento, sexo, código personal opcional, fotografía opcional, teléfono propio y dirección. UUID único generado por el servidor; se presenta como `CSA-` seguido del UUID hexadecimal. Fechas automáticas de creación y actualización. |
| `estudiantes.Encargado` | Nombres, apellidos, teléfono obligatorio, teléfono alternativo opcional y fecha de creación. No crea una cuenta de usuario. |
| `estudiantes.EstudianteEncargado` | Relación de varios contactos por estudiante, parentesco, especificación de Otro y condición de principal. Relación estudiante–encargado única y máximo un principal por estudiante mediante restricción SQL. |
| `inscripciones.Inscripcion` | Estudiante, ciclo, oferta, tarifa, usuario registrador, fecha automática, estado, procedencia y observaciones. Conserva copia de inscripción, mensualidad y moneda al registrar. |

Las relaciones históricas usan `PROTECT`. Una restricción parcial impide más de
una inscripción vigente por estudiante y ciclo. Otra hace único el token de
registro. Las restricciones SQL también controlan estados, moneda GTQ, importes
no negativos, sexo, parentesco y coherencia del teléfono propio.

El nacimiento se valida frente a la fecha local. La edad se calcula al consultar,
sin columna permanente. Los nombres normalizan espacios y conservan mayúsculas
y minúsculas. El código personal se normaliza y, cuando existe, es único;
los valores ausentes se guardan como `NULL`.

El servicio exige un encargado principal antes de crear la inscripción y guarda
las cuatro entidades en una transacción atómica. Los registros persistidos son
de solo lectura en esta etapa; los modelos rechazan cambios de identidad y las
inscripciones rechazan cambios manuales y eliminación ordinaria. Las escrituras
futuras deben usar servicios validados, sin omitir validaciones mediante SQL
directo o escrituras masivas.

## 3. Archivos creados y modificados

Creados:

| Archivos | Propósito |
| --- | --- |
| `apps/estudiantes/__init__.py`, `apps.py`, `models.py`, `admin.py`, `tests.py` | Aplicación de expedientes, contactos, administración técnica de consulta y 20 pruebas. |
| `apps/estudiantes/fotografias.py`, `storage.py`, `uploads.py` | Validación real, reconstrucción y almacenamiento privado, con límites de carga. |
| `apps/estudiantes/logging.py`, `views.py`, `urls.py` | Redacción de URLs privadas y entrega autenticada de fotografías. |
| `apps/estudiantes/migrations/__init__.py`, `0001_initial.py` | Migración inicial de tres modelos. |
| `apps/inscripciones/__init__.py`, `apps.py`, `constants.py`, `models.py` | Dominio de preinscripciones y campos explícitos del registro. |
| `apps/inscripciones/forms.py`, `services.py`, `views.py`, `urls.py`, `admin.py` | Formulario, registro atómico, listados, búsquedas, ficha y administración de consulta. |
| `apps/inscripciones/tests.py`, `test_http.py`, `test_seguridad.py` | 28 pruebas de modelos/servicios, 19 HTTP y 44 de seguridad. |
| `apps/inscripciones/migrations/__init__.py`, `0001_initial.py` | Migración inicial de Inscripcion. |
| `apps/core/context.py` | Navegación compartida que refleja permisos del servidor. |
| `templates/inscripciones/base.html`, `listado.html`, `nueva.html`, `ficha.html`, `buscar_estudiantes.html` | Pantallas institucionales del módulo. |
| `templates/inscripciones/includes/campo.html`, `paginacion.html` | Campos accesibles y paginación reutilizables. |
| `static/inscripciones/css/inscripciones.css`, `js/preinscripcion.js` | Componentes visuales, selectores dependientes y mejoras progresivas. |
| `docs/CSA-04.1-expedientes-preinscripciones.md` | Este reporte. |

Modificados:

| Archivo | Cambio |
| --- | --- |
| `config/settings.py` | Registro de las dos aplicaciones, almacenamiento privado, límites de cargas y filtrado de logs. Se conservan entorno, SQLite, autenticación y zona horaria. |
| `config/urls.py` | Inclusión de rutas con namespaces. |
| `apps/core/modules.py` | Habilitación exclusiva de Inscripciones con su ruta y permiso reales. |
| `apps/core/views.py` | Uso del contexto de navegación compartido. |
| `templates/base.html`, `dashboard_base.html` | Bloques de CSS/JS por módulo, título superior y selección correcta del menú. |
| `apps/core/tests.py`, `test_roles.py`, `apps/academico/test_admin.py`, `apps/usuarios/test_autenticacion.py` | Actualización de expectativas que antes exigían todos los módulos deshabilitados. Se conservan los casos anteriores. |
| `requirements.txt` | Incorporación de `Pillow==12.3.0`, sin actualizar Django ni dependencias existentes. |
| `README.md` | Estructura, rutas, permisos, fotografías y estado de Git actualizados. |

`.gitignore` ya excluye `backups/`, `media/`, SQLite, `.env`, `.venv` y `tmp/`;
no necesitó cambios. El respaldo y la evidencia visual son locales y privados,
excluidos del versionado.

## 4. Migraciones aplicadas

```text
estudiantes.0001_initial
inscripciones.0001_initial
```

Se revisaron `migrate --plan` y ambos `sqlmigrate`: solamente crean cuatro tablas
nuevas, índices, claves foráneas y restricciones. No alteran ni eliminan tablas
previas ni cargan datos personales.

Después de verificar el respaldo se ejecutó:

```powershell
.\.venv\Scripts\python.exe manage.py migrate inscripciones 0001 --noinput
```

Ambas migraciones aprobaron. El total pasa de 20 a 22; el plan final no contiene
operaciones pendientes. `post_migrate` creó cuatro ContentTypes y sus 16 permisos
nativos, sin asignarlos a cuentas o grupos. Los permisos institucionales de
CSA-02.2 y sus asignaciones permanecen intactos.

## 5. Rutas disponibles

| Ruta | Método | Namespace | Permiso |
| --- | --- | --- | --- |
| `/inscripciones/` | GET | `inscripciones:listado` | `usuarios.consultar_inscripciones` |
| `/inscripciones/nueva/` | GET, POST | `inscripciones:nueva` | `usuarios.registrar_preinscripciones` |
| `/inscripciones/expedientes/buscar/` | GET | `inscripciones:buscar_estudiantes` | `usuarios.consultar_inscripciones` |
| `/inscripciones/<id>/` | GET | `inscripciones:ficha` | `usuarios.consultar_inscripciones` |
| `/estudiantes/<uuid>/foto/` | GET | `estudiantes:foto` | `usuarios.consultar_inscripciones` |

Reutilizar un expediente en el formulario exige consulta y registro. Las rutas
de login, dashboard, logout y Django Admin se mantienen. No hay rutas de edición,
eliminación, formalización, anulación ni pagos.

## 6. Formulario y consultas

El formulario se organiza en cinco secciones: estudiante, selección académica,
procedencia, encargado principal e información de inscripción.

Los selectores dependientes obtienen las ofertas disponibles y sus tarifas de
SQL. Los datos JSON se incluyen exclusivamente en la página protegida, sin un
endpoint público adicional. No hay grados, carreras o precios inventados en
HTML/JavaScript. Sin JavaScript permanece disponible una selección completa de
oferta con sus importes informativos.

Usuario registrador, fecha, ciclo asociado a la oferta, estado y precios se
determinan en el servidor. Los importes visibles son informativos y de solo
lectura. Los POST que intenten introducir campos administrativos se rechazan.
El único estado inicial admitido es `PREINSCRITO`.

Los errores conservan campos escritos y muestran mensajes en español asociados
a sus controles. Por seguridad del navegador, una fotografía debe seleccionarse
nuevamente cuando el formulario vuelve con errores.

Las coincidencias de nombres, apellidos y nacimiento generan una advertencia,
sin fusionar registros. Un usuario con consulta puede buscar y reutilizar el
expediente; crear otro exige confirmación explícita y código personal único.
La reutilización conserva datos personales y contactos existentes.

El listado pagina 25 registros, aplica búsquedas por nombres, apellidos, código
o expediente y filtros por ciclo, jornada, nivel, carrera, grado y estado.
`Ver inscritos` incluye preinscritos e inscritos con estados diferenciados.
El listado evita teléfonos y direcciones; `select_related` y `prefetch_related`
evitan consultas adicionales por cada fila.

La ficha separa identidad, datos personales, contacto, información académica,
procedencia, importes históricos y observaciones. Pagos, Documentación, Historial
y Correcciones permanecen como secciones inactivas, sin enlaces inexistentes ni
saldos simulados.

## 7. Validaciones e integridad

- Fechas futuras, teléfonos distintos de ocho dígitos y parentesco Otro sin
  especificación se rechazan en el servidor.
- Un nuevo registro exige dirección, sexo y encargado principal.
- Prekinder admite procedencia vacía. En otros grados se exige establecimiento
  y un único tipo, Público o Privado. La opción del mismo colegio determina
  automáticamente Colegio Santiago Apóstol y Privado también en el servidor.
- Se comprueban oferta disponible, ciclo coherente y tarifa vigente. Diseño
  Gráfico y Mecánica Automotriz continúan sin ofertas seleccionables.
- Se conservan importes decimales GTQ aplicables al registrar; un cambio posterior
  de tarifa no modifica la ficha histórica.
- Cada formulario utiliza un token UUID emitido para la sesión y usuario, con
  vigencia de dos horas y máximo 16 tokens recientes. La restricción única y el
  servicio idempotente impiden repetir el mismo registro por reenvío.
- El botón se bloquea durante el envío; al guardar se aplica POST/Redirect/GET
  con confirmación. Un fallo revierte las cuatro entidades y retira la fotografía
  nueva si ya se había almacenado.
- Las restricciones de SQLite son la barrera final ante solicitudes concurrentes.
  Un bloqueo temporal produce un mensaje de reintento, sin exponer detalles SQL.

## 8. Seguridad y fotografías

Las comprobaciones de autenticación, usuario activo y permisos se ejecutan en
el servidor. Consulta no concede escritura y escritura no concede lectura.
Docente no obtiene acceso por defecto. No se asignaron grupos ni nuevos permisos
institucionales a usuarios reales.

CSRF, hashing, sesiones, logout POST y redirecciones seguras se conservan.
Las vistas privadas impiden almacenar sus respuestas en caché. UserAdmin,
GroupAdmin y la política de autoridad institucional de Dirección no cambian.

La administración de los cuatro modelos sensibles permite consulta únicamente
al superusuario técnico y bloquea alta, edición, borrado y acciones masivas,
incluso si otro usuario `is_staff` tiene permisos nativos. El superusuario no
puede formalizar ni anular fichas desde Admin.

Las fotografías tienen validación de contenido mediante Pillow:

- JPEG o PNG con extensión correspondiente al formato real.
- Máximo 5 MiB, 6000 píxeles por dimensión y 16 megapíxeles; un archivo por envío.
- Solicitud completa limitada a 7 MiB; el handler corta una carga excesiva antes
  de decodificarla.
- Reconstrucción hasta 1600 píxeles, sin EXIF, comentarios ni contenido anexado.
- Nombres y directorios generados por UUID; no se conserva el nombre original.
- Entrega mediante la ruta protegida de fotografía, con `nosniff`, `no-store`
  y un nombre genérico. El almacenamiento rechaza generar una URL pública.

No hay una ruta pública de `media/`, ni siquiera en desarrollo. Los logs de
acceso/error de Django redactan las rutas del módulo, consultas de búsqueda e
identificadores. El código no registra cuerpos del formulario ni datos personales.

En el despliegue futuro, el servidor web no deberá publicar directamente
`media/`; sus logs y límites de carga deberán preservar estas restricciones.
No se configuró ni se desplegó infraestructura de producción en esta etapa.

## 9. Dashboard e interfaz

Únicamente Inscripciones está habilitado, con ruta `inscripciones:listado` y
permiso de consulta. Usuarios autenticados, activos y autorizados pueden abrirlo;
los restantes módulos conservan su estado deshabilitado.

El módulo reutiliza azul medianoche `#101E3B`, amarillo vaticano `#F8D447` y
blanco. CSS y JS propios se cargan solamente en sus pantallas. El login flotante,
su plantilla, CSS compartido y recursos de Bootstrap no se modificaron.

## 10. Resultados de pruebas y revisión visual

Comandos finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe -m pip check
```

- `check`: ningún problema.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- `test`: **247 pruebas aprobadas en 33.072 segundos**.
- `pip check`: ninguna dependencia incompatible.
- `migrate --plan`: ninguna operación pendiente.
- Las simulaciones de oferta 2027 y roles no detectaron cambios pendientes.

Se conservan las 136 pruebas anteriores y se añadieron 111. La cobertura incluye
modelos, edad local, contactos, procedencia, 23 ofertas y tarifas, duplicados,
reutilización entre ciclos, tokens, transacciones, búsquedas, filtros, paginación,
ficha, CSRF, permisos separados, usuarios inactivos, Django Admin de consulta,
fotografías y redacción de logs.

Se probaron multipart reales: exactamente 7 MiB con fotografía de 5 MiB,
rechazo de 7 MiB más un byte antes del servicio, límite de fotografía, varios
archivos y archivos en campos no admitidos. Se corrigió y probó un caso de
manipulación del PK desde código que podía omitir validaciones de una inscripción
persistida; ahora se rechaza también ese intento.

Las pruebas usan SQLite aislada y archivos temporales. No crean estudiantes,
encargados o usuarios ficticios en la base del proyecto.

La revisión visual se ejecutó con Chrome headless sobre vistas y plantillas
reales, con base exclusivamente en memoria y fotografías ficticias temporales:

- Ocho pantallas/estados en 1440, 768, 390 y 320 px: 32 casos.
- Cuatro casos adicionales con texto al 200 % en 320 px.
- Los 36 casos terminaron sin desbordamiento horizontal.
- Menú móvil, las 23 ofertas, importes, edad y campos condicionales comprobados.
- Contraste de texto comprobado, controles de al menos 44 px y nueve pasos de
  teclado con foco visible; cero errores JavaScript o recursos de aplicación rotos.
- Selección completa visible con JavaScript deshabilitado.

Se corrigieron el ajuste de títulos de secciones con texto ampliado y el espacio
de filtros de escritorio durante la revisión. Las capturas se inspeccionaron en
escritorio y móvil. Evidencia local: `tmp/csa041-visual/results.json` y capturas
en ese directorio, excluido de Git. Perfiles de navegador, servidores y datos
efímeros quedaron cerrados o retirados.

WSGI y ASGI inicializaron correctamente. Un servidor local temporal respondió
200 en login, Admin login y los recursos del módulo; dashboard, Inscripciones,
formulario y fotografía anónimos redirigieron al login. Se detuvo el servidor.
Durante estas verificaciones los hashes de SQLite y `.env` permanecieron iguales.

## 11. Estado de la base y conservación de datos

| Comprobación | Resultado |
| --- | --- |
| Migraciones aplicadas | 22: las 20 previas y las dos iniciales nuevas. |
| Usuarios reales | 1, conservado; superusuario activo y con acceso técnico. |
| Grupos institucionales | 4; las 19 asignaciones de permisos de grupos se conservan. |
| Oferta y tarifas 2027 | 23 ofertas y 23 tarifas, intactas. |
| Estudiantes, encargados, relaciones e inscripciones | 0 registros en cada tabla nueva. |
| Integridad SQLite | `PRAGMA integrity_check`: `ok`. |
| Claves foráneas | `PRAGMA foreign_key_check`: sin infracciones. |

Se compararon hashes por fila de todas las tablas anteriores usando conexiones
de solo lectura. Todos los registros preexistentes conservan exactamente sus
valores, incluyendo cuenta, contraseña almacenada, sesión, grupos y catálogos.
Únicamente se añadieron los metadatos nativos de las nuevas aplicaciones y las
dos migraciones. El archivo SQLite cambia por la ampliación del esquema;
no se reemplazó ni se reinicializó.

`.env`, el modelo `usuarios.Usuario`, los controles de administración de usuarios
y grupos, las políticas institucionales y los modelos académicos se conservan.
No se solicitó ni se probó la contraseña real del superusuario.

## 12. Respaldo previo y estado de Git

Respaldo consistente generado mediante `sqlite3.Connection.backup()`, con origen
de solo lectura y destino nuevo, sin sobrescribir respaldos anteriores:

```text
backups/csa041-pre-migraciones-20261013-235544-a00217b0.sqlite3
Tamaño: 290816 bytes
SHA-256: 075e7e35602fed05bf8ab8ac496bf645a6bc7966301d13e53409ff312b541009
```

Se verificaron esquema y registros idénticos al origen, integridad `ok` y
ausencia de infracciones de claves foráneas. El hash del origen no cambió al
respaldar. La copia contiene datos privados y queda excluida por `/backups/`.

Git permanece en `main`, con cuatro commits y `d3ea723` como último commit.
No hay cambios preparados, remotos, push ni commit de CSA-04.1. Los archivos de
esta etapa quedan modificados o sin rastrear para revisión.

Se revisaron candidatos a versionar, secretos y exclusiones. `.env`, SQLite,
`.venv`, respaldo, fotos de `media/` y evidencia de `tmp/` no se versionan.
Las dos migraciones nuevas sí pueden versionarse junto al código y documentación.
La auditoría final revisó 118 archivos candidatos; no encontró la clave local,
claves privadas ni archivos sensibles entre ellos. `git diff --check` no encontró
errores de espacios; Git únicamente mostró avisos de conversión LF/CRLF de Windows.

## 13. Prueba manual y pendientes

```powershell
Set-Location "C:\Users\Precision\Documents\sistema-colegio-santiago-apostol"
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

1. Abrir `http://127.0.0.1:8000/login/` con la cuenta existente.
2. Abrir Inscripciones desde el dashboard: el listado inicial estará vacío.
3. Revisar Inscribir estudiante, seleccionar jornada/nivel/carrera/grado y
   comprobar los importes antes de guardar cualquier dato real.
4. Cuando se autorice un registro real, guardar y comprobar la ficha de solo
   lectura. Usar Buscar expediente para reutilizarlo cuando corresponda.
5. Revisar filtros, menú móvil y cierre de sesión; detener con `Ctrl+C`.

No introducir datos ficticios en la SQLite real para esta revisión. Las pruebas
automatizadas ya verifican el flujo completo en bases aisladas.

Pendientes: CSA-04.2 para solicitudes y aprobación de correcciones; formalización
exclusivamente cuando exista el flujo de pago confirmado; documentación,
historial y contactos adicionales en sus etapas correspondientes. No hay edición
libre, cobros, mensualidades, comprobantes ni pagos en línea.

El registro está limitado al ciclo 2027 disponible. El esquema y los expedientes
admiten ciclos posteriores, pero la interfaz para abrir otro ciclo se incorporará
cuando corresponda. El ciclo escolar del dashboard continúa configurado en 2027.

No quedan bloqueos detectados. Se espera revisión de CSA-04.1 antes de continuar
con CSA-04.2.
