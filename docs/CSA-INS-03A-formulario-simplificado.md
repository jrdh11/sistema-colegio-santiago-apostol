# CSA-INS-03A — Formulario de inscripción simplificado

Fecha: 3 de noviembre de 2026, America/Guatemala.

Teléfono propio visible y opcional, nombre completo y búsqueda integrada del
encargado, y navegación reutilizable Ir arriba. Continúan disponibles la
preinscripción sin pago y los cobros existentes. No se implementa CSA-INS-03B
ni se cambia la política financiera. CSA-07 continúa pospuesta.

## Cierre anterior

Se confirmó el directorio CSA, `main` y HEAD inicial `6ca47ba`. Se cotejaron los
cambios de eventos y su corrección `Exists`, las dos regresiones, documentación,
migraciones y exclusiones. Aprobaron ocho pruebas focalizadas en 12.553 s y
`git diff --check`. No se repitió la suite anterior de 404 pruebas para ese cierre.

Se creó el único commit autorizado:

```text
9147cf8
CSA-EXT-01: aportaciones voluntarias y correccion de filtros
```

Contiene 41 archivos y conserva el límite indeterminado del diagnóstico histórico
de SQLite. Nueve rutas adicionales solo necesitaban refrescar el índice, sin
diferencias de contenido. El árbol quedó limpio antes de iniciar esta etapa.
No se incluyeron SQLite, secretos, fotografías, logotipo, respaldos o temporales.

## Teléfono propio

El campo está visible desde la carga inicial y se identifica como opcional. Se
elimina el checkbox de la interfaz y su lógica de ocultación/borrado. Un número
proporcionado conserva la validación de ocho dígitos y su valor ante errores.
El formulario deriva `posee_telefono_propio` del contenido validado para respetar
la restricción existente del modelo; no cambia números ni flags históricos.

Guardar sin teléfono, fotografía o pago continúa permitido. No se cambian los
teléfonos de los encargados ni los servicios de cobro.

## Identidad del encargado

`Encargado.nombre_completo` pasa a ser un campo canónico de hasta 241 caracteres.
Los registros previos reciben exactamente `nombres + " " + apellidos`, la misma
representación utilizada anteriormente. Se conservan ambas columnas originales,
IDs y relaciones. Los nuevos nombres completos se almacenan sin dividir palabras
ni adjudicar nombres/apellidos; las columnas originales quedan vacías para esa
captura nueva. Los envíos anteriores con nombres y apellidos siguen siendo compatibles.

Se revisaron registro, búsqueda, relaciones, fichas, administración, correcciones,
reportes, comprobantes y eventos familiares. Las presentaciones que ya utilizaban
`nombre_completo` conservan su interfaz. Búsqueda y Admin consultan el campo canónico;
el formulario de corrección autorizado también lo ofrece. Las columnas originales
permanecen ocultas y deshabilitadas en ese formulario, evitando borrarlas al enviar.
El servicio conserva compatibilidad con propuestas antiguas de nombres/apellidos,
derivando y auditando el nombre completo cuando corresponde.

No se permite modificar el contacto compartido desde la inscripción. El flujo de
correcciones sigue rechazando cambios de contactos vinculados a otros expedientes
hasta disponer del procedimiento institucional de aislamiento. Las solicitudes
anteriores conservan su evidencia; un contexto pendiente anterior al nuevo catálogo
puede ser señalado como obsoleto y requerir revisión. La consulta institucional
encontró cero solicitudes pendientes durante esta etapa. No se alteran solicitudes.

## Búsqueda en el mismo campo

Al escribir al menos tres caracteres se consulta el endpoint existente, con demora
breve y resultados paginados de diez personas. No se descarga el catálogo completo.
Los resultados muestran nombre, teléfono y referencia de contacto para distinguir
homónimos. Flechas, Tab, Enter y Escape permiten operar las sugerencias con teclado.
El nombre puede registrarse manualmente sin JavaScript.

La selección conserva una firma ligada a actor, token del formulario, ID del
encargado y huella de sus datos. El servidor revalida autorización, disponibilidad,
firma y concordancia de los datos. Se reutiliza exactamente ese contacto y no se
actualiza silenciosamente. El parentesco se elige para cada estudiante.

Al editar el nombre se descarta inmediatamente la firma, se desbloquean y vacían
los teléfonos autocompletados y se indica que debe seleccionarse otra persona o
completarse un contacto nuevo. Las respuestas de búsquedas anteriores se descartan
si el usuario ya cambió el texto. Un token manipulado o un nombre discordante también
se rechaza en servidor, sin asociaciones parciales.

El modelo no contiene dirección propia del encargado. No se inventa ese dato ni
se reutiliza como dirección del estudiante. Se autocompletan los teléfonos existentes.
Las respuestas conservan `no-store`, los permisos y la redacción de rutas privadas.

## Ir arriba

El layout institucional incluye un componente único, sin añadirlo al login.
El botón circular utiliza azul `#101E3B`, icono blanco, foco amarillo y sombra discreta.
Aparece después de 400 px de desplazamiento; se oculta si ocuparía un campo o una
acción de envío, y al imprimir. El espacio inferior permite alcanzarlo al terminar
una página larga. Es operable con teclado, enfoca el contenido principal al volver
y respeta `prefers-reduced-motion`. Sin JavaScript permanece oculto.

## Migración y conservación

Se revisó el SQL de `estudiantes.0002_encargado_nombre_completo`: SQLite reconstruye
únicamente la tabla de encargados para añadir la columna; copia IDs y columnas
anteriores. Los cambios `blank=True` de nombres/apellidos no requieren SQL adicional.
La operación Python concatena el texto original, sin normalizarlo o separarlo.
No se añade un permiso, modelo, contacto o relación.

Antes de aplicar se creó un respaldo consistente con `sqlite3.Connection.backup()`,
origen de solo lectura y directorio de acceso local restringido:

```text
backups/csains03a-20261103-221759-41ae8c85/respaldo-previo.sqlite3
1.613.824 bytes
SHA-256: d9cf856d664827e27a79cc51ce0058e1d4f2db97688f12da458eae3a17e87b3f
```

Se verificaron esquema, filas, integridad y claves foráneas. Se ensayó la migración
en una copia privada antes de aplicarla a la institucional. La primera comprobación
del ensayo detectó el avance esperado de la secuencia de migraciones; la comparación
ajustada confirmó que todas las demás secuencias conservaban sus valores.

Después de revalidar las huellas del origen, respaldo, `.env` y medios, se aplicó
exclusivamente esa migración: **46 aplicadas**. Se compararon todas las columnas
anteriores contra el respaldo y los nombres completos contra su concatenación exacta.
Solo avanzaron el registro y contador de migraciones. Integridad `ok`, cero
infracciones de claves foráneas. No se restauró la base ni se modificaron jornadas,
pagos, tarifas, expedientes, permisos o archivos cargados.

La migración no ofrece reversión automática: eliminar el campo nuevo después de
crear contactos con nombre completo perdería información. El respaldo se conserva;
una eventual reversión requiere revisión explícita, no se ejecuta en esta etapa.

## Pruebas y Chrome

Se añaden exactamente cuatro pruebas agrupadas: teléfono visible/opcional y errores;
nombre compuesto manual y corrección auditada; homónimos y reutilización compartida;
selección inválida, identidad y conservación de relaciones. Las pruebas anteriores
permanecen sin modificar. Los datos ficticios y medios se generan solo en bases
aisladas con un control que impide conectar Django a SQLite principal.

Aprobaron 62 pruebas existentes de registro, modelos y correcciones en 8.265 s.
Las cuatro nuevas aprobaron en 3.095 s después de dotar a su actor ficticio del rol
de Secretaría necesario para solicitar correcciones. La verificación focalizada
final aprobó 45 pruebas de formulario, HTTP, correcciones y eventos en 26.535 s.

La suite integral final se ejecutó una sola vez: **408 pruebas aprobadas en
194.357 segundos**, sin fallos ni errores. Se conservan los 404 métodos anteriores
y se agregan cuatro. No hubo cambios funcionales después de esa ejecución.

La habilidad de navegador no tenía ejecutor disponible. El usuario autorizó
Chrome temporal automatizado; se utilizaron WSGI real, SQLite en memoria, cuentas
ficticias y perfil/medios temporales. Chrome 157.0.8103.38 verificó 1440, 1024, 390
y 320 px: sugerencias, homónimos, autocompletado, flechas/Enter, edición posterior,
teléfono visible, Ir arriba con movimiento reducido y ausencia de desbordamiento.
También se guardó mediante POST/CSRF un estudiante con encargado reutilizado y
teléfono propio, y otro nuevo sin teléfono ni JavaScript. No se duplicaron contactos.

Se corrigieron acentos dañados detectados en capturas y la posible superposición
del botón sobre campos; se repitió el recorrido y se inspeccionaron capturas finales
de escritorio y móvil. Los intentos iniciales de QA necesitaron reconectar Chrome,
completar los eventos de teclado y excluir de la comprobación de imágenes las
vistas previas vacías de cámara. No fueron fallos del servicio financiero.
El recorrido final no detectó errores JavaScript ni imágenes cargadas rotas.
No se declara una certificación completa de accesibilidad.

Chrome, servidor y perfil de ejecución quedaron cerrados. Capturas y resultados
permanecen excluidos en `tmp/csains03a/`. No se cambió el logotipo institucional.

## Estado y límites

`check`, `makemigrations --check --dry-run` y `migrate --plan` aprobaron: ningún
problema, cambio de modelo u operación pendiente. `git diff --check` aprobó.
La auditoría final comprobó 451 candidatos versionables y 429 archivos anteriores
intactos, incluidos todos los archivos de pruebas previos. El índice permanece
vacío. SQLite, `.env`, medios, respaldos y temporales continúan excluidos.

La huella final de SQLite coincide con la obtenida inmediatamente después de la
migración autorizada. La comparación contra el respaldo conserva todas las columnas
y filas anteriores, salvo el registro y secuencia de migraciones previstos. Los
nombres completos coinciden exactamente con los textos originales concatenados.
Integridad `ok`, cero infracciones de claves foráneas; `.env`, fotografías y logotipo
conservan sus huellas. Las pruebas y Chrome no alteraron la base institucional.

No se implementaron nuevos cobros, políticas de pago, CSA-INS-03B ni CSA-07.
CSA-INS-03A queda sin staging ni commit sobre `main`, HEAD `9147cf8`, para revisión.
No hubo push, despliegue ni `flush` institucional. El límite del diagnóstico SQLite
anterior permanece documentado en el informe de eventos; no se reinterpreta aquí.
