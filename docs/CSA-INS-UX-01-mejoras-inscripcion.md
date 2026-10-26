# CSA-INS-UX-01 — Mejoras operativas del formulario de inscripción

Fecha: 26 de octubre de 2026, America/Guatemala.

Se incorporan advertencia inicial de Caja General, búsqueda y reutilización de
encargados y captura fotográfica opcional. Las operaciones de prueba utilizan
exclusivamente SQLite aislada y medios temporales. No se modifican datos reales.

## 1. Revisión y versionado previo

Se confirmó el directorio CSA, rama `main` y HEAD inicial `3082678`. Las nueve
rutas pendientes correspondían a la corrección OPS-I01. Se revisaron diferencias,
exclusiones y candidatos sin secretos ni datos privados. Aprobaron las seis
pruebas focalizadas de historial de conciliaciones y relevos en 4.832 segundos;
modelos sin cambios y plan de migraciones vacío.

Se creó únicamente el commit local autorizado:

```text
cf7155b — CSA-OPS-01.1: correccion de conciliaciones en reporte de caja
```

Contiene exactamente las nueve rutas revisadas y dejó limpio el árbol antes de
esta etapa. No incluye SQLite, `.env`, fotografías, logo cargado, respaldos o
evidencia temporal. No se realizó push.

## 2. Advertencia de caja y conservación del formulario

Antes de los datos personales se consulta la jornada real. Una caja cerrada,
una jornada de otra fecha o una jornada EN_ARQUEO muestran orientación distinta.
Una jornada abierta y vigente no muestra advertencia de cierre. Las personas
habilitadas para apertura reciben el enlace **Abrir caja (otra pestaña)** cuando
no existe jornada activa. Quienes solo pueden consultar reciben acceso a Caja
General; no se les ofrece apertura. El enlace no ejecuta una apertura por GET.

Siempre puede guardarse una preinscripción sin pago. El formulario mantiene sus
campos y permite abrir la caja en otra pestaña para luego confirmar el cobro.
La advertencia es informativa: los servicios existentes vuelven a validar la
jornada dentro de la operación transaccional. Se verificó el rechazo íntegro
cuando la caja pasa a arqueo durante el llenado, tanto en registro compuesto como
en el primer abono desde una ficha. No se modificaron servicios financieros.

Con JavaScript y fotografía seleccionada, el POST utiliza el mismo formulario y
CSRF. Ante errores muestra la respuesta validada del servidor y conserva campos,
selección de encargado y archivo en memoria. La advertencia de caja se actualiza
con esa respuesta. Un fallo de red conserva el token para un reenvío idempotente.
No se emplea almacenamiento persistente del navegador. Sin JavaScript se mantiene
el POST tradicional; tras un error el navegador exige seleccionar de nuevo el
archivo y la pantalla lo explica.

## 3. Encargados compartidos

El modelo existente ya permite que un encargado se relacione con varios
estudiantes. No fue necesario modificar relaciones ni crear migraciones.

**Buscar encargado registrado** busca por palabras del nombre/apellidos o
fragmentos de teléfonos. Requiere al menos tres caracteres; devuelve diez
resultados por página, con paginación limitada. Solo busca contactos vinculados
a expedientes institucionales. No descarga el catálogo completo ni devuelve
DPI, dirección, expedientes o información financiera.

Seleccionar un resultado completa nombres y teléfonos y los presenta como datos
compartidos de solo lectura. La relación con el nuevo estudiante debe elegirse
expresamente: no se copia ni se deduce parentesco. **Cambiar selección o registrar
nuevo** permite elegir otro contacto o introducir uno nuevo.

Consulta y asociación requieren conjuntamente los permisos existentes de consultar
inscripciones y registrar preinscripciones, con cuenta activa y contraseña inicial
actualizada. Se reconsulta la cuenta, sin confiar en permisos almacenados en el
navegador. Las cuentas técnicas no obtienen esta operación. No se añaden permisos.

La selección firmada vincula identificador interno, actor, token del formulario,
fecha y huella de los datos compartidos. Expira en dos horas. Tanto formulario
como servicio validan selección, permisos, pertenencia al conjunto autorizado y
datos vigentes; un ID arbitrario o una firma de otro formulario no bastan. Los
cambios de un contacto obligan a buscarlo nuevamente. La vinculación se registra
en la misma transacción que la inscripción, cuyo usuario, fecha y token conservan
la trazabilidad. Reenviar no crea otro contacto o estudiante.

No se actualizan silenciosamente los datos compartidos. El procedimiento de
correcciones existente se conserva; actualmente rechaza modificar un contacto
vinculado a otros expedientes hasta contar con un proceso autorizado de aislamiento.
La pantalla informa esta limitación. Con JavaScript deshabilitado sigue disponible
el registro manual de un encargado nuevo; la búsqueda interactiva requiere JavaScript.

## 4. Fotografía por cámara o archivo

Se conserva el campo de archivo JPEG/PNG opcional y se añaden **Subir fotografía**
y **Tomar foto**. La cámara solo se solicita mediante una acción explícita. Usa
`getUserMedia`, preferencia frontal y ningún audio, biblioteca externa o biometría.
Permite capturar, repetir, confirmar o cancelar; muestra vista previa y detiene
las pistas después de capturar, al cancelar, ocultar la página o abandonarla.
Una petición de permiso que termine después de cancelar también libera sus pistas.

Se requiere HTTPS o localhost. Permiso denegado, cámara ausente, cámara ocupada o
navegador incompatible muestran instrucciones y conservan la carga tradicional.
La captura usa proporciones originales, hasta 1280 px en su lado mayor, JPEG de
calidad 0.88, `Blob` y `File`. No guarda base64 en formularios, sesiones o SQLite.
Los objetos URL son temporales y se liberan; no se guarda la foto por capturarla.

El servidor conserva el proceso existente: hasta 5 MiB, formatos y dimensiones
validados, reconstrucción sin metadatos, nombre generado y almacenamiento privado.
La imagen se guarda al confirmar el registro; errores transaccionales conservan
la compensación de archivos nuevos. No se abre una ruta pública ni se exige foto
para preinscribir o cobrar. La consulta privada de fotos mantiene su autorización.

## 5. Verificaciones

Se añadieron exactamente seis pruebas agrupadas: aviso y acceso autorizado;
preinscripción sin caja; cambio de caja durante el registro y primer abono;
encargado compartido e idempotencia; búsqueda/asociación protegidas y paginación;
foto validada y privada con inscripción y pago. Las 360 pruebas anteriores
permanecen intactas. Aprobaron 63 pruebas previas de HTTP/seguridad en 12.329 s,
las seis nuevas en 3.575 s y las catorce de mejoras y pagos en 8.087 s.

La herramienta integrada de navegador no ofrecía ejecutor utilizable; se revisaron
sus instrucciones y se utilizó Chrome local con perfil propio temporal y WSGI real.
Se completaron veinte comprobaciones de presentación y cuatro recorridos HTTP con
CSRF, en 1440, 1024, 390 y 320 px. Se inspeccionaron capturas de escritorio y móvil.
No se detectaron desbordamientos, IDs duplicados, recursos/imágenes rotos o errores
JavaScript. No se declara una certificación completa de accesibilidad.

Chrome utilizó su dispositivo de vídeo ficticio para la captura real de `File`,
repetición, cancelación y liberación de pistas; también se verificó denegación real
del permiso del navegador. Ausencia de dispositivo y contexto inseguro se simularon
para comprobar los mensajes. No se declara prueba de una webcam física concreta.
Se verificaron autocompletado, parentesco sin asumir, foto conservada ante error,
encargado compartido, cobro con caja abierta, rechazo al pasar a arqueo, guardado
posterior sin pago y carga de archivo desde formulario sin mejoras JavaScript.

La evidencia privada queda excluida en `tmp/csainsux01/visual/`. La conexión de QA
impide acceder a SQLite principal. Servidor, Chrome y perfil de la revisión final
quedaron cerrados; imágenes y registros ficticios permanecieron aislados.

## 6. Migraciones, conservación y Git

No se crean modelos, migraciones, dependencias o permisos. Se mantienen 37
migraciones aplicadas. Las comprobaciones `check`, `makemigrations --check --dry-run`
y `migrate --plan` aprobaron sin problemas ni operaciones pendientes. No se
aplicaron migraciones ni se necesitó otro respaldo: no hubo escrituras reales.

Los cambios de esta etapa quedan sin commit, sin preparar archivos y sin push,
en `main`, HEAD `cf7155b`. Se conservan las políticas de cobro, las tarifas, la
configuración documental, los expedientes existentes, custodias y logotipo.
La jornada anterior resuelta manualmente por el usuario no se restaura ni modifica.

Pendientes: comprobar la cámara física y permisos del navegador en los equipos
que utilizará el colegio; fuera de localhost se necesita HTTPS. Las correcciones
de contactos compartidos continúan sujetas al procedimiento institucional. CSA-07
permanece pospuesta.

### Cierre de la verificación

La suite integral se ejecutó **una sola vez** al finalizar: **366 pruebas
aprobadas en 103.127 segundos**, conservando las 360 anteriores y añadiendo seis.

La auditoría confirmó huellas intactas de SQLite principal, `.env` y logotipo,
y las mismas filas en las **50 tablas**. Integridad `ok`, cero infracciones de
claves foráneas. Se conservaron 372 archivos anteriores fuera del alcance y todos
los métodos de prueba previos. Se revisaron 385 candidatos sin secretos o archivos
privados; `git diff --check` aprobó y el índice permanece vacío. Se mantienen seis
archivos modificados y siete nuevos para revisión de esta etapa. No hubo escrituras
sobre la jornada institucional resuelta por el usuario ni sobre cuentas o finanzas.
