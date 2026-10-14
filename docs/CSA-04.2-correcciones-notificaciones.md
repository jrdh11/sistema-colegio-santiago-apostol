# CSA-04.2 — Solicitudes de corrección y autorizaciones

Fecha: 14 de octubre de 2026, America/Guatemala.

Resultado: solicitudes de corrección con aprobación institucional, aplicación
transaccional, historial y notificaciones privadas. Se conservan los cambios
anteriores y no se crea un commit de esta etapa. Pendiente de revisión.

## 1. Modelos y servicios creados

Se verificó exclusivamente el proyecto en
`C:\Users\Precision\Documents\sistema-colegio-santiago-apostol`, rama `main`.
Antes de modificarlo, `check` y la comprobación de migraciones aprobaron;
las **255 pruebas existentes** aprobaron en 36.877 segundos.

La aplicación `apps.correcciones` contiene:

| Modelo | Responsabilidad |
| --- | --- |
| `SolicitudCorreccion` | UUID único, inscripción, solicitante, fecha automática, valores anteriores y propuestos, contexto original, motivo, estado, autoridad y fecha de resolución, observaciones y requisito de Dirección calculado por el servidor. |
| `Notificacion` | Destinatario, tipo Solicitud/Resolución, mensaje breve, fecha, estado leído y referencia a la solicitud. |

Los estados son `PENDIENTE`, `APROBADA`, `RECHAZADA` y `OBSOLETA`.
Los servicios `crear_solicitud`, `aprobar_solicitud` y `rechazar_solicitud`
controlan el flujo; no existe una vista de edición directa.

La solicitud y su evidencia no admiten edición ni eliminación ordinaria.
Las relaciones utilizan `PROTECT`. Las restricciones SQL comprueban estados,
coherencia de resolución, motivo de rechazo, separación entre solicitante y
autoridad y máximo una solicitud pendiente por inscripción. No se aceptan
propuestas vacías, sin cambios efectivos o con atributos arbitrarios.

## 2. Archivos creados y modificados

Creados:

| Archivos | Propósito |
| --- | --- |
| `apps/correcciones/__init__.py`, `apps.py`, `models.py`, `admin.py` | Aplicación, modelos y administración técnica de consulta. |
| `apps/correcciones/catalog.py`, `policy.py`, `services.py` | Catálogo cerrado de campos, autoridad institucional y servicios transaccionales. |
| `apps/correcciones/notifications.py` | Entrega posterior a la confirmación, privada e idempotente. |
| `apps/correcciones/forms.py`, `views.py`, `urls.py` | Formularios, bandeja, resolución, historial y notificaciones. |
| `apps/correcciones/tests.py` | Exactamente ocho pruebas nuevas, reutilizando las utilidades anteriores. |
| `apps/correcciones/migrations/__init__.py`, `0001_initial.py` | Esquema de los dos modelos. |
| `templates/correcciones/base.html`, `solicitar.html`, `bandeja.html`, `detalle.html`, `historial.html`, `notificaciones.html` | Pantallas institucionales. |
| `templates/correcciones/includes/campo.html`, `tabla.html` | Campos accesibles y presentación de solicitudes. |
| `static/correcciones/css/correcciones.css` | Estilos propios del módulo, sin frameworks ni dependencias adicionales. |
| `docs/CSA-04.2-correcciones-notificaciones.md` | Este reporte. |

Modificados respecto al inicio de CSA-04.2:

| Archivo | Cambio |
| --- | --- |
| `config/settings.py`, `config/urls.py` | Registro de la aplicación y rutas con namespace. |
| `apps/estudiantes/models.py` | Extracción de validaciones internas reutilizables; se conservan las barreras de inmutabilidad ordinarias. |
| `apps/inscripciones/models.py` | Validación interna reutilizable de datos corregibles, manteniendo la protección histórica y los estados existentes. |
| `apps/inscripciones/views.py` | Contexto autorizado para solicitar correcciones desde la ficha. |
| `apps/core/context.py` | Acceso a la bandeja y contador de notificaciones propias no leídas. |
| `templates/dashboard_base.html` | Navegación a Correcciones y Notificaciones según acceso. |
| `templates/inscripciones/ficha.html` | Solicitar corrección e historial funcionales; Pagos y Documentación continúan inactivos. |
| `apps/estudiantes/logging.py`, `apps/usuarios/middleware.py` | Extensión de la redacción de rutas y datos sensibles al nuevo módulo. |
| `README.md` | Documentación de correcciones, rutas, verificaciones y estado del proyecto. |

No se añadieron dependencias. La plantilla y recursos del login flotante,
el catálogo académico, las tarifas, el catálogo de permisos, los controles de
UserAdmin/GroupAdmin y el modelo `usuarios.Usuario` permanecen sin cambios
respecto al comienzo de esta etapa.

## 3. Campos corregibles y pantallas

| Entidad | Campos autorizados |
| --- | --- |
| Estudiante | Nombres, apellidos, nacimiento, sexo, código personal, dirección y teléfono propio. El indicador de teléfono se deriva del valor validado. |
| Encargado principal | Nombres, apellidos, teléfono y teléfono alternativo. |
| Relación | Parentesco y especificación de Otro. |
| Inscripción | Establecimiento de origen, tipo, procedencia del mismo colegio, observaciones y oferta académica disponible del mismo ciclo. |

El formulario presenta valores actuales y propuestos por secciones, con motivo
obligatorio. Reutiliza validaciones de nacimiento, teléfonos, código único,
parentesco y procedencia. La selección de oferta procede de SQL y exige tarifa
vigente. Los errores conservan datos introducidos y tienen mensajes en español.

No se admiten IDs, estado de inscripción, fecha o usuario registrador,
importes manuales, pagos, fotografía ni modificaciones de auditoría.
Al cambiar la oferta, el servidor obtiene la tarifa y sus importes;
una diferencia económica exige Dirección. La evidencia conserva los valores
económicos anteriores y propuestos. Nunca se modifica el catálogo tarifario.

| Ruta | Método | Nombre |
| --- | --- | --- |
| `/correcciones/` | GET | `correcciones:bandeja` |
| `/correcciones/inscripcion/<id>/nueva/` | GET, POST | `correcciones:solicitar` |
| `/correcciones/inscripcion/<id>/historial/` | GET | `correcciones:historial` |
| `/correcciones/<uuid>/` | GET | `correcciones:detalle` |
| `/correcciones/<uuid>/aprobar/` | POST | `correcciones:aprobar` |
| `/correcciones/<uuid>/rechazar/` | POST | `correcciones:rechazar` |
| `/correcciones/notificaciones/` | GET | `correcciones:notificaciones` |
| `/correcciones/notificaciones/<id>/leer/` | POST | `correcciones:leer_notificacion` |

Bandeja, historial y avisos se paginan a 25 elementos. La bandeja muestra
pendientes por defecto y permite filtrar por estado. Las autoridades ven el
alcance institucional; los solicitantes consultan sus solicitudes. El historial
de la ficha requiere consulta de inscripciones y muestra evidencia y resolución.

Se mantienen azul medianoche `#101E3B`, amarillo vaticano `#F8D447` y blanco.
La navegación incorpora un contador discreto de avisos propios no leídos.
El login flotante y la disponibilidad de los demás módulos no cambian.

## 4. Matriz de autorizaciones

Se reutilizan `usuarios.consultar_inscripciones`,
`usuarios.solicitar_correcciones_inscripcion` y
`usuarios.autorizar_correcciones_inscripcion`. No se amplían asignaciones.

| Actor | Solicitar por defecto | Resolver datos personales/académicos sin cambio económico | Resolver cambio de oferta con diferencia económica |
| --- | --- | --- | --- |
| Secretaría | Sí | No | No |
| Coordinación Académica | Solo con asignación expresa del permiso de solicitud | Sí | No |
| Dirección | Solo con asignación expresa del permiso de solicitud | Sí | Sí |
| Docente | No | No | No |
| Superusuario técnico sin rol institucional | Conserva el comportamiento nativo de permisos para consulta/solicitud | No | No |

Resolver requiere usuario activo, cambio obligatorio de contraseña completado,
permisos institucionales correspondientes y pertenencia real a Dirección o
Coordinación. El solicitante no puede resolver su propia solicitud.
Cuando existe diferencia económica, tanto aprobar como rechazar queda reservado
a Dirección. Un permiso genérico, `is_staff` o `is_superuser` no sustituye ese rol.

No se asignan roles, permisos o flags a cuentas reales. Las reglas se comprueban
en vistas y servicios, además de condicionar la interfaz.

## 5. Notificaciones implementadas

Una nueva solicitud notifica a usuarios activos de Dirección y Coordinación.
Una resolución, incluida Obsoleta, notifica al solicitante. Los mensajes no
contienen nombres estudiantiles, identificadores de expediente, direcciones,
teléfonos ni valores corregidos.

La entrega se registra con `transaction.on_commit`: solo se ejecuta después de
confirmar la operación; una reversión descarta el callback. Este comportamiento
corresponde a la [documentación de Django 5.2](https://docs.djangoproject.com/en/5.2/topics/db/transactions/#performing-actions-after-commit).

Una restricción única por destinatario, solicitud y tipo evita duplicados.
El listado y el contador filtran por el usuario actual; marcar como leída requiere
POST, CSRF y propiedad del aviso. Un ID ajeno devuelve 404. Django Admin también
limita las notificaciones al destinatario, incluso para el superusuario técnico.

Si falla la entrega, la operación principal ya confirmada permanece válida.
Se registra únicamente un aviso técnico genérico, sin excepción ni argumentos
privados. Las funciones `crear_notificaciones_solicitud` y
`crear_notificaciones_resolucion` permiten reintento técnico idempotente sobre
una solicitud existente. No hay cola persistente ni reintento automático todavía;
una interrupción entre la confirmación y la entrega exige revisión técnica.
No se implementan correo, SMS ni WhatsApp.

## 6. Migración aplicada y respaldo

Se revisaron el plan y SQL de `correcciones.0001_initial`. Solo crea dos tablas,
sus índices, claves foráneas y restricciones. No altera tablas anteriores,
no inserta expedientes y no redefine permisos institucionales.

Antes de migrar se creó una copia consistente mediante
`sqlite3.Connection.backup()`, con origen de solo lectura y destino nuevo.
El control previo detectó posteriormente cambios en la base: únicamente una
sesión y `last_login`, compatibles con actividad de acceso durante el trabajo.
Se preservó esa actividad y se generó un respaldo actualizado; no se revirtieron
datos para recuperar una huella anterior.

Respaldo utilizado inmediatamente antes de la migración:

```text
backups/csa042-pre-migracion-actualizado-20261014-065256-8c817301.sqlite3
Tamaño: 380928 bytes
SHA-256: 1980163f83795266f748fb784f80ef5871dce25bc66d4be17d5703e46f4927ef
```

La copia coincide con el esquema y los registros del origen, con integridad
`ok` y sin infracciones de claves foráneas. Respaldar no cambió el origen.
La primera copia también se conserva, sin sobrescribirla:
`backups/csa042-pre-migracion-20261014-063332-f1b4d1c5.sqlite3`.
Ambas contienen información privada y quedan excluidas de Git.

Se ejecutó:

```powershell
.\.venv\Scripts\python.exe manage.py migrate correcciones 0001 --noinput
```

Resultado: `correcciones.0001_initial` aplicada; total **24 migraciones**.
`post_migrate` añadió dos ContentTypes y ocho permisos nativos de los modelos,
sin concederlos a cuentas o grupos. El plan final no tiene operaciones pendientes.

## 7. Pruebas y verificación visual

Durante el desarrollo se verificaron los 111 casos existentes de expedientes
y preinscripciones y los ocho nuevos escenarios focalizados.
Los ocho escenarios nuevos cubren:

1. Solicitud de Secretaría sin modificar datos ni aceptar campos arbitrarios.
2. Aprobación de Dirección con diferencia tarifaria, evidencia y estado conservados.
3. Aprobación de Coordinación de datos personales y oferta con iguales importes.
4. Denegación a Coordinación de un cambio académico que altera tarifas.
5. Autoaprobación, actores sin autoridad, CSRF y motivo de rechazo.
6. Reversión completa ante fallo al aplicar, sin resolución ni aviso.
7. Avisos posteriores a la confirmación, fallo y reintento, idempotencia y privacidad
   tanto institucional como en Admin.
8. Contradicciones, obsolescencia y protección de encargados compartidos.

Comandos finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- `test`: **263 pruebas aprobadas en 150.174 segundos**, conservando las 255
  anteriores y añadiendo ocho. Esta ejecución final incluye la privacidad de
  notificaciones en Django Admin.
- `migrate --plan`: ninguna operación pendiente.
- Simulaciones de roles y oferta 2027: sin cambios pendientes.

Las pruebas utilizan SQLite aislada, usuarios y estudiantes ficticios temporales;
no crean estos datos en la base principal.

Chrome headless revisó vistas y plantillas reales sobre SQLite en memoria:
45 casos en 1440, 768, 390 y 320 px, incluyendo errores y texto al 200 %, y
nueve comprobaciones adicionales tras ajustar etiquetas y navegación.
No hubo desbordamiento horizontal, IDs duplicados, recursos rotos, errores
JavaScript ni fallos en las comprobaciones de contraste. El menú móvil y nueve
pasos de teclado presentaron foco visible. Se inspeccionaron capturas de
escritorio y móvil. Estas verificaciones no equivalen a una certificación
completa de accesibilidad.

Evidencia local excluida de Git: `tmp/csa042-visual/results.json`,
`final-layout.json` y capturas. Los servidores y perfiles efímeros de la revisión
quedaron cerrados; SQLite y `.env` no cambiaron durante esa revisión.

WSGI y ASGI inicializaron correctamente. Un servidor local temporal respondió
200 en login, Admin login y CSS del módulo. Bandeja, notificaciones y solicitud
anónimas redirigieron al login. El servidor quedó detenido y las huellas de
SQLite y `.env` se conservaron durante esta comprobación.

## 8. Seguridad y auditoría

Los servicios vuelven a consultar actor, solicitud, inscripción y entidades
relacionadas dentro de una transacción. Validan la propuesta, su contexto original
y la autoridad antes de aplicar una lista fija de campos. La resolución usa una
actualización condicionada a `PENDIENTE`, impidiendo aprobar dos veces.

Un cambio en los valores originales, la relación principal, los importes o la
oferta propuesta antes de aprobar produce `OBSOLETA`, con responsable y fecha,
sin aplicar datos. Una inscripción no admite solicitudes pendientes simultáneas;
también se bloquean propuestas superpuestas sobre los datos permanentes del mismo
estudiante en inscripciones de otros ciclos.

La excepción interna para corregir modelos inmutables es privada y limitada a
los campos del catálogo. Se validan candidatos antes de efectuar escrituras y
se confirma la actualización junto a la auditoría. No hay un flag público que
desactive validaciones, un editor genérico o una ruta de modificación libre.
Las escrituras ordinarias siguen rechazando alteraciones y borrados históricos.

Las aprobaciones y rechazos usan POST con CSRF. Las respuestas privadas no se
almacenan en caché; los datos del POST y las rutas privadas se redactan en los
reportes y logs de Django. La evidencia contiene datos personales y se protege
con permisos de consulta; no se inserta en mensajes de notificación.

Admin permite consultar solicitudes únicamente al administrador técnico, sin
alta, edición, resolución, borrado ni acciones masivas. Notificaciones solo
permite consultar avisos propios. Los controles de usuarios y grupos no cambian.

## 9. Conservación de información

Se compararon por fila todas las tablas anteriores contra el respaldo actualizado.
Los **22 conjuntos de registros anteriores** conservan sus valores; únicamente
se añaden la migración y los metadatos nativos de los dos modelos nuevos.

| Comprobación | Resultado |
| --- | --- |
| Usuarios reales al iniciar y finalizar | 2, conservados; un superusuario técnico activo. No se crean cuentas. |
| Grupos institucionales | 4, sin cambios. |
| Asignaciones de permisos a grupos | 25, conservadas. |
| Asignaciones directas de permisos a usuarios | 85, conservadas. |
| Membresías de grupos de usuarios | 1, conservada. |
| Oferta y tarifas 2027 | 23 ofertas y 23 tarifas, intactas. |
| Estudiantes, encargados, relaciones e inscripciones | 0 en cada tabla al cierre. |
| Solicitudes y notificaciones | 0 al cierre; no se insertan ejemplos en SQLite real. |
| Migraciones, ContentTypes y permisos nativos totales | 24, 19 y 93 respectivamente. |
| Integridad y claves foráneas | `ok`; cero infracciones. |

Se conservan hashes de contraseñas y datos de cuentas, sesiones, grupos,
catálogos y registros administrativos previos a la migración. No se solicitó
ni se probó una contraseña real. Los dos usuarios ya existían al iniciar esta
etapa; el número corresponde a la inspección actual, no al reporte anterior.

Se verificaron 39 archivos protegidos sin cambios, incluidos recursos del login,
Bootstrap, catálogo académico, política de permisos y administración de usuarios.
`.env` conserva su huella. SQLite cambia por la ampliación de esquema;
no se elimina, reemplaza ni reinicializa.

## 10. Estado de Git

- Rama: `main`.
- Cuatro commits; último: `d3ea723`, CSA-03.1.
- Índice: sin cambios preparados.
- Sin remotos, nuevos commits ni push.
- CSA-04.1, CSA-04.1.1 y CSA-04.2 permanecen disponibles para revisión.

Se revisaron candidatos a versionar y exclusiones. No contienen la clave local
ni claves privadas. `.env`, SQLite, `.venv`, fotografías de `media/`, respaldos
y evidencia de `tmp/` quedan excluidos. La nueva migración sí es versionable.
`git diff --check` no detectó errores; únicamente aparecen avisos habituales de
conversión LF/CRLF en Windows.

## 11. Limitaciones y pendientes

- Los datos de un encargado compartido con otro estudiante se bloquean hasta
  disponer de un flujo explícito que aísle sus contactos. El parentesco pertenece
  a la relación del estudiante y no modifica otros expedientes.
- La comparación del contexto es conservadora: cambios externos de los datos
  originales pueden invalidar una propuesta aunque afecten campos distintos.
- Cambiar oferta se limita a `PREINSCRITO`. No existen pagos en esta etapa.
  La presencia de aplicaciones o relaciones financieras reconocidas bloquea el
  cambio hasta integrar una comprobación explícita de pagos en CSA-05; esa
  integración será obligatoria antes de habilitar correcciones con cobros.
- No hay reintento automático ni cola de notificaciones. Un fallo de entrega
  requiere intervención técnica con las funciones idempotentes documentadas.
- No se modifica fotografía, se formaliza, anula, elimina un expediente ni se
  registran pagos, mensualidades, documentos obligatorios o correcciones financieras.
- No se crean autoridades reales automáticamente. Revisar el flujo completo con
  las cuentas institucionales autorizadas cuando existan datos reales; las pruebas
  y la revisión visual ya lo recorrieron con datos aislados.
- No se modifican WordPress, hosting, producción, tarifas ni otros proyectos.

Para abrir la interfaz local:

```powershell
Set-Location "C:\Users\Precision\Documents\sistema-colegio-santiago-apostol"
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Desde una ficha autorizada, seleccionar **Solicitar corrección**. Una autoridad
distinta del solicitante revisa la bandeja, compara valores y aprueba o rechaza.
El historial y las notificaciones muestran el resultado. No introducir expedientes
ficticios en la base principal para esta revisión. Detener con `Ctrl+C`.

Se detiene el trabajo de esta etapa para revisión antes de continuar con cobros.
