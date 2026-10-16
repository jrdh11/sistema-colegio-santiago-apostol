# CSA-06.1 — Catálogo y control de documentación estudiantil

Fecha: 14 de octubre de 2026, America/Guatemala.

Actualización CSA-06.1.2: el catálogo 2027 tiene seis tipos y diez reglas vigentes.
El Diploma del Nivel Anterior aplica a todas las ofertas únicamente cuando
`Inscripcion.estudia_en_colegio=False`. Las reglas anteriores conservan sus versiones.
La entrega puede ser posterior: los documentos pendientes no bloquean registro,
formalización ni cobros. El detalle de esta revisión y sus verificaciones está en
[el reporte del catálogo, sección 7](CSA-06.1.1-configuracion-documental-2027.md#7-csa-0612--diploma-por-procedencia-y-entrega-posterior).
El resto de este informe conserva los resultados históricos del cierre CSA-06.1.
La revisión CSA-06.1.2 cerró con **311 pruebas aprobadas**, integridad SQLite `ok`
y ninguna migración pendiente; no se crearon commits ni se modificaron finanzas.

Cierre CSA-06, 16 de octubre de 2026: CSA-06.1, CSA-06.1.1 y CSA-06.1.2 se
consolidan en el commit local `CSA-06: control documental fisico y requisitos 2027`.
Las comprobaciones del cierre están en la sección 8 del reporte del catálogo.

Resultado: catálogo configurable, requisitos versionados y recepción física
auditada por inscripción. **303 pruebas aprobadas**. El catálogo real queda vacío,
sin requisitos obligatorios inventados ni carga de archivos digitales.
CSA-06.1 permanece sin commit para revisión.

## 1. Revisión y versión anterior

Se verificó exclusivamente el directorio del proyecto CSA y la rama `main`.
Las comprobaciones iniciales de Django y migraciones aprobaron; no había
migraciones pendientes. Las ocho pruebas de Caja General aprobaron en 2.742 s.
La suite integral se reservó para una sola ejecución al finalizar.

La revisión del código pendiente, secretos y exclusiones no detectó bloqueos.
Se creó únicamente el commit autorizado del estado previo:

```text
812dc6c0de86a9cf47da4131db801dbb91418a94
CSA-05.4: control, arqueo y cierre de caja unica
```

El repositorio pasa a siete commits. No se ejecutó push ni se crearon remotos.
Dirección tenía cero permisos directos y 14 heredados al iniciar esta etapa.

## 2. Modelos y conservación histórica

| Modelo | Responsabilidad |
| --- | --- |
| `TipoDocumento` | Código único, nombre, descripción, ámbito Académico/Administrativo, activo y orden. Código y ámbito permanecen inmutables; los demás cambios conservan versión, motivo, actor, fecha y valores anteriores/propuestos. |
| `RequisitoDocumental` | Configuración por ciclo, nivel, carrera, grado y condición Nuevo/Continuidad/Todos, con obligatoriedad y vigencia. Las modificaciones crean otra versión vinculada a la anterior; no la eliminan. |
| `ListaDocumental` | Una lista por inscripción, contexto inicial y configuración aplicada, responsables y fechas de creación y preparación. |
| `DocumentoInscripcion` | Un documento por tipo y lista, requisito/versiones de origen, nombre, descripción, ámbito, orden y obligatoriedad aplicados. Estado, recepción física, verificador y observaciones actuales. |
| `HistorialDocumento` | Evidencia inmutable de cada cambio: estados, observaciones, recepción y verificadores anteriores/posteriores, motivo, actor, fecha, versión y token. |

Las relaciones usan `PROTECT`. Las restricciones SQL y validaciones controlan
unicidad, versiones, estados, coherencia de recepción y datos relacionados. Se
rechazan carreras/grados ajenos al nivel y reglas vigentes superpuestas del mismo
documento. No se duplican catálogos académicos.

Los registros históricos no admiten eliminación o edición ordinaria. Los cambios
autorizados pasan por servicios que actualizan campos cerrados y conservan su
evidencia. Django Admin permite exclusivamente consulta técnica.

## 3. Configuración y preparación

Dirección y Coordinación configuran los tipos y requisitos desde la navegación
institucional. Coordinación solo administra el ámbito Académico; Dirección puede
administrar ambos ámbitos. Un requisito es opcional por defecto. Para hacerlo
obligatorio, la autoridad debe marcarlo expresamente con confirmación institucional.
La migración no carga documentos ni reglas iniciales.

La condición Continuidad procede de `Inscripcion.estudia_en_colegio`: haber
estudiado el año anterior en el colegio. No se deduce del nombre del estudiante
ni de reutilizar un expediente. Se conserva en el contexto aplicado.

El registro de una inscripción llama a `generar_documentacion_inscripcion` dentro
de su transacción. Si falla, también se revierte el registro y se conserva la
compensación existente de fotografías nuevas. Un reenvío no duplica la lista.
Esto funciona tanto con preinscripción sin pago como con registro y pago inicial.
No se modificó ningún servicio financiero.

Si no hay reglas aplicables, queda una lista sin configurar y se muestra
**Requisitos pendientes de configuración**. Nunca se declara completa por estar
vacía. Después de configurar requisitos se puede preparar esa lista mediante
POST autorizado; conserva su contexto inicial y registra el aplicado y su fecha.
También puede prepararse una inscripción anterior que todavía no tenga lista.
Las consultas GET no generan listas ni documentos.

Una lista ya configurada no se regenera al cambiar el catálogo. Conserva sus
versiones, obligatoriedad y evidencias. El procedimiento para nuevas reglas es
crear una versión con motivo, revisar alcance y vigencia, y aplicarla solamente
a futuras listas. Para retirar una regla se crea una nueva versión no vigente;
para reactivarla se versiona nuevamente. No se elimina la anterior.

Aplicar otro conjunto de requisitos a una lista que ya tiene documentos requerirá
un procedimiento institucional posterior que conserve ambas versiones y sus
recepciones; esta etapa no permite reemplazarla silenciosamente. Si cambia la
oferta o condición del estudiante, se señala revisión pendiente y no se declara
completa ni se recalculan requisitos automáticamente.

## 4. Recepción y estados

Estados: `PENDIENTE`, `RECIBIDO`, `OBSERVADO` y `NO_APLICA`.

- Los documentos nuevos siempre comienzan Pendientes.
- Recibido representa un documento físico recibido; fecha y responsable proceden
  del servidor. No representa un archivo digital adjunto.
- Observado exige observaciones y conserva quién realizó la verificación.
- Secretaría registra recepción u observaciones y puede agregar notas sin cambiar
  un estado confirmado; el historial conserva las notas anteriores.
- Cambiar un estado Recibido/No aplica, volver a Pendiente o establecer No aplica
  requiere Dirección o Coordinación, motivo y confirmación expresa.

Cada cambio y su historial se confirman atómicamente. Se verifica la versión
revisada para impedir sobrescribir modificaciones recientes y se utiliza un token
idempotente. Una corrección conserva la fecha y el verificador anteriores en
el historial. Agregar notas a una recepción no sustituye su fecha ni receptor.

La documentación se considera completa cuando existe una lista configurada,
su contexto sigue coincidiendo y todos los requisitos obligatorios están Recibidos
o tienen No aplica autorizado. Los opcionales permanecen visibles sin bloquear
esa condición. Una lista con otro contexto queda pendiente de revisión.

## 5. Permisos y pantallas

Se reutiliza `usuarios.consultar_inscripciones` para consulta, junto con un rol
institucional real de Dirección, Coordinación o Secretaría. Se añaden únicamente:

| Permiso | Asignación por grupo |
| --- | --- |
| `usuarios.configurar_requisitos_documentales` | Dirección y Coordinación Académica; el servicio limita el ámbito de Coordinación. |
| `usuarios.registrar_documentacion` | Dirección, Coordinación Académica y Secretaría. |

Los roles reciben 16, 11, 5 y 0 permisos respectivamente. No se conceden permisos
individuales, acceso técnico, cobros o privilegios financieros nuevos. El
superusuario técnico conserva consulta en Admin y no obtiene autoridad automática
en las pantallas institucionales. Las cuentas inactivas, con contraseña inicial
pendiente, técnicas o sin rol autorizado no pueden operar documentación.

Rutas con namespace `documentacion`, bajo `/documentacion/`:

| Ruta | Uso |
| --- | --- |
| `inscripcion/<id>/` | Panel de documentación desde la ficha. |
| `inscripcion/<id>/preparar/` | Preparación POST idempotente. |
| `registro/<uuid>/` | Recepción, observaciones y corrección autorizada GET/POST. |
| `registro/<uuid>/historial/` | Auditoría paginada. |
| `catalogo/`, `catalogo/nuevo/`, `catalogo/<uuid>/editar/` | Consulta y configuración de tipos. |
| `requisitos/`, `requisitos/nuevo/` | Consulta y configuración de reglas. |
| `requisitos/<uuid>/versionar/`, `requisitos/<uuid>/historial/` | Nuevas versiones e historial de requisitos. |

Las pantallas reutilizan azul medianoche, amarillo vaticano y blanco. Los listados
y sus historiales se paginan. No se añadieron filtros documentales al listado
general de inscripciones; se mantienen intactos sus filtros existentes.

## 6. Seguridad e independencia financiera

Las vistas y servicios comprueban cuenta actual, rol, permiso y ámbito. Las
escrituras usan POST con CSRF, formularios cerrados y tokens de sesión ligados a
actor, operación y objetivo. Se rechazan campos ajenos, repeticiones y archivos.
Las respuestas privadas llevan `no-store`; las rutas y parámetros documentales
quedan cubiertos por la redacción de logs y reportes de excepción existentes.

Los modelos no contienen campos de DPI, identificadores personales nuevos,
`FileField` ni rutas públicas de documentos. Las observaciones deben limitarse
a información necesaria para la recepción. CSA-06.2 incorporará archivos privados
relacionados con el seguimiento existente; esta etapa no implementa su carga.

Recibir documentación no cambia la matrícula. Una preinscripción puede tener
documentación completa y una inscripción formalizada puede tenerla pendiente.
No se bloquean pagos ni se alteran saldos, tarifas, comprobantes o caja.

La obligatoriedad corresponde a completar posteriormente el expediente y no
a entregar documentos al registrar o formalizar. No hay una fecha límite de
entrega ni una validación que exija documentos recibidos para cobrar.
Los estados de matrícula siguen controlados por los servicios existentes.

Desde CSA-06.1.2, la generación nueva incluye el diploma solo según la procedencia
del año anterior, nunca por nombre, grado o reutilización del expediente.
Prekinder también sigue esta condición; si no hay un nivel previo que permita
presentar diploma, Dirección o Coordinación pueden autorizar No aplica con motivo
y confirmación. No se marca Recibido de forma ficticia. Las listas históricas
no se recalculan ni se ocultan sus evidencias; cualquier corrección usa el flujo
auditado existente. Los otros cinco documentos no cambian.

Los servicios documentales son independientes de la apertura de caja. SQLite
obtiene el bloqueo de escritor antes de revalidar y actualizar; las actualizaciones
de estados y catálogo comprueban su versión. Antes de usar otro motor deben
verificarse sus bloqueos, aislamiento y concurrencia con registros y correcciones.

## 7. Respaldo, migración y conservación

Copia consistente mediante `sqlite3.Connection.backup()`, origen de solo lectura,
destino nuevo y acceso local restringido:

```text
backups/csa061-20261014-171354-cdb20678/respaldo-previo.sqlite3
Tamaño: 892928 bytes
SHA-256: 497c57887af8d404dc4288c1b74614848f22d38367f05a24b350aaef78073593
```

Se verificaron esquema y filas idénticos, integridad `ok`, cero infracciones de
claves foráneas y origen sin cambios al copiar. Inmediatamente antes de migrar
se comprobaron nuevamente las huellas de SQLite, `.env` y el respaldo.

Se revisaron plan y SQL de `documentacion.0001_initial`: solo crea cinco tablas
y sus restricciones. No altera tablas anteriores ni inserta requisitos de ejemplo.
Se aplicó correctamente; total **33 migraciones**, sin operaciones pendientes.

Después se simuló `configurar_roles`, se comprobó que únicamente añadiera los dos
permisos previstos y cinco relaciones de grupo, y se aplicó dentro de una
transacción. Una segunda simulación no tiene cambios pendientes.

La comparación por fila contra el respaldo confirmó:

| Comprobación | Resultado |
| --- | --- |
| Conjuntos previos de negocio y cuentas | 33 intactos; también se conservan los metadatos anteriores. |
| Usuarios / grupos | 2 / 4, conservados. |
| Permisos directos totales / Dirección | 0 / 0. |
| Dirección heredados | 16: los 14 previos más las dos capacidades documentales. |
| Relaciones grupo–permiso / objetos Permission | 32 / 101. |
| Oferta / tarifas 2027 | 23 / 23, intactas. |
| Migraciones / ContentTypes | 33 / 37. |
| Tipos, requisitos, listas, documentos e historial reales | 0 en cada tabla nueva. |
| Integridad / infracciones de claves foráneas | `ok` / 0. |

Se preservan cuentas, flags, contraseñas almacenadas, sesiones, expedientes y
finanzas. Los 69 archivos protegidos y `.env` conservan sus huellas. No se crearon
usuarios, estudiantes, requisitos o movimientos ficticios en la base principal.

## 8. Pruebas y revisión visual

Se añadieron exactamente ocho pruebas agrupadas: configuración y ámbito de
Coordinación; aplicabilidad académica y continuidad; generación idempotente y
reversión del registro; recepción y auditoría; permisos, CSRF, archivos y Admin;
listas vacías e historial de requisitos; independencia financiera y atomicidad;
versiones obsoletas, tokens y relaciones inválidas.

Las 47 pruebas focalizadas de documentación y roles aprobaron. También aprobaron
55 pruebas previas de registro, modelos y caja. Tras los ajustes finales del
verificador, las ocho nuevas aprobaron en 1.910 segundos. Las pruebas anteriores
conservan sus métodos y aserciones; solo se actualizaron expectativas de las nuevas
capacidades declarativas de Dirección.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- Suite integral: **303 pruebas aprobadas en 41.746 segundos**, conservando las
  295 anteriores y agregando ocho; una sola ejecución integral al finalizar.
- `migrate --plan`: ninguna operación pendiente.

La habilidad de navegador no disponía de ejecutor utilizable. Se utilizó Chrome
temporal con vistas reales renderizadas sobre SQLite en memoria: **51 casos
iniciales y 19 finales**, en 1440, 768, 390 y 320 px, incluyendo texto al 200 %.
No se detectaron desbordamientos, recursos rotos, errores JavaScript, IDs duplicados
o fallos de contraste en las comprobaciones. Se corrigió la alineación del historial
móvil y se inspeccionaron capturas de escritorio y móvil. No se declara una
certificación completa de accesibilidad.

Se comprobaron menú móvil, formularios sin JavaScript, recepción y reenvío,
observaciones posteriores, motivo de corrección, límites de Coordinación y
versiones históricas. Chrome, servidor y perfil temporal quedaron cerrados; SQLite
y `.env` conservaron sus huellas durante la revisión. Evidencia privada excluida:
`tmp/csa061-visual/results.json`, `final-layout.json` y capturas.

## 9. Archivos y Git

Se creó `apps/documentacion/` con modelos, servicios, políticas, formularios,
vistas, rutas, administración, migración y ocho pruebas; plantillas compartidas
en `templates/documentacion/` y CSS propio en `static/documentacion/`.

Se modificaron registro de aplicaciones y URLs; integración transaccional en
`apps/inscripciones/services.py`; enlace de ficha y navegación; catálogo y
expectativas de roles; filtros de privacidad, README y este reporte. Los modelos
de usuarios, estudiantes e inscripción, el código financiero, login y Bootstrap
permanecen sin cambios.

Git: rama `main`, siete commits, último `812dc6c`. CSA-06.1 permanece modificada
o sin rastrear para revisión, sin preparar archivos en el índice, sin remotos ni
push. Se revisaron 289 archivos candidatos y sus exclusiones: no contienen la clave local ni claves
privadas; SQLite, `.env`, fotografías, `.venv`, respaldos y evidencia temporal
quedan excluidos. `git diff --check` aprobó.

## 10. Decisiones pendientes

- El colegio debe confirmar y configurar su catálogo y obligatoriedad; no hay
  requisitos legales o administrativos supuestos.
- Se mantiene pendiente un flujo institucional para sustituir la lista aplicada
  a un expediente que ya tiene recepción histórica, especialmente si cambia de
  oferta. El sistema la señala sin sobrescribirla.
- CSA-06.2 abordará carga, validación, almacenamiento privado y consulta autenticada
  de archivos digitales. Recibir físicamente no equivale a adjuntar un archivo.
- No se modificaron WordPress, hosting, tarifas o producción. Se detiene la etapa
  para revisión, sin realizar un commit de CSA-06.1.
