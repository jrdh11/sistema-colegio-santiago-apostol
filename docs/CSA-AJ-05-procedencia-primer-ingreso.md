# CSA-AJ-05 — Procedencia y primer ingreso escolar

Fecha: 5 de noviembre de 2026, America/Guatemala.

## Cierre de la etapa anterior

Se confirmó `main`, HEAD inicial `dd17094`, y que las 19 rutas pendientes eran
exclusivamente de CSA-UX-02. Se revisaron navegación, permisos, documentación,
exclusiones y `git diff --check`. Sus tres pruebas focalizadas aprobaron con
SQLite en memoria. Se creó el commit local `ad25d35bea7de75685d2276f8c074c869ebeece6`,
`CSA-UX-02: reorganizacion de modulos`; dejó limpio el árbol antes de iniciar
esta etapa. No hubo push.

## Procedencia capturada

Prekínder no muestra preguntas de estudios o establecimiento anterior. Su
inscripción nueva queda clasificada como primer ingreso sin guardar un colegio
ficticio. Para Kínder, Preparatoria y Primero Primaria aparece **Es su primer
ingreso a un establecimiento educativo**. Marcada, registra explícitamente la
ausencia de estudios previos y oculta el origen externo. En los demás grados
esa opción no es válida; en el servidor se rechaza aunque se manipule el POST.

La casilla **Es traslado** está junto a **¿Estudió el año anterior en el Colegio
Santiago Apóstol?**. Pueden coexistir: un estudiante pudo cursar el año anterior
en CSA y comenzar el actual en otra escuela. En tal caso se conserva el origen
externo del ciclo actual y la procedencia de reingreso del año anterior. Primer
ingreso sin estudios no se combina con ellas. Sin declaración de primer ingreso,
no se inventan antecedentes: se requiere origen donde corresponde y los
requisitos indeterminables siguen pendientes de definición.

Secretaría ya no copia un código de traslado. Dirección o Coordinación conserva
la verificación previa sin matrícula. El servidor busca una autorización sin usar
que coincida exactamente con identidad, nacimiento, oferta y establecimiento;
exige una sola coincidencia, recupera su fecha y referencia originales y consume
la evidencia en la transacción del cobro. Una casilla por sí sola no habilita el
traslado. La verificación y el límite institucional del calendario se revalidan
antes de formalizar. El mecanismo anterior de código permanece en el servidor
para compatibilidad histórica, sin campo visible nuevo.

## Documentación, cobro y conservación

El checklist utiliza CSA-DOC-02. Para primer ingreso explícito de Kínder,
Preparatoria o Primero Primaria, la constancia de estudios anteriores no aplica;
el certificado de nacimiento y otros requisitos generales siguen según la
matriz. Reingresos y traslados conservan su contexto y las casillas físicas
**En poder del colegio**. La vista previa se actualiza al cambiar grado o
procedencia, sin recibir documentos ni crear registros. Los documentos sin
seleccionar no impiden pagar. Los registros históricos y listas anteriores no
se reescriben. La inscripción continúa exigiendo pago completo y una caja válida;
la confirmación documental comparte su transacción.

No cambian tarifas, pagos existentes, Caja General, becas, mora, retiros,
eventos, reportes financieros, comprobantes, fotografías, logo o permisos.
No se requieren modelos o migraciones nuevos. CSA-07 continúa pospuesta.

## Verificación

Cuatro pruebas nuevas cubren Prekínder, los tres grados con primer ingreso,
traslado con reingreso y autoridad previa, y documentos junto al cobro atómico.
Una preparación antigua que empleaba Prekínder como traslado utiliza ahora
Primero Primaria; conserva su comprobación de verificación y pago.

Las 19 pruebas focalizadas de procedencia, pago integrado, calendario y
documentación aprobaron con SQLite y medios aislados. Chrome temporal comprobó
las interacciones en 1440, 1024, 390 y 320 px contra WSGI y SQLite en memoria:
visibilidad por grado, casillas, origen externo, actualización documental,
ausencia de desbordamiento y recursos cargados rotos. Chrome, servidor y perfil
quedaron cerrados; la evidencia está excluida en `tmp/csaaj05/visual/`.

La primera ejecución integral encontró dos expectativas anteriores incompatibles
con la nueva regla de Prekínder y con la normalización histórica de una ficha
pendiente. Se conservó esta última para modalidades distintas del traslado y se
actualizó únicamente la expectativa documental de Prekínder. Los seis casos
focalizados afectados aprobaron. La ejecución integral sobre el código final
aprobó **440 pruebas en 123.514 segundos**: conserva 436 métodos anteriores y
añade cuatro. No hubo cambios funcionales posteriores.

`manage.py check` no detectó problemas; `makemigrations --check --dry-run` no
detectó cambios y `migrate --plan` no mostró operaciones. Se conservan las
**53 migraciones aplicadas**. `git diff --check` aprobó. Las pruebas usaron un
envoltorio que rechaza conexiones a SQLite principal; Chrome empleó otra base
exclusivamente en memoria y comprobó que SQLite y `.env` no cambiaron.

Git queda en `main`, HEAD `ad25d35`; CSA-AJ-05 sin staging ni commit, sin push.
SQLite, `.env`, medios privados, fotografías, logo cargado, respaldos y
temporales permanecen excluidos. Las verificaciones no abrieron caja ni
registraron pagos o estudiantes en la base principal.
