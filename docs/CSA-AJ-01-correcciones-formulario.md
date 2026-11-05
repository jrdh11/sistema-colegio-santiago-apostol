# CSA-AJ-01 — Correcciones de formulario y búsqueda

Fecha: 3 de noviembre de 2026, America/Guatemala.
Verificación de cierre: 4 de noviembre de 2026, America/Guatemala.

## Decisiones previas a simplificar procedencia

Se parte de `main`, HEAD `edf8f97`, árbol limpio, 414 métodos de prueba y 48
migraciones. Se preservan los registros existentes y las reglas financieras.

Al retirar las preguntas de grado anterior y Preparatoria, esos antecedentes
dejan de ser determinables. No se deducen por edad o grado: se conservarán como
desconocidos en las altas nuevas. La disponibilidad del código personal solo
puede afirmarse cuando existe un código efectivamente registrado; dejarlo vacío
no significa que el estudiante carezca de él. El motor CSA-DOC-02 mantendrá los
requisitos condicionales como Pendiente de definir requisito.

El reingreso procede exclusivamente de la opción visible de haber estudiado en
CSA. El establecimiento externo informado determina procedencia externa; ambos
campos vacíos representan primer ingreso sin establecimiento inventado. Ninguna
de estas condiciones permite omitir el límite de inscripción ordinaria: después
de la fecha configurada se requiere el traslado previamente verificado. Su código
permite recuperar fecha y confirmación administrativa de origen sin preguntar
nuevamente datos que ya verificó la autoridad. No se modifican historias previas.

Encargado no contiene dirección propia en el modelo actual. La dirección del
formulario pertenece al estudiante; copiar la de otro hijo falsearía ese dato.
Se autocompletan únicamente nombre y teléfonos disponibles, sin añadir campos
ni reutilizar direcciones de estudiantes distintos.

## Reproducción y causas

Se utilizó Chrome temporal con WSGI real, base en memoria y medios ficticios antes
de editar producto. Se reprodujo que escribir en el listado no actualizaba los
resultados: su script solo plegaba filtros. También se confirmó la ausencia de
Documentación necesaria en el formulario.

Se reprodujo específicamente que buscar `María` no encontraba `MARÍA` en SQLite.
La consulta anterior dependía de `icontains`, cuya comparación no normaliza esas
mayúsculas acentuadas. Ahora se normalizan letras acentuadas y mayúsculas en la
consulta SQL y en las palabras buscadas; se conservan nombres originales. No se
descarga ni recorre todo el catálogo en el navegador. Se mantiene la página de diez
resultados, los permisos y la selección firmada ligada al actor y formulario.

La cámara apareció y funcionó con los recursos actuales en un perfil limpio: no
se reprodujo su desaparición general ni se atribuye una causa no demostrada a la
instalación del usuario. El componente estaba oculto hasta ejecutar JavaScript.
Se hacen visibles Subir foto y Tomar foto; este último se habilita al conectar el
componente existente. Se versionan las referencias de scripts y estilos afectados
para evitar reutilizar versiones anteriores en caché. No se reimplementa la cámara.

Ir arriba ya existía en el layout compartido. Se ocultaba antes de 400 px y cuando
detectaba ciertos controles superpuestos. Se conserva un único componente, visible
desde 180 px de desplazamiento cuando hay espacio. Busca una posición libre hacia
arriba antes de ocultarse y evita botones, enlaces, etiquetas, barras de envío y
resúmenes. Respeta movimiento reducido y acceso por teclado. No se añade texto
visible ni otro botón por página. Los listados cortos que no se desplazan no lo
necesitan.

Durante la reproducción apareció un desbordamiento del comprobante consolidado
anterior a estos ajustes, provocado por contenido largo a 320 px. Queda fuera del
alcance: el usuario prohibió cambiar comprobantes. No se modificó su plantilla,
CSS ni cálculos. Las comprobaciones de ausencia de desbordamientos de esta etapa
corresponden al formulario, listado y ficha intervenidos.

## Captura, ficha y búsquedas

Se conservan getUserMedia bajo acción explícita, captura JPEG, vista previa,
repetición, confirmación y cancelación, liberación de cámara, límites del servidor,
nombre generado y almacenamiento privado. La fotografía sigue siendo opcional.
La revisión y los errores mantienen el archivo en memoria del formulario mediante
el mecanismo existente. Sin JavaScript sigue disponible la carga tradicional y
su aviso de reselección cuando sea necesaria.

La foto de la ficha es un enlace a la misma vista privada autorizada. JavaScript
lo mejora con un diálogo nativo, proporciones conservadas, cierre visible, Escape
y retorno del foco. No hay una ruta pública ni acceso directo a MEDIA. Sin
JavaScript el enlace continúa abriendo la fotografía autenticada.

El listado consulta su misma vista GET después de 300 ms sin escritura. Conserva
ciclo y filtros, vuelve a la primera página al cambiar criterios y actualiza
resultados, resumen y URL. La paginación usa los parámetros vigentes. Cancela
solicitudes anteriores y descarta respuestas obsoletas. Sin JavaScript permanecen
Buscar y la paginación GET; no se agregan filtros nuevos.

El encargado conserva un único campo de nombre. Las sugerencias admiten ratón,
flechas, Enter y Escape; rellenan nombre y teléfonos y preservan la firma interna.
Editar el nombre invalida la selección y desbloquea la captura manual. La
validación del servidor impide cambiar datos compartidos o asociar otra identidad
con la firma anterior. No se duplican contactos por cada hijo.

## Procedencia y documentación

Se retiran del formulario modalidad, grado anterior, Preparatoria y disponibilidad
del código. La interfaz conserva la pregunta de reingreso, establecimiento/tipo
externos y código de verificación de traslado. La modalidad y antecedentes nuevos
se normalizan en servidor; los valores antiguos enviados por un navegador no
pueden inventar antecedentes afirmativos. Un código personal realmente registrado
se conserva. La autoridad de traslado, identidad exacta y uso único del código
continúan validándose por los servicios existentes.

El formulario rechaza altas ordinarias después del 31 de marzo del ciclo, incluso
si se manipulan sus campos simplificados o falta esa fecha en la configuración.
También conserva la validación institucional de fechas y traslado. No se cambian
los servicios de pagos ni la regularización de expedientes históricos.

Documentación necesaria consulta `_requisitos_aplicables` y
`resolver_aplicabilidad` de CSA-DOC-02. Cambiar oferta o procedencia actualiza la
vista informativa, con consultas autenticadas limitadas a ese contexto. No copia
otro catálogo ni crea listas al consultar. El resumen servido tras revisar el
formulario también incluye documentación sin depender de JavaScript.

La lista distingue Por entregar, Por verificar en archivo, Pendiente de definir
requisito y No corresponde cuando existe evidencia suficiente. Primer ingreso
sin antecedentes determinados ya no convierte automáticamente documentos
condicionales en NO_APLICA. Se ajusta esa rama del motor; los antecedentes negativos
explícitos anteriores siguen admitiéndose y las listas históricas aplicadas no
se reescriben. La inscripción continúa cobrable con documentos pendientes.

Se retira Observaciones internas de la captura nueva y se ignoran valores
inyectados en ese campo. Las observaciones históricas siguen visibles en ficha;
no se eliminan observaciones de cobro ni motivos obligatorios de auditoría. Se
recortan ayudas repetidas del formulario, conservando fotografía, errores,
autorizaciones, efectivo, becas y traslados.

Los meses usan cinco columnas en escritorio amplio, tres en tableta y dos en
móvil. Se conservan Enero-Octubre, Todo el año, selección individual, cálculo
existente, validación de elegibilidad mensual en servidor y navegación por teclado.
No se modifica ningún importe, regla de cobro o módulo financiero.

## Verificación aislada

Se agregan cuatro métodos de prueba: fotografía privada y ampliación; buscadores
y encargado compartido; origen desconocido y límite; checklist sin escrituras y
confirmación íntegra. Se conservan los 414 anteriores. Se actualizan únicamente
las expectativas documentales de antecedentes desconocidos y la ausencia de
observaciones internas en altas nuevas, manteniendo sus métodos y comprobaciones
históricas. No se crea otra batería de pruebas heredadas o duplicadas.

Las once focalizadas finales aprobaron en 10.353 s. Durante la comprobación amplia
de 145 escenarios se detectó la expectativa antigua de observaciones; se corrigió
y su regresión está incluida entre las once finales. La preparación de la prueba
fotográfica se ajustó para cerrar su FileResponse antes de retirar medios
temporales; no se alteró el servicio de fotografía.

Chrome 157.0.8103.38 completó quince grupos de comprobaciones, con 1440, 1024, 390 y
320 px. Se operaron búsqueda progresiva, filtro de ciclo, resultado vacío,
autocompletado acentuado, selección por teclado, invalidación al editar, cámara
simulada, error conservando foto, ficha con imagen, ampliación/Escape, checklist,
cuadrícula, Ir arriba y registro sin JavaScript. Se inspeccionaron capturas.
No se detectaron errores JavaScript en el recorrido ni desbordamientos en las
pantallas intervenidas. No se declara certificación completa de accesibilidad.

El recorrido conservó cuatro inscripciones ficticias, un encargado compartido por
tres estudiantes, documentos pendientes, cuatro pagos de matrícula y trece
mensualidades: Q2,820.00 en exactamente 17 movimientos. Caja y reporte financiero
coincidieron. No hubo altas parciales, contactos duplicados ni dinero adicional por
el comprobante común. Los medios y el logotipo de QA fueron ficticios; Chrome,
perfil y servidor quedaron cerrados. Evidencia privada: `tmp/csaaj01/`.

## Conservación y cierre

La única suite integral final aprobó **418 pruebas en 162.611 s**, sin fallos ni
errores: conserva los 414 métodos anteriores y añade cuatro. No hubo cambios
funcionales posteriores. No se crean ni aplican migraciones. Las 48 existentes
siguen aplicadas, sin plan pendiente. `check`, `makemigrations --check --dry-run`,
`migrate --plan` y `git diff --check` aprobaron. Las pruebas utilizaron SQLite y
medios temporales con bloqueo de conexión a la base principal.

La auditoría confirmó intactas la huella de SQLite y las filas de sus 65 tablas,
`.env` y todos los medios respecto al inicio de la etapa. Integridad `ok`, cero
infracciones de claves foráneas. Revisó 469 candidatos sin secretos o archivos
privados; los 444 archivos anteriores fuera del alcance conservan sus huellas.
El índice permanece vacío. La base principal no se utiliza para pruebas.
No se requiere otro respaldo porque no hay escrituras ni migraciones; se conservan
los respaldos anteriores. Finanzas, permisos, tarifas, becas, mora, custodias,
comprobantes y migraciones quedan fuera de los cambios.

Git permanece en `main`, HEAD `edf8f97`, con CSA-AJ-01 sin staging ni commit. No se
ejecutan push, flush, despliegues, retiro, CSA-07 ni modificaciones de usuarios,
estudiantes o pagos existentes. El desbordamiento móvil del comprobante anterior
queda documentado para una etapa autorizada posterior.
