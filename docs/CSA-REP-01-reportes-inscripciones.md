# CSA-REP-01 — Reportes administrativos de inscripciones

Fecha: 17 de octubre de 2026, America/Guatemala.

Reportes de lectura con filtros académicos y documentales, resumen de estudiantes,
distribuciones, Excel e impresión institucional. No se modifican expedientes,
matrículas, pagos, caja, permisos ni configuración del logotipo. CSA-07 continúa
pospuesta. Esta etapa queda sin commit para revisión.

## 1. Cierre de la etapa anterior

Se confirmó el directorio CSA, rama `main` y HEAD inicial `8064b96`. Las 24 rutas
pendientes correspondían exclusivamente a CSA-05.4.2. Se revisaron sus diferencias,
exclusiones y contenido privado. Las 21 pruebas focalizadas de custodia, caja y
denominaciones aprobaron en 26.838 segundos. Las comprobaciones iniciales de Django,
modelos y migraciones no detectaron problemas.

Se creó únicamente el commit local autorizado del estado anterior:

```text
be1acaa126c1eb13987a12957fb11da581f3e499
CSA-05.4.2: controles intermedios y entrega de custodia
```

Contiene las 24 rutas revisadas y dejó limpio el árbol antes de implementar los
reportes. No contiene SQLite, `.env`, logotipo cargado, fotografías o respaldos.
No se realizó push.

## 2. Consulta, filtros y cifras

La navegación institucional incorpora **Reportes de inscripciones**, en
`/inscripciones/reportes/`. Conserva búsqueda por nombre, código personal y
expediente; permite combinar ciclo, jornada, nivel, carrera, grado, matrícula y
documentación. Inicialmente selecciona 2027; se puede elegir otro ciclo o todos.
Los filtros permanecen en los parámetros GET y la paginación muestra 25 registros.
Una entrada inválida muestra errores; no produce una exportación sin filtrar.

Cada fila representa una inscripción y su ciclo. El resumen cuenta estudiantes
distintos y muestra preinscritos, inscritos y, cuando corresponda, anulados o
matrículas para revisión. Las distribuciones por jornada, nivel, grado y carrera
proceden exactamente del mismo conjunto filtrado. Grados homónimos de niveles
distintos permanecen separados. La distribución por carrera aparece cuando hay
matrículas de carreras en el conjunto consultado.

Las relaciones de documentos y pagos se comprueban mediante subconsultas, sin
multiplicar las filas. Al consultar varios ciclos, una persona puede aparecer en
varias matrículas y pertenecer a más de una categoría: los totales distintos de
categorías no necesariamente se suman como un total de personas.

Una matrícula marcada `INSCRITO` sin pago de inscripción confirmado vigente se
presenta como **Revisar matrícula** y no cuenta como formalizada. Un pago revertido
no es respaldo vigente. El reporte conserva el estado almacenado y no intenta
repararlo. `PREINSCRITO` e `INSCRITO` mantienen su distinción institucional.

El estado documental respeta la lista y contexto aplicados: **Sin configurar**,
**Pendiente** o **Completa**. Lista vacía, contexto académico distinto o requisitos
obligatorios pendientes no producen una falsa condición de expediente completo.
Se conserva la independencia entre documentación y formalización financiera.

## 3. Acceso y datos incluidos

Dirección, Coordinación Académica y Secretaría requieren rol institucional real,
cuenta activa, cambio inicial de contraseña completado y
`usuarios.consultar_inscripciones`. Consulta, Excel e impresión repiten la
autorización del servidor contra la cuenta actual. Docente no tiene acceso general,
incluso si recibe aisladamente ese permiso. La cuenta técnica conserva sus
facultades de Admin y no sustituye un rol institucional en estos reportes.

No se añaden permisos ni se ejecuta `configurar_roles`. Las columnas son:
expediente, estudiante, ciclo, jornada, nivel, carrera, grado, matrícula y
documentación. La consulta recupera solamente los campos necesarios; no exporta
DPI, teléfonos, domicilio, encargados, fotografías, archivos o detalle financiero.

Las tres rutas solo admiten GET. Las respuestas privadas usan `no-store` y las
rutas y búsquedas quedan cubiertas por la redacción existente de logs. Consultar
o exportar no genera listas, pagos, sesiones nuevas de aplicación ni otros datos.

## 4. Excel e impresión

`/inscripciones/reportes/excel/` entrega un `.xlsx` del conjunto completo filtrado,
independientemente de la página consultada. Incluye identidad institucional,
generación local, filtros, cantidad de registros, resumen y columnas autorizadas.
Conserva acentos, fechas y cantidades tipadas, anchos, ajuste de texto, filtros de
hoja, encabezados inmovilizados y filas alternas. Todo texto se escribe como literal,
incluidos valores que comienzan por `=`, `+`, `-`, `@`, tabulaciones o parecen
errores Excel; no se crean fórmulas ni enlaces ejecutables desde los datos.

Se incorporaron `openpyxl==3.1.5` y su dependencia `et_xmlfile==2.0.0` a
`requirements.txt`. No estaban instaladas inicialmente. La exportación comprueba
el límite de filas de Excel y solicita acotar filtros si se supera.

`/inscripciones/reportes/imprimir/` reúne todo el listado filtrado. Reutiliza
`includes/encabezado_institucional.html`, el logotipo vigente, ciclo, filtros,
fecha, cantidad de registros y numeración visible. Prepara grupos de ocho filas,
tamaño carta horizontal, con cabecera repetida y navegación oculta al imprimir.
La numeración impresa usa contadores de páginas físicas del navegador, incluyendo
las páginas adicionales que puedan necesitar nombres largos.
El botón Imprimir utiliza la impresión del navegador; no agrega otro exportador PDF.

## 5. Interfaz y verificación visual

Los filtros usan una cuadrícula de doce columnas con exactamente dos filas desde
1024 px. Los selectores limitan el ancho de textos largos. En móvil permanecen
búsqueda y acciones; el botón Filtros despliega los campos adicionales. Sin
JavaScript todos los filtros están disponibles. La tabla se transforma en filas
legibles en móvil, sin comprimir los datos en columnas diminutas.

Chrome verificó **22 casos** con Django WSGI real, usuarios ficticios y SQLite
exclusivamente en memoria: 1520, 1440, 1200, 1024, 768, 390 y 320 px; filtrado,
paginación, filtros móviles desplegados, texto al 200 %, operación sin JavaScript
e impresión. No se detectaron desbordamientos horizontales, IDs duplicados,
recursos o imágenes rotos, descripciones inválidas ni fallos en las comprobaciones
de contraste. No se declara certificación completa de accesibilidad.

Con 27 matrículas ficticias se generaron cuatro páginas PDF de **792 × 612 puntos**.
Se verificaron todas las filas, logo, filtros y numeración, y se inspeccionaron
las imágenes renderizadas de las páginas primera y última. También se inspeccionó
una representación de los valores y estilos leídos del XLSX real; no se declara
una revisión dentro de Microsoft Excel. La prueba automatizada abre el archivo y
comprueba tipos de celda, acentos, filtros y ausencia de fórmulas o hipervínculos.

Una comprobación adicional con nombres de 240 caracteres produjo once páginas;
se verificaron todas las filas y la numeración real de las once, y se inspeccionaron
la primera y última renderizadas. No se recortan nombres ni se imprime una cantidad
de páginas basada únicamente en los grupos de la vista web.

Chrome, perfil y servidor temporales quedaron cerrados. La evidencia privada queda
excluida en `tmp/csarep01/visual/`: `results.json`, capturas, XLSX y PDF. No se usa
el logotipo oficial en la base de QA ni se sustituye en la principal.

## 6. Pruebas y comprobaciones finales

Se agregaron exactamente seis pruebas agrupadas: totales y respaldo de formalización;
filtros combinados y contexto documental; relaciones sin duplicados y varios ciclos;
Excel filtrado, texto literal y ausencia de campos privados; permisos de consulta,
exportación e impresión; encabezado institucional, paginación y conservación de GET.
Las seis focalizadas finales aprobaron en **23.251 segundos**.

Se conserva la misma búsqueda del listado anterior mediante una función compartida;
su comportamiento no cambia. Los 329 métodos y archivos de pruebas anteriores
permanecen intactos. No se añaden pruebas de funcionalidades financieras nuevas.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- Comprobación de modelos: ningún cambio pendiente.
- Suite integral: **335 pruebas aprobadas en 285.050 segundos**, conservando las
  329 anteriores y agregando seis. Una sola ejecución integral al finalizar.
- Plan de migraciones: ninguna operación pendiente.

No se crearon migraciones ni se ejecutaron sobre SQLite principal: se conservan
**36 aplicadas**. Los esquemas y datos ficticios de las pruebas y QA permanecieron
exclusivamente en bases aisladas.

## 7. Conservación, Git y límites

Todas las operaciones sobre SQLite principal fueron de solo lectura. Se comprobó
su huella completa y la igualdad por fila y esquema de las **49 tablas** previas,
incluidas tablas técnicas y secuencias. Integridad `ok`, cero infracciones de claves
foráneas. `.env` y el logotipo oficial conservan sus huellas. No fue necesario otro
respaldo para esta etapa porque no hubo escrituras ni migraciones; los respaldos
previos se conservan. No se crearon datos ficticios en la SQLite principal.

Rama `main`, HEAD `be1acaa`. CSA-REP-01 permanece sin commit ni cambios preparados;
no se realizó push. Código, recursos, documentación y dependencia son versionables.
SQLite, `.env`, medios, respaldos y evidencia temporal continúan excluidos. La
auditoría final revisó **347 archivos candidatos**, sin la clave local, claves
privadas ni archivos sensibles. Los **329 archivos previos fuera del alcance**
mantienen sus huellas; `git diff --check` aprobó. Solo aparecen avisos habituales
LF/CRLF. No se modifican módulos financieros ni roles.

Las exportaciones son síncronas y utilizan memoria del servidor; listados masivos
deben acotarse por ciclo y filtros. La impresión se comprobó en Chrome; otros
navegadores requieren verificar su soporte de contadores de página y vista previa.
No se implementan
gráficos, documentos digitales estudiantiles, CSA-07, despliegues ni cambios a
WordPress o hosting. La etapa se detiene para revisión.
