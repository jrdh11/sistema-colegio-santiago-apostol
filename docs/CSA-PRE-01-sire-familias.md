# CSA-PRE-01 — Base de matrícula, SIRE y familias

Fecha: 7 de noviembre de 2026, America/Guatemala.

Etapa local sin commit, push ni despliegue. `main` partía de `009d950`:
CSA-PROD-01 ya estaba confirmada y publicada. No se accedió al VPS.

## Apellidos y parentescos

La inscripción pide nombres, primer apellido y segundo apellido. Cada apellido
admite varias palabras; el servidor concatena los dos campos verificados para
conservar `apellidos` y `nombre_completo` en fichas, búsqueda y comprobantes.
Los expedientes anteriores mantienen íntegro su texto original en `apellidos`;
la migración no lo reparte. `apellidos_pendientes_revision` los señala y la
corrección académica auditada permite fijar primer y segundo apellido sin
perder la cadena histórica de la solicitud. Los campos estructurados del
encargado se preparan vacíos; su `nombre_completo` y su búsqueda siguen siendo
la fuente actual. No se deducen nombres o apellidos de ese texto libre.

Se agregan Abuelo(a), Tío(a), Hermano(a) y Primo(a). Padre, Madre y Otro
encargado se conservan. Solo Otro exige especificación.

## Familias explícitas y eventos

`Familia` es independiente de `Encargado`. `FamiliaEstudiante` fija la familia
de un estudiante en un ciclo; una restricción impide dos familias en el mismo
ciclo. `FamiliaEncargado` admite varios responsables por familia y uno por
varias familias. La inscripción crea una familia independiente por defecto.
Tras seleccionar un encargado registrado, ofrece únicamente sus familias,
con miembros visibles para distinguir hermanos; Secretaría elige una o deja
la opción nueva. No se agrupa por apellidos, dirección ni identidad del
responsable. La selección se revalida en servidor y se guarda en la misma
transacción que matrícula y cobro. Dirección o Coordinación puede vincular
explícitamente otro encargado, o asignar familia a un expediente histórico
que aún no la tenga. No se reagrupan automáticamente los anteriores.

Los eventos nuevos ofrecen modalidad **Por familia**: una solicitud por
`Evento` y `Familia`, usando los vínculos del ciclo y guardando la familia
original en el participante. Una familia con tres hijos produce una sola
invitación y un solo aporte. Si falta una familia explícita, la vista previa
bloquea publicación para revisión. La modalidad histórica por encargado y
sus solicitudes, pagos y comprobantes quedan intactos. No se recalculan
obligaciones voluntarias ni se crean cobros al asignar una familia.

## Precarga SIRE 2026

Una autoridad académica autorizada sube en privado un XLSX de una hoja,
máximo 5 MiB, 3000 filas y 40 columnas. No se conserva el binario. Se
registran nombre, SHA-256, actor y fecha. La correspondencia de columnas es
explícita; la vista previa muestra 25 filas, omisiones por código duplicado
e incidencias. La confirmación POST crea solo `RegistroSIRE` de precarga.
Los incompletos permanecen con incidencias, sin generar expedientes inválidos.
Un código ya presente en un expediente o precarga se omite. Sin código no se
vincula automáticamente. La confirmación repetida no duplica registros.

El formulario consulta, con sesión autorizada y hasta diez coincidencias,
antecedentes y expedientes existentes. Un expediente existente abre su ficha
de reutilización. El antecedente con código y fecha permite selección firmada
para actor y formulario; el servidor compara los datos identificables. Cambiar
el nombre o código invalida la selección. Los campos faltantes se completan
manualmente. El antecedente solo se vincula al expediente dentro de la
transacción de inscripción pagada; un error revierte también ese vínculo.
La consulta y la precarga no crean matrícula 2027, documentos confirmados,
usuarios, pagos ni movimientos.

Sin un archivo oficial de muestra no se presume el orden, contenido o formato
de columnas SIRE ni la autenticidad del origen. Los PDF se rechazan hasta
disponer de una extracción tabular comprobable; no se ejecuta OCR. Si Excel
convirtió un código con ceros iniciales en número, el operador debe revisarlo
antes de importarlo; el sistema no reconstruye dígitos perdidos.

## Migraciones y conservación

`estudiantes.0003` agrega campos de apellidos, parentescos, familias y
precarga. `pagos.0015` agrega el vínculo familiar opcional y conserva la
modalidad anterior. El SQL de SQLite reconstruye tablas afectadas copiando
sus columnas anteriores. No hay migraciones de datos ni agrupación automática.
El respaldo consistente previo, excluido de Git, es
`backups/csa-pre-01-20261107-233015.sqlite3`, SHA-256
`a1463faa574bd6d8b4ebec6c3c1a5f566879c3b8b6133dc78311e22baf4cf2f3`.
Las 66 tablas iniciales coincidieron por fila con la base principal; integridad
correcta y cero claves foráneas huérfanas. Un ensayo en copia aplicó ambas
migraciones y conservó las 65 tablas de datos anteriores verificadas.

Las pruebas usan SQLite aislada y datos ficticios. No se importó un archivo
SIRE real, no se cambiaron pagos, caja, tarifas, documentos ni fotografías, y
no se modificó PostgreSQL o el VPS. Tras comprobar que las 66 tablas del
respaldo coincidían por fila con la base principal, se aplicaron solamente
`estudiantes.0003` y `pagos.0015` a SQLite local. Quedan **55 migraciones
aplicadas**. El cotejo posterior preservó las filas y columnas anteriores de
62 tablas de datos, incluidas personas, matrículas, solicitudes, pagos y caja;
las cinco tablas nuevas permanecen vacías. Integridad `ok` y cero claves
foráneas huérfanas. Los permisos nativos de los modelos nuevos se crean sin
asignarlos a usuarios o grupos. Las asignaciones anteriores no cambiaron.

## Verificación final

Cinco pruebas nuevas comprueban apellidos compuestos e históricos, cuatro
parentescos, familias separadas y compartidas, solicitudes por familia,
vinculación autorizada, XLSX con duplicados e incompletos, búsqueda privada
y selección SIRE asociada solo después del cobro. Las 18 focalizadas de
integración, eventos y precarga y las 18 focalizadas de correcciones y
formulario aprobaron durante el desarrollo. La **única suite integral final**
aprobó **447 pruebas en 227.732 segundos**: 442 anteriores y cinco nuevas.

`manage.py check` sin incidencias; `makemigrations --check --dry-run` sin
cambios; `migrate --plan` sin operaciones tras aplicar las dos migraciones.
`git diff --check` aprobó. Git queda en `main`, HEAD `009d950`, con
CSA-PRE-01 sin staging ni commit, sin push. SQLite, `.env`, medios, fotografías,
respaldos y temporales siguen excluidos. No se realizaron importaciones de
datos reales ni operaciones en PostgreSQL o el VPS.

## CSA-PRE-01.1 — Compatibilidad con el XLSX SIRE 2026

El archivo recibido posteriormente contiene 178 antecedentes: 108 de Primaria
y 70 de Básico, repartidos en nueve grados. Sus códigos personales son únicos;
los 178 registros tienen nombres, apellidos, fecha de nacimiento, sexo, nivel y
grado de 2026. La columna de apellidos no identifica el límite entre primer y
segundo apellido. Por ello, los 178 son precargables con la incidencia no
bloqueante **apellidos originales sin división verificada**; no se deduce ni
reescribe esa división. La columna «Página PDF» no se usa como dato académico.

El mapeo admite nivel y grado de 2026 como antecedentes, sin convertirlos en
oferta o matrícula de 2027. Al seleccionar un antecedente, Secretaría confirma
los apellidos estructurados; el servidor exige que juntos reproduzcan el texto
original antes de vincularlo al expediente. La búsqueda presenta el grado de
2026 para distinguir coincidencias. La confirmación se mantiene firmada y
ligada al actor y al formulario.

Un ensayo HTTP con CSRF, SQLite y medios temporales importó 178 antecedentes,
omitió cero, detectó las 178 incidencias indicadas y rechazó la reimportación
duplicada. La búsqueda recuperó un antecedente y su selección se validó; sin
apellidos confirmados se rechazó. Quedaron en cero estudiantes, matrículas,
pagos y movimientos. Tres pruebas focalizadas con datos ficticios aprobaron;
`check`, `makemigrations --check --dry-run` y `git diff --check` aprobaron.
No se importó el XLSX a SQLite principal ni a PostgreSQL y no se incluyó el
archivo en Git. No se hizo una revisión visual en navegador porque el control
de navegador no estuvo disponible en esta sesión.
