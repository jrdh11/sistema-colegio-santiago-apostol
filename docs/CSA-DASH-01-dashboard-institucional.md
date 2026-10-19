# CSA-DASH-01 — Dashboard institucional con indicadores reales

Fecha: 18 de octubre de 2026, America/Guatemala.

Se mejora el panel existente en `/dashboard/` con matrícula, documentación,
recaudación y saldos autorizados, Caja General y accesos por rol. No se construye
otro dashboard. CSA-07 continúa pospuesta. Esta etapa queda sin commit.

## 1. Cierre de CSA-REP-02

Se confirmó el directorio CSA, rama `main`, HEAD inicial `ec21e16` e índice vacío.
Las 19 rutas pendientes correspondían exclusivamente a los reportes financieros.
Se revisaron diferencias, openpyxl instalado, exclusiones y contenido privado.
Las doce pruebas focalizadas de reportes financieros y administrativos aprobaron
en 10.849 segundos. La auditoría confirmó 368 candidatos seguros, integridad de
SQLite y conservación de sus 50 tablas, `.env` y logotipo oficial.

Se creó únicamente el commit local autorizado:

```text
2fc226024f34d759e9270dfee814dd0a5c2e2826
CSA-REP-02: reportes financieros institucionales
```

Contiene las 19 rutas auditadas, sin SQLite, secretos, fotografías, logo cargado,
respaldos o temporales. El árbol quedó limpio antes de esta etapa. No hubo push.

## 2. Indicadores y ciclos

| Área | Indicadores |
| --- | --- |
| Matrícula | Estudiantes distintos, inscritos con pago vigente, preinscritos y matrículas por revisar. |
| Documentación | Expedientes completos, pendientes y sin configuración; contexto e historial aplicados. |
| Finanzas institucionales | Bruto por inscripción/mensualidad, neto vigente, saldo de inscripción y saldo mensual habilitado. |
| Recaudación propia | Cobros del usuario de sus tipos habilitados, cantidad y neto propio. |
| Caja General | Estado, apertura, último conteo, diferencias por revisar y anulaciones por conciliar autorizadas. |
| Distribución | Estudiantes por jornada y nivel del ciclo elegido. |

El selector usa ciclos existentes: 2027 inicialmente si está disponible, o el más
reciente. No combina ciclos. Un ciclo sin registros muestra ceros; una selección
inválida/repetida informa el error y no calcula indicadores sin filtro. Sin ciclos
configurados muestra un estado vacío. Funciona mediante GET sin JavaScript.

Matrícula y documentación reutilizan las consultas de CSA-REP-01. `INSCRITO`
sin pago vigente se cuenta para revisión, sin reparar su estado. Las relaciones
de pagos/documentos no multiplican estudiantes. Las cifras documentales cuentan
listas por inscripción y conservan su historial: vacías o con otro contexto no
producen una falsa documentación completa. Recibir documentos posteriormente
no cambia la matrícula.

Finanzas conserva la definición de CSA-REP-02: cobros originales confirmados del
ciclo y anulaciones asociadas vigentes al consultar. El bruto permanece visible;
el neto excluye pagos revertidos. No es un balance reconstruido a una fecha pasada.
Fondo inicial y cambios de custodia no se suman como ingresos académicos.

Los saldos usan importes históricos menos pagos confirmados vigentes. Solo se
suman mensualidades existentes, habilitadas y con matrícula respaldada por pago
vigente. Las obligaciones suspendidas permanecen en los reportes anteriores.
No se crean mensualidades ni se inventan vencimientos o morosidad.

## 3. Alcance por rol

| Perfil | Alcance |
| --- | --- |
| Dirección ordinaria | Académico/documental; finanzas con permisos reales de consulta; caja y configuración conforme a su autorización. |
| Coordinación Académica | Matrícula, documentación, distribución y accesos académicos. Sin cifras financieras. |
| Secretaría | Académico/documental. Recaudación exclusivamente propia de tipos habilitados; caja con acceso vigente. Sin cifras globales. |
| Docente | Conserva el dashboard y accesos anteriores, sin indicadores generales nuevos. |
| Cuenta técnica o sin alcance | Conserva su panel anterior; el acceso técnico no sustituye autoridad institucional. |

Se reconsulta la cuenta antes de calcular indicadores. Se exige cuenta activa y
cambio inicial de contraseña completado. La autorización precede a cada ámbito:
las cifras restringidas no se consultan ni se incluyen en el HTML para ocultarlas
con CSS/JavaScript. Revocar un tipo de cobro retira sus cifras en la siguiente
consulta. No se añaden permisos, grupos, habilitaciones o asignaciones individuales.

Los accesos rápidos llevan solo a rutas autorizadas: Inscripciones, reportes
administrativos, pagos por expediente, reportes financieros o cobros propios,
Caja General y configuración institucional. Conservan el ciclo cuando procede.
Pagos por expediente utiliza el selector existente de inscripciones; no se
inventa otro módulo ni se concede cobro automático a Dirección. No se añaden
elementos duplicados al menú lateral.

## 4. Caja General y conciliación

Caja es independiente del ciclo seleccionado. Se prioriza una jornada ABIERTA
o EN_ARQUEO; si no existe, se identifica la última jornada cerrada. Sin jornadas
muestra un estado vacío. Una jornada activa de otra fecha informa que los nuevos
cobros requieren resolución institucional; no se cierra ni modifica desde el panel.

Dirección ve la diferencia del último arqueo pendiente de cierre y si el último
control confirmado de la jornada activa registró diferencia. No se crea otro
estado de resolución para controles ni se altera su evidencia. Secretaría ve
estado y fechas compartidas, sin los importes/incidencias institucionales ajenos.

Las anulaciones por conciliar se agregan para **todos los ciclos**, indicado
expresamente. Continúan pendientes según la política actual, sin procedimiento
de tratamiento físico. Una reversión no representa devolución ni reduce efectivo.
La conciliación de custodia no se considera una devolución de dinero.

## 5. Consultas, diseño y seguridad

Se reutilizan `consulta_reporte` y `resumen_reporte`; este último admite elegir
distribuciones, conservando sus cuatro grupos por defecto. El dashboard solicita
jornada y nivel. No carga filas estudiantiles para calcular esos indicadores.

`pagos.indicadores` incorpora agregaciones SQL de lectura. Los reportes y el panel
comparten `componer_recaudacion`. Los saldos emplean la misma fórmula histórica
de los servicios, con subconsultas agrupadas por obligación, sin una consulta
por expediente. SQL suma centavos enteros, redondeados antes de convertirlos;
la salida es Decimal. No se usa float en los cálculos monetarios de Python.
Un saldo mensual inconsistente se informa para revisión, sin corregirlo.

Los indicadores se consultan dentro de una transacción de lectura consistente,
sin mutex escritor de caja. La prueba verifica que añadir expedientes no aumenta
la cantidad de consultas. Los resultados coinciden con recaudación y ambos
controles de saldos de CSA-REP-02.

Se conserva logo configurado, azul `#101E3B`, amarillo `#F8D447` y blanco. Las
tarjetas compactas priorizan matrícula, finanzas autorizadas, caja y documentación;
se añaden distribución y accesos útiles. No se incorporan gráficos, dependencias,
modelos o formularios financieros. El login y la navegación anterior permanecen.

La vista solo admite GET y usa `no-store`. El selector valida parámetros cerrados.
Los POST existentes, como cerrar sesión, mantienen CSRF. Los indicadores no
incluyen nombres estudiantiles, DPI, fotografías, rutas privadas o credenciales.
Se conserva la redacción existente de logs privados.

## 6. Pruebas y revisión visual

Se añaden exactamente cinco pruebas agrupadas: matrícula/documentación sin
duplicados; finanzas/saldos coincidentes con reportes, precisión y consultas
constantes; restricciones por rol y revocación; ciclos vacíos/inválidos; caja
independiente, alertas y ausencia de escrituras. Las cinco nuevas aprobaron en
4.813 segundos y las diecisiete focalizadas de dashboard/reportes en 15.781 segundos.
También aprobaron las treinta de reportes y autenticación. Se reutilizan
preparaciones previas, sin modificar las 348 pruebas existentes.

Chrome temporal verificó **32 casos** con WSGI real y SQLite exclusivamente en
memoria: seis perfiles en 1440, 1024, 390 y 320 px, ciclo vacío/inválido, selección
GET sin JavaScript y texto al 200 %. Todos los accesos rápidos de QA respondieron
con autorización válida. Se comprobaron desbordamientos, alineación de tarjetas,
recursos/imágenes rotos, errores JavaScript, IDs y referencias de errores; no se
detectaron problemas tras corregir una referencia accesible en el error de ciclo.
Las comprobaciones de contraste no detectaron fallos; no se declara certificación
completa de accesibilidad. Se inspeccionaron capturas de Dirección, Coordinación
y Secretaría.

Chrome, servidor y perfiles temporales quedaron cerrados o retirados. SQLite
principal, `.env` y logo oficial conservaron sus huellas durante la revisión.
Evidencia privada excluida: `tmp/csadash01/visual/`.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

`check` sin problemas; modelos sin cambios y plan sin operaciones. Se conservan
**37 migraciones aplicadas**, sin crear o ejecutar nuevas. La suite integral
aprobó **353 pruebas en 73.541 segundos**, conservando las 348 anteriores y añadiendo
cinco. Se ejecutó una sola vez al finalizar.

## 7. Conservación, Git y pendientes

No se registran cobros, estudiantes, mensualidades, arqueos o jornadas en SQLite
principal. No se cambian cuentas, grupos, habilitaciones, tarifas, custodia o logo.
Los datos ficticios permanecen en bases aisladas. No fue necesario otro respaldo
al no existir escrituras o migraciones; se conservan los respaldos anteriores.

La auditoría final confirmó huellas idénticas de SQLite, `.env` y logo, además de
igualdad de los registros de las **50 tablas** iniciales. Integridad `ok` y cero
infracciones de claves foráneas. Los 363 archivos anteriores fuera del alcance
conservan sus huellas, incluidas las 348 pruebas previas y los servicios de cobro.
Los 373 candidatos versionables no contienen secretos o archivos privados;
SQLite, medios, respaldos y temporales siguen excluidos. `git diff --check` aprobó;
solo aparecen avisos habituales LF/CRLF de Windows. El índice permanece vacío.

Git: `main`, HEAD `2fc2260`. CSA-DASH-01 queda sin commit ni archivos preparados,
sin push. Se añaden servicio del panel, agregaciones financieras, CSS, cinco pruebas
y este reporte; se integran la vista/plantilla existentes y funciones compartidas.
No cambian servicios de cobro, modelos, migraciones, roles, login o expedientes.

Siguen pendientes ingresos tardíos/vencimientos, conciliación física de anulaciones
y CSA-07. El panel no las sustituye con supuestos. Antes de usar otro motor SQL
deberán comprobarse agregaciones en centavos y aislamiento. No se implementan
resolución de incidencias desde el panel ni balances históricos a fecha pasada.
La etapa se detiene para revisión.
