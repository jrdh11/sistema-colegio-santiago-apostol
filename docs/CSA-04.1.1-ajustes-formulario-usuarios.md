# CSA-04.1.1 — Ajustes de inscripción y administración de usuarios

Fecha: 14 de octubre de 2026, America/Guatemala.

Resultado: selección académica reorganizada y administración institucional de
cuentas implementada. Las 255 pruebas aprobaron: se conservan las 247 anteriores
y se añadieron ocho. Los cambios de CSA-04.1 y CSA-04.1.1 permanecen sin commit.

## 1. Resumen de modificaciones

Se verificaron el directorio exclusivo del colegio y la rama `main`. La revisión
inicial ejecutó `check`, `makemigrations --check --dry-run` y las 247 pruebas,
sin errores. Los cambios pendientes correspondían a CSA-04.1.

El formulario ahora comienza por nivel, carrera cuando corresponde y grado;
determina la jornada desde la oferta disponible. La nueva sección de cuentas
permite consultar, crear, activar, desactivar y restablecer credenciales dentro
del alcance autorizado. No hay edición libre de roles ni permisos de cuentas
existentes.

No se modificaron las 23 ofertas, las tarifas, los expedientes, el login flotante
ni el diseño de las tarjetas del dashboard. No se implementaron cobros,
correcciones, recuperación pública o cuentas automáticas.

## 2. Archivos creados y modificados

| Archivo | Acción y propósito |
| --- | --- |
| `apps/inscripciones/forms.py`, `views.py` | Modificados: jornada canónica y datos declarativos del nivel en el JSON protegido. |
| `templates/inscripciones/nueva.html` | Modificado: orden de selección, jornada informativa y alternativa sin JavaScript. |
| `static/inscripciones/js/preinscripcion.js`, `css/inscripciones.css` | Modificados: selección dependiente, jornadas ambiguas y disponibilidad. |
| `apps/usuarios/models.py` | Modificado: indicador `debe_cambiar_password`, predeterminado `False`. |
| `apps/usuarios/admin.py` | Modificado: exposición del indicador para el administrador técnico. Se conserva UserAdmin y su restricción técnica. |
| `apps/usuarios/forms.py`, `views.py`, `urls.py` | Modificados: login dirige al cambio obligatorio y nueva vista de cambio con validadores nativos. |
| `apps/usuarios/middleware.py`, `privacy.py` | Creados: bloqueo de vistas hasta sustituir la credencial y protección de reportes de excepción incluso con DEBUG local. |
| `apps/usuarios/personal_policy.py`, `personal_forms.py`, `personal_services.py`, `personal_views.py`, `personal_urls.py` | Creados: alcance, formularios cerrados, operaciones atómicas y rutas institucionales. |
| `apps/usuarios/migrations/0002_usuario_debe_cambiar_password.py` | Creado: única migración nueva. |
| `apps/usuarios/test_personal.py` | Creado: ocho pruebas prioritarias, sin ampliar la suite con casos repetidos. |
| `apps/core/role_catalog.py`, `permissions.py`, `context.py` | Modificados: tres permisos, bloqueo para credenciales pendientes y navegación autorizada. |
| `apps/core/test_roles.py` | Modificado: matriz y cantidad de permisos actualizadas, conservando sus pruebas existentes. |
| `apps/estudiantes/logging.py` | Modificado: redacción también de rutas de cuentas y cambio de contraseña. |
| `config/settings.py`, `urls.py` | Modificados: middleware y rutas; entorno, zona horaria y configuración de base conservados. |
| `templates/dashboard_base.html` | Modificado: enlace autorizado de cuentas y acceso técnico a Admin. |
| `templates/usuarios/personal/base.html`, `campo.html`, `listado.html`, `crear.html`, `detalle.html`, `restablecer.html`, `credenciales.html` | Creados: componentes y pantallas institucionales. |
| `templates/usuarios/cambiar_password.html` | Creado: cambio obligatorio de contraseña, sin navegación a módulos. |
| `static/usuarios/css/personal.css`, `js/personal.js` | Creados: estilos del módulo y retirada de credenciales del DOM al salir o regresar por caché. |
| `README.md` | Modificado: flujo académico, cuentas, permisos y estado actual. |
| `docs/CSA-04.1.1-ajustes-formulario-usuarios.md` | Creado: este reporte. |

No se añadieron dependencias. `.gitignore` ya excluye respaldos, SQLite,
variables de entorno, archivos privados y evidencia temporal.

## 3. Nuevo flujo de selección académica

1. Seleccionar **Nivel**.
2. Seleccionar **Carrera** únicamente cuando el nivel requiere carrera:
   Diversificado en el catálogo actual.
3. Seleccionar **Grado** entre las ofertas disponibles.
4. Consultar **Jornada**, determinada automáticamente.

Preprimaria, Primaria y Básico resultan en Matutina; las carreras disponibles de
Diversificado resultan en Vespertina. Estas relaciones se obtienen de SQL,
sin codificarlas en JavaScript. El indicador `nivel.requiere_carrera` también
procede del modelo académico.

Si una combinación futura admite varias jornadas, el campo cambia a un selector
de jornadas válidas y exige una elección. No se elige arbitrariamente la primera.
La ausencia de oferta se informa y no permite guardar una combinación inválida.

La oferta completa permanece seleccionable sin JavaScript, con sus importes.
El servidor valida la oferta definitiva y la coherencia de los selectores,
determina la jornada y obtiene inscripción y mensualidad de la tarifa vigente.
Los importes enviados o campos administrativos manipulados se rechazan.

La sección económica y la fila de acciones conservan una organización extensible
para CSA-05. Actualmente solo existe **Guardar preinscripción**: guarda
`PREINSCRITO`, sin dinero, obligaciones ni cambio a `INSCRITO`. No se añadió un
botón que aparente cobrar. Formalizar requerirá un pago confirmado en su etapa.

## 4. Pantallas y rutas de administración

| Ruta | Método | Namespace | Función |
| --- | --- | --- | --- |
| `/usuarios/` | GET | `personal:listado` | Usuarios del alcance autorizado, búsqueda y paginación de 25. |
| `/usuarios/nuevo/` | GET, POST | `personal:crear` | Nombres, apellidos, usuario único, correo opcional, rol permitido y estado activo. |
| `/usuarios/<id>/` | GET | `personal:detalle` | Datos básicos, rol, estado y condición de credenciales. |
| `/usuarios/<id>/estado/` | POST | `personal:estado` | Activación o desactivación autorizada. |
| `/usuarios/<id>/credenciales/` | GET, POST | `personal:restablecer` | Confirmación y generación de una nueva credencial temporal. |
| `/cambiar-contrasena/` | GET, POST | `usuarios:cambiar_password` | Sustitución obligatoria de la contraseña temporal. |

El listado busca por nombres, apellidos y nombre de usuario. No muestra correos
ni credenciales en la tabla general. La interfaz usa la paleta existente y
componentes por módulo; el enlace **Administración de usuarios** aparece solo
cuando el servidor reconoce autoridad y permiso de consulta.

`/admin/` conserva su función técnica. Las autoridades ordinarias no reciben
`is_staff`; un usuario staff sin condición de superusuario también queda
denegado por el servidor al intentar vistas de Admin.

## 5. Matriz de creación y administración

| Actor institucional | Puede crear y administrar | Fuera de alcance |
| --- | --- | --- |
| Dirección | Coordinación Académica, Secretaría, Docente. | Dirección, propia cuenta, cuentas técnicas o con privilegios especiales. |
| Coordinación Académica | Docente. | Dirección, Coordinación, Secretaría, propia cuenta y cuentas técnicas o especiales. |
| Secretaría / Docente | Ninguna cuenta. | Administración institucional completa. |
| Superusuario técnico | Conserva Django Admin para configuración técnica y primera Dirección. | No se convierte automáticamente en autoridad del portal ordinario. |

Una cuenta administrable debe tener exactamente un grupo institucional del
alcance permitido, ningún permiso directo y flags técnicos deshabilitados.
Cuentas con varios grupos, grupos adicionales o permisos directos quedan
protegidas y requieren revisión técnica. No se retiran sus permisos para
incorporarlas automáticamente al alcance.

El actor debe ser activo, tener un nombramiento ordinario inequívoco de Dirección
o Coordinación, haber sustituido su credencial temporal y poseer la autorización
de la operación. No se conceden permisos de un módulo al crear un Docente.

## 6. Permisos y reglas de seguridad

Se reutilizan:

- `usuarios.consultar_personal_autorizado`: consulta del alcance institucional.
- `usuarios.habilitar_acceso_docentes`: autorización adicional para crear un
  Docente o activar su cuenta; no concede acceso automático a Inscripciones.

Se añadieron solamente:

- `usuarios.crear_personal_institucional`.
- `usuarios.gestionar_estado_personal`.
- `usuarios.restablecer_credenciales_personal`.

Los tres se anclan al ContentType existente de `usuarios.Usuario` y exigen
Dirección o Coordinación. El catálogo declarativo pasa de 14 a 17 permisos;
los totales de grupo son Dirección 12, Coordinación 9, Secretaría 4 y Docente 0.
Los permisos financieros y sus autoridades se conservan.

El comando existente incorpora la ampliación a través del catálogo:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
```

Se revisó el plan real: tres permisos nuevos y seis asignaciones nuevas, sin
eliminar grupos, permisos o asignaciones previas. Se aplicó atómicamente; la
simulación posterior informa que no hay cambios pendientes.

Todas las operaciones verifican actor, rol, permiso, objetivo y acción en el
servidor. Al escribir se vuelven a consultar y comprobar actor y cuenta dentro
de la transacción. Se rechazan flags, grupos, permisos arbitrarios, campos ajenos
y valores POST duplicados. Crear cuenta y asignar su único grupo es atómico.
Los bloqueos temporales de SQLite producen un mensaje de reintento sin detalles SQL.

Las credenciales temporales se generan con `secrets.token_urlsafe(24)`, se
validan y se guardan únicamente mediante `set_password`. Se muestran solo en la
respuesta inmediata del POST autorizado: nunca en sesión, mensajes, URL, correo,
notificaciones o reportes. Esa respuesta impide caché y referencia externa; el
JavaScript retira el secreto del DOM al abandonar la página o volver por caché.
La aplicación no permite consultar de nuevo la contraseña existente.

Crear y restablecer activa `debe_cambiar_password`. Login dirige a la vista de
cambio; middleware y comprobaciones institucionales bloquean módulos y vistas
privadas hasta completarlo. Login, logout POST y cambio obligatorio son las únicas
vistas permitidas durante ese estado. La nueva contraseña debe cumplir los
validadores nativos y ser distinta de la temporal.

El cambio revalida el hash dentro de una transacción para no sobrescribir un
restablecimiento concurrente. Se actualiza el hash de la sesión actual; las
sesiones anteriores dejan de ser válidas al cambiar la contraseña, conforme al
[mecanismo nativo de Django 5.2](https://docs.djangoproject.com/en/5.2/topics/auth/default/#session-invalidation-on-password-change).

Las vistas privadas conservan CSRF y respuestas sin caché. Los logs de Django
redactan rutas y búsquedas de cuentas. Un filtro de excepciones oculta POST y
variables locales de credenciales incluso en desarrollo con DEBUG habilitado;
no se cambió `.env` ni se deshabilitó la depuración general del proyecto.

## 7. Migración y respaldo

Única migración:

```text
usuarios.0002_usuario_debe_cambiar_password
```

Añade un BooleanField con valor predeterminado `False`. Los usuarios anteriores
no quedan obligados a cambiar su contraseña y conservan todos sus campos previos.
Se revisaron `migrate --plan` y `sqlmigrate`. SQLite reconstruye la tabla copiando
cada columna previa y asignando `0` a la nueva; la operación es transaccional.
No elimina registros ni modifica contraseñas o flags técnicos existentes.

Antes de aplicarla se creó un destino nuevo mediante
`sqlite3.Connection.backup()`, con conexión origen de solo lectura:

```text
backups/csa0411-pre-migracion-20261014-004321-29c08762.sqlite3
Tamaño: 372736 bytes
SHA-256: 49de856c1f312be75a821401754490d8eb1776d5aea4c410675d081231fb285c
```

Esquema y registros verificados idénticos al origen, integridad `ok`, sin
infracciones de claves foráneas y origen sin cambios al respaldar. La copia está
excluida de Git y contiene información privada.

Después se ejecutó:

```powershell
.\.venv\Scripts\python.exe manage.py migrate usuarios 0002 --noinput
```

Resultado `OK`; el total pasa de 22 a 23 migraciones, sin operaciones pendientes.

## 8. Pruebas y revisión visual

Se reutilizaron las pruebas de inscripción y roles durante el desarrollo.
Solo se añadieron ocho métodos: dos de selección académica y seis de cuentas,
alcance, escalamiento, acceso/CSRF, estado/restablecimiento y cambio obligatorio.
Los casos existentes de matriz se actualizaron sin eliminarlos.

La prueba de acceso también verifica que el reporte nativo de excepciones
oculta credenciales y variables locales con DEBUG habilitado. No se creó otra
suite para repetir comprobaciones ya cubiertas.

Verificaciones:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

- `check`: ningún problema.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- Suite completa final: **255 pruebas aprobadas en 38.687 segundos**.
- Simulaciones de roles y oferta 2027: sin cambios pendientes.
- Plan de migraciones: vacío después de aplicar la nueva migración.

WSGI y ASGI inicializaron correctamente. Un servidor local temporal respondió
200 en login y Admin login, redirigió al login las rutas anónimas de cuentas y
cambio de contraseña y sirvió los nuevos recursos estáticos. Se detuvo al
terminar; SQLite y `.env` conservaron sus hashes durante esta comprobación.

Revisión visual real con Chrome headless, vistas y plantillas Django reales,
SQLite exclusivamente en memoria y datos ficticios aislados:

- Formulario: cuatro pantallas/estados en 1440, 768, 390 y 320 px, más texto al
  200 %. Las 23 ofertas se seleccionaron en cada ancho: 92 combinaciones con
  jornada e importes exactos. Se comprobó ambigüedad, ausencia de ofertas y
  alternativa sin JavaScript.
- Cuentas y contraseña: nueve pantallas/estados en los cuatro anchos y cuatro
  casos de texto al 200 %: 40 casos. Se verificaron menú móvil, mostrar/ocultar
  contraseña, retirada del secreto del DOM y nueve pasos de foco con teclado.
- Sin desbordamientos horizontales, errores JavaScript o recursos rotos. Controles
  de al menos 44 px y contraste de texto comprobados. Capturas de escritorio y
  móvil inspeccionadas; navegador, servidores y perfiles temporales cerrados.

Evidencia local excluida de Git: `tmp/csa0411-academico-visual/` y
`tmp/csa0411-visual-personal/`. Los primeros intentos restringidos de Chrome
cerraron la conexión de inspección; la ejecución aislada autorizada permitió
completar la revisión. No se utilizaron perfiles del navegador del usuario.

## 9. Estado verificado de la base

Se compararon hashes por fila seleccionando las columnas anteriores de todas
las tablas. Todos los registros existentes conservan sus valores.

| Comprobación | Resultado |
| --- | --- |
| Usuarios reales | 1; superusuario activo, contraseña y flags previos intactos. |
| Usuarios reales pendientes de cambio obligatorio | 0; nueva columna `False` para la cuenta existente. |
| Grupos | 4; ningún grupo nuevo ni asignación de usuarios. |
| Permisos nativos totales | 85: los 82 previos y tres adicionales. |
| Asignaciones de permisos de grupos | 25: las 19 previas y seis nuevas autorizadas. |
| Ofertas y tarifas | 23 y 23, sin cambios. |
| Estudiantes, encargados, relaciones e inscripciones | 0 registros por tabla, igual que al iniciar. |
| Integridad / claves foráneas | `ok` / sin infracciones. |
| Migraciones | 23 aplicadas. |

No se crearon cuentas reales ni se modificaron datos estudiantiles. La cuenta
técnica no fue autenticada con su contraseña real ni restablecida. `.env` se
conserva. Las pruebas y la revisión visual no escriben en la SQLite del proyecto.

## 10. Estado de Git

Rama `main`; cuatro commits, último `d3ea723` de CSA-03.1. No se prepararon cambios
en el índice, no se crearon commits, remotos ni push. CSA-04.1 y CSA-04.1.1
quedan disponibles para revisión.

Código, plantillas, estáticos, pruebas y migración son versionables. Secretos,
SQLite, `.venv`, respaldos, fotografías y evidencia temporal permanecen excluidos.
La auditoría final revisó 138 archivos candidatos sin encontrar la clave local,
claves privadas ni archivos sensibles. La nueva migración es versionable y
`git diff --check` no detectó errores de espacios.

## 11. Primera cuenta institucional de Dirección

Este procedimiento es manual y no se ejecutó durante la etapa:

1. Iniciar el servidor local y acceder a `/admin/` con el superusuario técnico.
2. En Usuarios, crear una cuenta con nombre de usuario único y contraseña inicial
   fuerte. Mantener deshabilitados `is_staff` e `is_superuser`; marcar
   **debe cambiar la contraseña**. No compartir la credencial en archivos o logs.
3. Abrir la cuenta creada, completar nombres/apellidos y asignar únicamente el
   grupo **Dirección**, sin permisos individuales. Confirmar que esté activa y
   conserve los flags técnicos deshabilitados y el cambio obligatorio marcado.
4. Entregar la credencial inicial directamente a la persona autorizada.
5. Esa persona entra por `/login/` y establece su propia contraseña en
   `/cambiar-contrasena/`. Después podrá acceder a Administración de usuarios
   para crear las cuentas ordinarias dentro de su alcance.

No crear otra cuenta técnica ni promover una cuenta institucional a superusuario.
Las cuentas con combinación de grupos o permisos especiales requieren revisión
desde Admin y no se gestionan mediante el portal ordinario.

## 12. Limitaciones pendientes

- No hay edición de roles o permisos existentes desde el portal, delegación
  gráfica de permisos de módulos, registro público ni recuperación por correo.
- No se almacena una contraseña temporal para volver a mostrarla. Si se pierde,
  un actor autorizado debe confirmar un nuevo restablecimiento. Recargar un POST
  de restablecimiento constituye otra operación y genera una nueva credencial.
- La creación de la primera Dirección queda a cargo del administrador técnico;
  ninguna cuenta institucional se genera automáticamente.
- No hay pagos, formalización, cobros, mensualidades ni solicitudes de corrección.
- El despliegue y sus límites, logs y almacenamiento privado siguen pendientes
  de su etapa; no se modificaron hosting ni WordPress.

El trabajo se detiene para revisión antes de continuar con otra etapa.
