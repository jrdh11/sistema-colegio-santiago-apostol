# CSA-02.2 — Roles y permisos institucionales

Fecha: 13 de octubre de 2026, America/Guatemala.

Resultado: catálogo central de permisos, grupos institucionales y comprobaciones
de autoridad implementados y verificados. Los cambios de CSA-02.2 quedan pendientes
de revisión y no se realizó un commit de esta etapa.

## 1. Control de versiones y archivos

Se verificaron el directorio exclusivo del colegio y la rama `main`. Se revisaron
los 51 archivos candidatos del estado de CSA-02.1, las exclusiones y el índice.
Las 45 pruebas anteriores pasaron antes de confirmar esa etapa. Los 33 archivos
modificados o nuevos de CSA-02.1 fueron revisados nuevamente en el índice.

Se creó el commit local autorizado:

```text
84d62b7
CSA-02.1: login institucional y dashboard
```

La preparación y el commit no modificaron SQLite. `.env`, la base, `.venv`, los
archivos temporales y `media/` quedaron excluidos. No se crearon remotos ni se
realizó push.

Archivos modificados en CSA-02.2:

- `apps/core/constants.py`: los nombres institucionales derivan del catálogo central.
- `apps/core/modules.py`: permisos de consulta asociados a Inscripciones, Pagos y
  Estado de Cuenta; todos los módulos siguen deshabilitados y sin rutas funcionales.
- `apps/core/permissions.py`: control de usuarios activos, permisos institucionales,
  autoridad, operaciones y separación de solicitante/aprobador de correcciones.
- `apps/core/views.py`: el dashboard exige autenticación y usuario activo explícitamente.
- `apps/core/admin.py`: protección del GroupAdmin nativo para superusuarios técnicos.
- `apps/usuarios/admin.py`: UserAdmin con la misma restricción técnica.
- `apps/core/tests.py`: pruebas existentes adaptadas al permiso central de consulta.
- `README.md`: inicialización de roles, política, pruebas y estado actual de Git.

Archivos creados:

- `apps/core/role_catalog.py`: definiciones inmutables, identificadores y matriz de roles.
- `apps/core/role_setup.py`: planificación de solo lectura y aplicación de la matriz.
- `apps/core/management/__init__.py` y `management/commands/__init__.py`.
- `apps/core/management/commands/configurar_roles.py`: comando transaccional e idempotente.
- `apps/core/admin_security.py`: restricciones reutilizables para administración sensible.
- `apps/core/teacher_access.py`: validación de la futura delegación a docentes.
- `apps/core/test_roles.py`: pruebas de configuración, política, delegación y administración.
- `docs/CSA-02.2-roles-permisos.md`: este reporte.

No se modificaron el modelo Usuario, `.env`, dependencias, plantillas, tarifas,
WordPress, hosting ni ajustes de producción.

## 2. Catálogo e identificación técnica

Los 14 permisos son objetos nativos `django.contrib.auth.models.Permission`.
Utilizan el ContentType válido y existente `usuarios / usuario`, cuya clase es
`usuarios.Usuario`. Este anclaje permite definir operaciones futuras sin crear
modelos de estudiantes, matrículas, facturas o transacciones.

La identificación completa se construye con `usuarios.<codename>` y es estable.
El catálogo es declarativo y versionable en `role_catalog.py`.

| Operación | Identificador técnico |
| --- | --- |
| Consultar inscripciones | `usuarios.consultar_inscripciones` |
| Registrar preinscripciones | `usuarios.registrar_preinscripciones` |
| Formalizar inscripciones | `usuarios.formalizar_inscripciones` |
| Solicitar correcciones | `usuarios.solicitar_correcciones_inscripcion` |
| Autorizar correcciones | `usuarios.autorizar_correcciones_inscripcion` |
| Consultar pagos | `usuarios.consultar_pagos` |
| Registrar cobros de inscripción | `usuarios.registrar_cobro_inscripcion` |
| Registrar cobros de mensualidades | `usuarios.registrar_cobro_mensualidad` |
| Solicitar mensualidad parcial | `usuarios.solicitar_mensualidad_parcial` |
| Aprobar mensualidad parcial | `usuarios.aprobar_mensualidad_parcial` |
| Solicitar anulación | `usuarios.solicitar_anulacion_pago` |
| Autorizar anulación | `usuarios.autorizar_anulacion_pago` |
| Consultar personal autorizado | `usuarios.consultar_personal_autorizado` |
| Habilitar acceso de docentes | `usuarios.habilitar_acceso_docentes` |

## 3. Matriz final de asignación por defecto

Sí indica permiso asignado al grupo. — indica que no se concede por defecto.

| Operación | Dirección | Coordinación Académica | Secretaría | Docente |
| --- | --- | --- | --- | --- |
| Consultar inscripciones | Sí | Sí | Sí | — |
| Registrar preinscripciones | Sí | Sí | Sí | — |
| Formalizar inscripciones | Sí | Sí | Sí | — |
| Solicitar correcciones | — | — | Sí | — |
| Autorizar correcciones | Sí | Sí | — | — |
| Consultar pagos | Sí | — | — | — |
| Registrar cobros de inscripción | — | — | — | — |
| Registrar cobros de mensualidades | — | — | — | — |
| Solicitar mensualidad parcial | — | — | — | — |
| Aprobar mensualidad parcial | Sí | — | — | — |
| Solicitar anulación | — | — | — | — |
| Autorizar anulación | Sí | — | — | — |
| Consultar personal autorizado | Sí | Sí | — | — |
| Habilitar acceso de docentes | Sí | Sí | — | — |
| Total de permisos del catálogo | 9 | 6 | 4 | 0 |

Secretaría solicita las correcciones; las autoridades las autorizan. No se añadió
el permiso de solicitud a Dirección o Coordinación por defecto. Incluso una
autoridad que sea solicitante de una corrección no puede autorizarla ella misma.

Los permisos de registrar cobros, solicitar mensualidades parciales y solicitar
anulaciones quedan disponibles para asignación individual explícita al personal
de caja autorizado. No se creó un quinto grupo de caja ni se asumió que Secretaría
puede manejar efectivo. La consulta de pagos también puede concederse expresamente
al personal de caja autorizado. No se asignó ningún permiso a cuentas reales.

Todos los usuarios autenticados y activos conservan acceso al dashboard, aunque
Docente tenga cero permisos predeterminados. Ninguno de estos grupos concede
`is_staff`, `is_superuser` o acceso a Django Admin.

## 4. Comando de inicialización y comportamiento

Desde PowerShell y la raíz del proyecto:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
```

`--dry-run` consulta el ContentType, permisos y grupos mediante lecturas. No usa
`get_for_model`, que podría crear un ContentType, ni ejecuta el plan de escritura.
La simulación inicial se verificó comparando SHA-256, tamaño y fecha de SQLite:
la base quedó intacta antes de aplicar los roles.

La ejecución real aplica el plan dentro de `transaction.atomic`. Crea o actualiza
los permisos declarados y crea los grupos ausentes. Añade las relaciones esperadas
y retira únicamente relaciones de estos 14 permisos que contradigan la matriz
en los cuatro grupos administrados.

Conserva otros grupos, permisos ajenos al catálogo, cuentas y asignaciones de
usuarios. No elimina objetos Permission ni Group, no cambia contraseñas y no
modifica flags. Si ya hubiera permisos ajenos en un grupo institucional, informa
cuántos conserva; su evaluación queda a cargo del administrador técnico.

La matriz declarada es la fuente de verdad para estos cuatro grupos. Las futuras
concesiones excepcionales a docentes o caja deben ser individuales y controladas;
una edición manual de los permisos gestionados del grupo se reconciliará al
volver a ejecutar el comando.

El comando se ejecutó sobre SQLite después de las pruebas y de revisar el plan.
Creó cuatro grupos, 14 permisos y 19 relaciones grupo-permiso. La simulación
posterior indicó «Sin cambios pendientes». Una segunda ejecución real no cambió
la huella SHA-256 de la base, verificando la idempotencia sobre el entorno existente.

## 5. Política de acceso y autoridad

`has_institutional_permission` rechaza identificadores desconocidos y usuarios
anónimos, inactivos o sin persistir. Para consultas ordinarias utiliza `has_perm`
nativo. Para operaciones que exigen autoridad institucional comprueba tanto:

1. La pertenencia actual al grupo institucional requerido.
2. Una asignación real del permiso nativo específico, directa o mediante grupos,
   asociada al ContentType declarado.

Esto evita que el bypass habitual de permisos del superusuario constituya una
autorización institucional. No basta con un flag, un permiso genérico de Admin o
la mera pertenencia al grupo sin el permiso específico.

Las mensualidades parciales y anulaciones requieren Dirección. Una cuenta de
Coordinación, Secretaría, Docente o staff con el permiso de aprobación concedido
por error sigue siendo rechazada si no pertenece a Dirección. El superusuario
técnico existente no fue asignado a Dirección y tampoco obtiene estas autoridades
automáticamente. Conserva su administración técnica nativa.

La autorización de correcciones requiere Dirección o Coordinación.
`can_authorize_correction` añade la separación entre solicitante y aprobador.
El alcance de Coordinación será la corrección de datos estudiantiles; los futuros
formularios deberán validar sus campos permitidos en el servidor. Este permiso
no habilita cambios de tarifas ni sustituye las autorizaciones financieras.
La consulta de personal y habilitación de docentes exige Dirección o Coordinación.

`institutional_permission_required` aplica las comprobaciones en futuras vistas,
con redirección al login para anónimos y denegación para usuarios sin autorización.
`module_access_required` comprueba además que el módulo esté habilitado, tenga ruta
y el usuario posea su permiso de entrada. Las futuras operaciones deberán usar
los controles de módulo y de operación; ocultar botones no concede seguridad.
No se añadieron rutas u operaciones financieras reales en esta etapa.

## 6. Delegación y administración

`can_delegate_teacher_access` y `require_teacher_delegation` preparan la validación
del servidor para una interfaz futura. Requieren actor activo de Dirección o
Coordinación, permiso de habilitar docentes y el permiso que se pretende delegar.
El destinatario debe ser otro docente activo, sin privilegios de staff/superusuario
ni otro rol institucional de autoridad o Secretaría.

La lista delegable actual admite únicamente la consulta de inscripciones, sin
acceso predeterminado. Exige un módulo funcional con ruta y permiso compatibles;
por eso la delegación queda bloqueada hoy. No admite cobros, autorizaciones,
permisos administrativos o autoconcesiones. Los validadores no escriben en la base.
La interfaz y el servicio de asignación persistente se implementarán al existir
el primer módulo funcional.

UserAdmin y GroupAdmin siguen siendo clases nativas de Django, con un mixin que
reserva sus vistas y escrituras a superusuarios técnicos activos con acceso staff.
Un usuario staff con permisos genéricos de cambiar usuarios o grupos no puede
promoverse, concederse Dirección ni alterar la matriz desde esas vistas.

El superusuario conserva los formularios nativos para consultar usuarios, asignar
grupos y permisos y activar/desactivar cuentas. El campo de contraseña conserva
la representación de hash y los mecanismos nativos. No se cambió su cuenta ni
su contraseña durante esta etapa.

## 7. Migraciones, pruebas y conservación de datos

No se necesitan migraciones nuevas: no cambió ningún modelo ni el esquema.
El ContentType de Usuario ya existía después de las 19 migraciones previas.
En una instalación nueva se ejecuta `migrate` y luego `configurar_roles`.

Verificaciones finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio detectado.
- `test`: 84 pruebas aprobadas en 8.959 segundos.
- 45 pruebas previas conservadas, con las consultas de módulos adaptadas al catálogo.
- 39 pruebas nuevas: 10 de configuración, 16 de política institucional, 8 de
  delegación y 5 de administración segura.

Se probaron idempotencia, dry-run, matriz exacta, conservación de datos, rollback,
grupos sin flags administrativos, denegación financiera incluso con permisos
nativos o superusuario, inactividad, rechazo en vistas del servidor, separación de
correcciones, delegación acotada y defensa contra escalamiento desde Admin.
Todas las cuentas, grupos de ensayo y operaciones ficticias se utilizaron
exclusivamente en la base aislada de pruebas, destruida al terminar.

La SQLite real se modificó únicamente para añadir metadatos autorizados de roles:
cuatro grupos, 14 permisos y 19 relaciones. Se compararon huellas de cada fila
existente antes y después: ninguna fila previa fue modificada o eliminada.
Las demás tablas permanecen iguales, incluida toda la información de usuarios,
sus hashes, flags, sesiones, relaciones personales y registros de administración.

- Migraciones aplicadas: 19, sin cambios.
- Usuarios reales: 1; superusuario activo con acceso a Admin: 1.
- Miembros asignados a los cuatro grupos nuevos: 0.
- `.env` y `apps/usuarios/models.py`: huellas sin cambios.
- Integridad SQLite: `ok`; claves foráneas sin infracciones.
- No se registraron usuarios ficticios persistentes, no se ejecutó `flush` y no
  se cambiaron contraseñas.

La conservación se verificó sin mostrar identidades, correos, contraseñas o
contenido de `.env`. No se solicitó ni se probó la contraseña real del superusuario.

## 8. Estado final de Git

- Rama: `main`.
- Commits locales: 2, `e924736` y `84d62b7`.
- Último commit: únicamente CSA-02.1, con el mensaje solicitado.
- Cambios de CSA-02.2: modificados o no rastreados, sin preparar para otro commit.
- Sin remotos, push ni commit posterior al de CSA-02.1.
- Secretos, SQLite, entornos y archivos privados siguen excluidos de Git.

## 9. Limitaciones y pendientes

- Pendiente de revisión del usuario antes de continuar.
- Los cuatro grupos están vacíos; la asignación a personal real autorizado será
  una decisión institucional y una acción explícita del administrador técnico.
- Los ocho módulos siguen deshabilitados. No hay inscripciones, pagos ni aprobaciones reales.
- La delegación a docentes solo cuenta con validadores, sin interfaz ni escritura persistente.
- Cada futura operación deberá integrar estos controles y las reglas de sus datos,
  incluyendo la identidad del solicitante en correcciones y la auditoría del flujo.
- Los permisos permanecen anclados a Usuario. Una futura reorganización de
  ContentTypes deberá preservar identificadores y asignaciones mediante una migración revisada.
- La autorización funcional ordinaria no sustituye la administración técnica de Django.
- No se instalaron dependencias ni se modificaron WordPress, producción, hosting o tarifas.
