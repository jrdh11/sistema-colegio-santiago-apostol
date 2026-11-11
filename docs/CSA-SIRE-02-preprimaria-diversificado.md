# CSA-SIRE-02 — Antecedentes SIRE de Preprimaria y Diversificado 2026

Fecha: 10 de noviembre de 2026, America/Guatemala. PRE-04.5 se confirmó antes
de esta etapa en el commit local `9215316`, sin push. CSA-SIRE-02 se preparó
para un cierre local separado, sin despliegue.

## Fuentes y alcance

Se revisaron los PDF locales «PREPRIMARIA AL 02 DE FEBRERO DE 2026.pdf» y
«DIVERSIFICADO  AL 09 DE FEBRERO DE 2026.pdf»; el segundo nombre contiene dos
espacios antes de «AL». El primero tiene seis páginas y el segundo 24. Son
reportes impresos en febrero de 2026; no se afirma que representen la matrícula
definitiva del ciclo. El encabezado indica modalidad anual pero no escribe el
año del ciclo; el valor de procedencia **2026** responde a las fechas de
impresión y al alcance institucional solicitado. Ningún grado se convierte
automáticamente en oferta o inscripción de 2027.

| Fuente | Registros | Distribución por grado de 2026 | Código pendiente |
| --- | ---: | --- | ---: |
| Preprimaria | 22 | Párvulos 1: 1; Párvulos 2: 6; Párvulos 3: 15 | 1 |
| Diversificado | 184 | Cuarto: 71; Quinto: 87; Sexto: 26 | 0 |

Diversificado contiene cuatro carreras identificadas por sus códigos del
reporte: 269 (65), 064 (31), 182 (53) y 187 (35). Se conserva su nombre completo
tal como figura en cada sección; esos códigos y grados de 2026 no se asignan a
una oferta de 2027. Las 205 claves personales verificables de ambos PDF son
únicas y no coinciden con las 178 del XLSX anterior de Primaria y Básico.

## Extracción e importación

La misma pantalla administrativa SIRE admite ahora PDF con texto y tabla de
la disposición comprobada, además del XLSX anterior. La extracción usa PDFium
(`pypdfium2==5.14.0`), sin OCR. Cruza el orden de lectura con las posiciones
de código, apellidos, nombres, nacimiento y sexo; exige concordancia de las
filas. Detectó y reconstruyó cuatro nombres partidos entre líneas. Una quinta
fila parte un código marcado como pendiente: se conserva literalmente como
referencia de fuente, pero **no** se trata como código personal verificable ni
se vincula automáticamente a un expediente. Un formato o fila que no pueda
alinearse detiene la carga para revisión; no se adivinan valores.

El PDF se procesa en memoria y no se guarda. `ImportacionSIRE` conserva en la
base privada nombre y SHA-256 del archivo; cada `RegistroSIRE` conserva página
y número de fila del documento, además del nivel, grado, carrera si procede y
ciclo de procedencia. La vista previa y confirmación existentes se reutilizan.
La columna «Apellidos» de estos reportes no separa primer y segundo apellido:
los **206 registros** quedan con aviso no bloqueante y requieren confirmación
humana antes de vincularse durante una inscripción pagada. La fila con código
pendiente recibe además la incidencia por falta de clave verificable. No se
extraen números de documento de identificación ni datos de encargados.

## Ensayo y conservación

Se cargó primero el XLSX anterior de 178 registros y después ambos PDF mediante
la vista real, exclusivamente sobre SQLite compartida en memoria y medios
temporales. Resultado: **384 antecedentes**, cero omitidos, 383 códigos
verificables únicos y uno pendiente. Los PDF aportaron 22 y 184 registros,
respectivamente, todos sujetos a revisión de apellidos. Reconfirmar los lotes
y volver a subir el mismo PDF no duplicó registros. La búsqueda autenticada
encontró un antecedente y devolvió sus datos de 2026; la validación rechazó
usarlo sin confirmar los apellidos. Estudiantes, inscripciones, pagos y
movimientos de Caja conservaron sus conteos iniciales.

Los PDF y el XLSX reales permanecieron en Descargas. No se copiaron a Git,
SQLite institucional, PostgreSQL ni el VPS. Los guiones de inspección y sus
medios temporales están bajo `tmp/csasire02/`, excluido de Git; no contienen
una copia persistente de las fuentes. Las pruebas versionadas usan identidades
ficticias. No se requieren modelos ni migraciones nuevos. La 0017 y la 0018
de Pagos continúan preparadas, sin aplicar a SQLite principal.

## Verificaciones finales

El ensayo aislado comprobó los grados y las cuatro carreras, los 383 códigos
verificables únicos, la repetición sin duplicados y la ausencia de altas o
cobros. Aprobaron cuatro pruebas focalizadas con identidades ficticias;
`manage.py check`, `makemigrations --check --dry-run` y `git diff --check`
también aprobaron. Git sigue en `main`, HEAD `9215316`, con cinco commits
locales por delante de `origin/main`; los siete archivos de CSA-SIRE-02 estaban
sin staging ni commit al completar las pruebas. Los PDF, XLSX, SQLite,
`.env`, medios, respaldos y temporales permanecen fuera de Git. No hubo
push ni despliegue.
