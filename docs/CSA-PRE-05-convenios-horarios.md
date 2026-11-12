# CSA-PRE-05 — Convenios 2027 y horarios académicos

Fecha: 10 de noviembre de 2026, America/Guatemala. Etapa local sin commit,
push, migración institucional ni acceso al VPS.

## Modelos Word y emisión

Se encontraron los cuatro DOCX y PDF de referencia en Descargas. Tres Word
se copiaron sin cambios a `assets/convenios/`; la copia de Diversificado recibió
únicamente el ajuste de tabla autorizado en CSA-PRE-05.1. Los originales de
Descargas no se modificaron. Los modelos están fuera de `static/` y sin ruta
pública. El generador modifica únicamente el XML de texto de cada
DOCX: fecha, encargado, CUI, estudiante, grado/carrera y horas. Conserva el
paquete de imágenes, membrete, estilos, márgenes, tablas, cláusulas y firmas.
Selecciona el archivo mediante el código de nivel de la oferta de una
inscripción formalizada de 2027 con pago completo vigente. Antes de convertir,
comprueba que una misma fila de la tabla Word contiene los importes históricos
de inscripción y mensualidad de esa matrícula;
no recalcula ni modifica tarifas.

En Diversificado la salida sustituye «CICLO BASICO AÑO ESCOLAR 2027» por
«NIVEL DIVERSIFICADO AÑO ESCOLAR 2027» y, solo en la cláusula PRIMERA,
«medio, ciclo básico» y «jornada matutina» por «Diversificado» y «jornada
vespertina». Las horas proceden de la configuración, inicialmente 13:30–18:00.
No se modificó ninguna tarifa ni cláusula adicional; el ajuste autorizado de
la tabla se documenta abajo.

La ficha enlaza la emisión y reimpresión privadas. La generación es POST con
CSRF; consultar el formulario es GET sin escrituras. Si falta CUI del encargado,
se pide confirmarlo antes de emitir. Un nuevo encargado puede aportarlo en la
inscripción; seleccionar uno existente nunca sobrescribe ese dato. Dirección o
Coordinación puede registrar por primera vez el CUI de un encargado existente
mediante ruta auditada. La corrección de un CUI ya registrado sigue requiriendo
un procedimiento institucional separado. El CUI se valida como 13 dígitos y
es único; no se deduce de nombres ni de teléfonos.
Las rutas de captura marcan el CUI como dato sensible para excluirlo de los
informes técnicos de error de Django.

`ConvenioEscolar` guarda en base privada el PDF definitivo, su SHA-256, la
huella del Word fuente, identidades, horario, fecha y actor. La relación uno a
uno evita emisiones duplicadas. Un cambio posterior de horario, nombre o CUI
no reescribe el PDF emitido. El acceso al PDF exige sesión y consulta
institucional de inscripción, restringida además a Dirección, Coordinación o
Secretaría. La respuesta usa `private, no-store` y no hay archivo bajo `media/`
ni URL pública. El PDF se convierte con LibreOffice headless en un directorio
temporal privado y se exige exactamente dos páginas de 612 × 936 puntos.

## Horarios

Los valores iniciales de 2027, si aún no existe ajuste registrado, son:

| Nivel | Jornada | Entrada | Salida |
| --- | --- | ---: | ---: |
| Preprimaria | Matutina | 07:50 | 12:00 |
| Primaria | Matutina | 07:20 | 12:10 |
| Básico | Matutina | 07:20 | 12:20 |
| Diversificado | Vespertina | 13:30 | 18:00 |

Dirección y Coordinación Académica usan el permiso institucional existente de
correcciones de inscripción. El servidor comprueba otra vez rol y permiso al
guardar; Secretaría, Docente y superusuario técnico sin nombramiento no
reciben esa facultad. La salida debe ser posterior a la entrada. La revisión
firmada y el bloqueo de ciclo impiden guardar un formulario obsoleto. Cada
cambio conserva actor, fecha, motivo, horas anteriores y nuevas en historial
inmutable. Ninguna consulta crea filas de configuración. Los convenios nuevos
leen el horario vigente; los emitidos conservan su instantánea.

## Migraciones y conservación

Se generaron `academico.0004` para horario e historial,
`estudiantes.0004` para CUI opcional y único, e `inscripciones.0006` para el
PDF inmutable. El SQL de SQLite se revisó: crea las tablas nuevas; la adición
de CUI reconstruye `Encargado` copiando todas sus columnas anteriores y
asignando `NULL` al campo nuevo. No hay operación de datos, cuenta, matrícula
ni pago ficticio. **No se aplicó ninguna migración a SQLite institucional.**
Las migraciones de Pagos 0017 y 0018 también siguen pendientes. Antes de
aplicar cualquier migración futura debe realizarse el respaldo consistente y
el ensayo sobre copia aislada, según el procedimiento institucional vigente.

## Pruebas y límite visual

Dieciocho pruebas focalizadas de convenios, inscripción pagada y configuración
académica aprobaron con SQLite y medios de prueba aislados. Cubren selección
de los cuatro Word, sustitución restringida del texto, importes presentes en
el modelo, CUI único, permisos, horario, versión, auditoría, emisión única,
reimpresión inmutable y ausencia de PDF parcial cuando falla la conversión.
La conversión se simuló solo en esas pruebas funcionales; no se usó como prueba
visual del PDF final. `manage.py check`, `makemigrations --check --dry-run` y
`git diff --check` aprobaron durante el desarrollo.

Los cuatro PDF **originales** se renderizaron e inspeccionaron: cada uno tiene
dos páginas tamaño oficio (612 × 936 pt), con membrete, tabla y firmas. Word
local abrió los cuatro DOCX generados con datos ficticios y calculó dos páginas
en cada uno. En los cuatro DOCX generados, `w:pgSz` conserva 12240 × 18720
twips (8.5 × 13 pulgadas) y todos los componentes del paquete distintos de
`word/document.xml` son idénticos al original. En la revisión inicial el
exportador PDF de Word quedó bloqueado incluso con un documento vacío;
LibreOffice y `pypdfium2` todavía no estaban disponibles. La verificación
posterior con el convertidor real y sus hallazgos visuales figuran al final.
La aplicación devuelve un error controlado si falta el convertidor o validador.

Los Word originales contienen el nombre de la Directora General y la dirección
institucional en el texto del convenio. No contienen nombres, CUI ni expedientes
de estudiantes o encargados reales; los datos ficticios de la comprobación
permanecen en `tmp/`, excluido de Git. Antes de un futuro commit debe decidirse
institucionalmente si esos datos de la representante pueden formar parte del
repositorio privado, pues conservar el modelo original también los conserva.

## CSA-PRE-05.1 — Tabla autorizada de Diversificado

La tabla original incluía Secretariado Bilingüe Español Inglés, Bachillerato
en Computación con orientación Científica y Diseño Gráfico. La copia usada por
el sistema contiene solo las once combinaciones disponibles de 2027:

| Grado y carrera | Inscripción | Mensualidad |
| --- | ---: | ---: |
| Cuarto: Perito Contador con Orientación en Computación; Perito en Administración de Empresas con Orientación en Computación; Magisterio Infantil Intercultural | Q365.00 | Q240.00 |
| Quinto y Sexto: las tres carreras anteriores | Q365.00 | Q265.00 |
| Cuarto y Quinto: Bachillerato en Ciencias Biológicas | Q390.00 | Q365.00 |

La columna de importes, todas las cláusulas y las partes restantes del paquete
Word son idénticas a la copia anterior. Se eliminó solo texto de la primera
columna y sus párrafos sobrantes. Mecánica Automotriz no figuraba en el modelo
y no se añadió. Word abrió la versión ficticia generada tras el ajuste y calculó
dos páginas oficio; la inspección posterior de su PDF se documenta abajo.

## Diferencia institucional pendiente

Los **cuatro modelos**, cláusula **SÉPTIMA. Retiro del estudiante**, dicen:
«El padre, madre o encargado podrá retirar al estudiante durante el ciclo
escolar 2027, debiendo notificarlo por escrito a la Dirección del Colegio
con al menos veinte (20) días de anticipación. Si el retiro se efectúa sin
previo aviso, se considerará activo el servicio, debiendo en ambos casos
cancelar la(s) colegiatura(s) no pagadas». El servicio actual permite un
retiro con fecha efectiva entre la formalización y el día presente, conserva
el mes del retiro y suspende las cuotas de los meses posteriores, sin exigir
veinte días de aviso. El convenio podría atribuir vigencia o cobros que la
aplicación no genera. Se propone que Dirección y asesoría institucional
acuerden si la cláusula debe describir esa política o si debe modificarse
formalmente el procedimiento de retiro antes de emitir convenios reales.

No se alteraron las cláusulas originales, las tarifas, la oferta ni las reglas
de retiro por esta revisión.

## Intento inicial de PDF en Windows — 11/11/2026

El mecanismo efectivo usa `preparar_docx()` y luego `convertir_pdf()`, que
requiere `soffice`/LibreOffice en `PATH` y `pypdfium2` para validar páginas y
tamaño. No se encontró LibreOffice en `PATH`, Program Files, AppData Local ni
Descargas; el entorno virtual actual tampoco contiene `pypdfium2` (sí está
declarado en `requirements.txt`). Word y Chrome locales no sustituyen este
convertidor del sistema.

Con nombres y CUI ficticios se ejecutaron ambas funciones reales para
Preprimaria, Primaria, Básico y Diversificado. Los cuatro DOCX pasaron la
validación de importes y conservaron exactamente el texto de la cláusula
SÉPTIMA frente a sus Word originales. Los cuatro intentos de PDF se detuvieron
en la ausencia de LibreOffice y devolvieron el error controlado; **no se generó
ningún PDF** y, por tanto, no se verificaron visualmente páginas, tipografía,
firmas ni cortes del resultado final. Evidencia excluida de Git:
`tmp/csapre05/qa/intento-*.docx` y `tmp/csapre05/qa/intentos-pdf.json`.

Este bloqueo quedó superado en la verificación posterior descrita abajo. No
se aplicaron migraciones ni se escribieron datos en SQLite institucional.

## Verificación posterior con convertidor real — 11/11/2026

LibreOffice 26.8.2.2 está instalado en `C:\Program Files\LibreOffice\program` y
`pypdfium2` 5.15.2 en `.venv`. La ruta de LibreOffice se añadió únicamente al
`PATH` del proceso de prueba. Con `preparar_docx()` y `convertir_pdf()` reales,
sin cuentas ni matrícula en la base, se generaron cuatro PDF con nombres y CUI
ficticios en `tmp/csapre05/qa/intento-*.pdf`.

| Nivel | Páginas | Tamaño por página | Resultado |
| --- | ---: | --- | --- |
| Preprimaria | 2 | 612 × 936 pt, oficio | Texto, tabla y firmas legibles |
| Primaria | 2 | 612 × 936 pt, oficio | Título de QUINTA dividido entre folios |
| Básico | 2 | 612 × 936 pt, oficio | «QUINTA.» aislado al final del primer folio |
| Diversificado | 2 | 612 × 936 pt, oficio | Tabla de once ofertas sin desbordamiento |

Se renderizaron e inspeccionaron las ocho páginas PNG en
`tmp/csapre05/qa/rendered/`. En todas se ven membrete, tipografía Arial y
Modern Regular, datos ficticios, horario, tabla completa y espacios de firmas.
El PDF original exportado por Word indica Arial 12.96 pt para el cuerpo;
LibreOffice registra 13 pt, conforme al mismo estilo Word. El texto de la
cláusula SÉPTIMA extraído del PDF coincide con el original de cada DOCX tras
normalizar espacios. Los encabezados de PRIMERA a DÉCIMA aparecen en los
cuatro PDF. Ningún carácter extraído se ubica fuera del papel.

Los cortes de título en Primaria y Básico son defectos de composición: los
datos personalizados ocupan más líneas que los espacios vacíos del modelo;
las cláusulas comparten un párrafo largo y el salto natural de página atraviesa
el encabezado QUINTA. No se perdió texto ni se superpusieron tablas o firmas.
No se alteraron cláusulas, tarifas, horarios o modelos Word en esta revisión.
La impresión física no se ensayó; los PDF se abrieron y renderizaron con
PDFium. La evidencia JSON está en `tmp/csapre05/qa/verificacion-pdf.json` y
`tmp/csapre05/qa/fuentes-pdf.json`, excluida de Git.

## CSA-PRE-05.2 — Membrete institucional completo

Los cuatro Word originales ya contenían «Colegio Santiago Apóstol» en un
cuadro gráfico duplicado para DrawingML y VML. En Preprimaria, Primaria y
Básico está en `word/document.xml`; en Diversificado, en `word/header1.xml`.
La sustitución de Modern No. 20 por otra fuente en LibreOffice podía recortar
el nombre dentro del cuadro, aunque el texto fuente estaba completo.

Se generó `assets/convenios/membrete-modern20.png` con la fuente Modern No. 20
instalada en Windows, fondo transparente, azul original `#000066` y 600 ppp.
En cada modelo, la imagen reemplaza únicamente el cuadro de texto del nombre
dentro del mismo grupo gráfico. Se actualizó también la alternativa VML con
una imagen, sin cuadro de texto superpuesto. Permanecen el escudo, la línea
amarilla, las dimensiones y la posición del grupo. No se distribuye el TTF.
El cotejo de los paquetes Word confirmó que los únicos cambios internos son
el elemento del nombre, su relación de imagen y el PNG incorporado; todos los
demás componentes y textos contractuales, incluida la cláusula SÉPTIMA, son
idénticos a los anteriores.

Con `preparar_docx()` y `convertir_pdf()` reales se generaron ocho convenios
ficticios: cuatro con nombres normales y cuatro con nombres largos. Los ocho
PDF tienen exactamente dos páginas de 612 × 936 puntos. Se renderizaron e
inspeccionaron sus dieciséis páginas: el nombre completo se ve con escudo y
línea alineados, sin duplicados, recortes ni desplazamiento de tablas, títulos
o firmas. En Diversificado el encabezado aparece completo también en el
segundo folio. Los datos, horarios, tarifas y diez cláusulas se verificaron;
la SÉPTIMA conserva su texto. Evidencia excluida de Git en
`tmp/csapre05/qa/` (PDF y PNG). La conversión se comprobó en Windows con
LibreOffice local; no se accedió al VPS ni se aplicaron migraciones.

## Corrección de paginación — 11/11/2026

La cláusula QUINTA de Primaria y Básico no tiene un párrafo independiente:
las diez cláusulas comparten un párrafo largo en cada Word original. Aplicar
«conservar con el siguiente» a ese párrafo afectaría a todas las cláusulas.
El generador une solamente «QUINTA.», «Actividades religiosas.» y la primera
palabra de su contenido mediante espacios inseparables en sus nodos de texto
Word. Así impide un salto de página dentro del encabezado sin cambiar sus
estilos, el texto visible, las tarifas ni los modelos institucionales.

Se regeneraron con `preparar_docx()` y `convertir_pdf()` reales los cuatro
convenios con datos ficticios habituales y otra vez con nombres ficticios
largos. Los ocho PDF tienen **dos páginas de 612 × 936 pt**. Se renderizaron
e inspeccionaron visualmente los dieciséis folios: ningún título de cláusula
queda aislado entre páginas; el texto, las tablas y las firmas permanecen
legibles y dentro del papel. La cláusula SÉPTIMA coincide con el Word fuente
en ambas series. La prueba focalizada del generador ahora comprueba los
espacios inseparables en Primaria y Básico. Los PDF y PNG ficticios están en
`tmp/csapre05/qa/`, excluido de Git. No se ensayó impresión física.
Las cuatro pruebas focalizadas de convenios y horarios aprobaron con SQLite
aislada; `manage.py check`, `makemigrations --check --dry-run` y
`git diff --check` aprobaron. No se aplicaron migraciones ni se creó commit.
