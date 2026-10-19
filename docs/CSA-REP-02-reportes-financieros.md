# CSA-REP-02 — Reportes financieros institucionales

Fecha: 18 de octubre de 2026, America/Guatemala.

Reportes de lectura de recaudación, inscripción, mensualidades, cajeros y
anulaciones; estado de cuenta por inscripción, Excel e impresión institucional.
No se registran cobros, obligaciones, operaciones de caja ni cambios de permisos.
CSA-07 permanece pospuesta. Esta etapa queda sin commit para revisión.

## 1. Cierre y revisión de las etapas anteriores

Se confirmó exclusivamente el directorio CSA, rama `main` y HEAD inicial
`388139405402f1201cc8b7635a9a1097c549aa05`. Las 23 rutas pendientes correspondían
a CSA-CAJA-01 y CSA-CAJA-01.1. Se auditaron contenido y exclusiones antes de
crear los commits locales autorizados:

| Etapa | Commit | Rutas |
| --- | --- | --- |
| CSA-CAJA-01: habilitaciones y reserva de custodia | `b8b3680d61a61fe7b0d7137cb8069dcb00a25027` | 5 |
| CSA-CAJA-01.1: cobros durante entregas pendientes | `ec21e16cbcbc99d32e189cd61bbc1ab494c2585b` | 21 |

README, servicios de custodia y pruebas operativas contenían cambios compartidos.
El primer árbol se reconstruyó en una copia privada y coincidió con las huellas
conservadas al terminar CSA-CAJA-01. Sus once pruebas focalizadas aprobaron en
4.687 segundos. Las 23 pruebas actuales de operación, relevos, custodia y caja
aprobaron en 11.628 segundos antes del segundo commit. La unión de ambos commits
coincide con los 354 archivos candidatos originales. El árbol quedó limpio antes
de comenzar los reportes; no hubo push ni inclusión de archivos privados.

La migración 37, `pagos.0007_conciliacion_entregas_sin_bloquear_cobros`, conserva
evidencia de ingresos separados posteriores al corte, una marca histórica falsa
por defecto y una relación opcional desde el evento de custodia. No registra
entradas/salidas ni modifica pagos. La comparación de las columnas anteriores
contra el respaldo verificado de CSA-CAJA-01.1 confirmó intactos los datos
financieros y de jornada. Desde aquel respaldo se observó actividad posterior de
sesiones e inicio de sesión; se conservó, sin restauraciones ni cambios de cuentas.
No se volvió a aplicar esa migración.

## 2. Consultas y criterios financieros

Rutas bajo `/pagos/reportes/`:

| Apartado | Contenido |
| --- | --- |
| `recaudacion/` | Inscripción, mensualidad, bruto, ajustes, neto vigente, entradas físicas, pendientes de conciliación; desgloses diarios y por cajero. |
| `inscripciones/` | Importe histórico, abonado vigente, saldo completo, situación de matrícula y cantidad de cobros; pagadas, con saldo, abonos y preinscripciones sin pagos. |
| `mensualidades/` | Cuentas realmente preparadas, mes/ciclo, habilitación efectiva, importe histórico, abonado, saldo, estado y anticipos vigentes. |
| `cajeros/` | Fecha local, receptor original, cantidad y total por concepto; condición administrativa separada. |
| `anulaciones/` | Originales, referencia y fecha de reversión, ajustes administrativos, neto vigente, entrada física original e importe por conciliar. |

Cada apartado admite `/excel/` e `/imprimir/`. Los filtros combinan ciclo, fechas,
tipo, cajero, jornada académica, nivel, carrera, grado y estado de pago aplicable.
Por defecto se selecciona 2027; se permiten otros ciclos o todos. Se rechazan
fechas inválidas, parámetros desconocidos/repetidos y tipos o cajeros ajenos al
alcance autorizado. Los parámetros GET se conservan en exportación y paginación.
Al cambiar de apartado se retira únicamente el filtro de estado, porque sus
categorías cambian entre cobros y obligaciones. Cada tabla tiene paginación de
25 filas y su propio parámetro de página.

**Período de recepción:** las fechas seleccionan los cobros originales recibidos
en el período, usando America/Guatemala. Las reversiones asociadas y el neto son
los vigentes al consultar, aunque la reversión ocurriera después. La fecha real de
la reversión permanece visible. Es un reporte de la cohorte de cobros, no un libro
de ajustes ejecutados exclusivamente dentro del período ni una reconstrucción
del saldo a una fecha pasada. Esta condición se informa en pantalla, Excel e impresión.

**Saldos:** proceden de `resumen_inscripcion` y del cálculo mensual `_resumen` ya
utilizados por los servicios. No se recalculan desde tarifas nuevas ni sumando
solo pagos del período. En los controles de obligaciones, fecha/cajero seleccionan
las obligaciones con cobros coincidentes; si no hubo cobros, la fecha se compara
con la creación de la obligación y no se atribuye a un cajero. El saldo mostrado
siempre comprende todos los pagos vigentes de esa obligación.

No se generan mensualidades para consultar. Las no habilitadas, y las históricas
sin matrícula respaldada por un pago vigente, se muestran como evidencia pero se
excluyen del saldo habilitado. No se inventan vencimientos. Anticipado significa
un cobro vigente anterior al primer día de su mes académico; se informa tanto
cantidad de cuentas como estudiantes distintos con anticipos. Una matrícula
`INSCRITO` sin pago vigente aparece para revisión, sin repararla ni formalizarla.

## 3. Efectivo y conciliación

El fondo inicial no se suma a recaudación académica. Tampoco controles, entregas
o cambios de custodio se suman como cobros. La autoría siempre procede de
`recibido_por` del pago original.

Bruto menos reversiones administrativas determina el neto vigente de los cobros
seleccionados. Las entradas físicas proceden exclusivamente de `MovimientoCaja`
y permanecen completas después de una anulación. No se presentan como el saldo
físico total de Caja General: este último requiere fondo inicial y todos los
movimientos de la jornada, incluso los excluidos por filtros.

Todo cobro revertido continúa pendiente de conciliación institucional mientras
no exista un procedimiento de tratamiento físico documentado. Las conciliaciones
de ingresos separados durante entregas de custodia no son devoluciones ni resuelven
esas anulaciones. Los pagos históricos sin movimiento de caja se identifican por
separado; no se les inventa una entrada física o jornada.

## 4. Estado de cuenta y acceso

Desde la ficha autorizada se abre `/pagos/estado-cuenta/inscripcion/<id>/`, con
Excel e impresión. Incluye tarifa aplicada, pagos/abonos, saldo de inscripción,
tarifa mensual, mensualidades preparadas y habilitadas, saldos e historial de
cobros/reversiones por fecha real. No crea obligaciones ni cambia matrícula.
No se implementa acceso para padres.

Dirección ordinaria requiere rol real y los permisos existentes `consultar_pagos`
y `consultar_caja_general` para los reportes institucionales. El estado de cuenta
también exige `consultar_inscripciones`. Secretaría necesita consulta y una
habilitación vigente del tipo correspondiente: accede únicamente a **sus cobros**
y al estado de cuenta del expediente dentro de los tipos que puede operar.
Para que el saldo individual sea útil, ese historial incluye los cobros de otros
receptores del mismo expediente, sin atribuirlos al consultante. No obtiene los
controles globales ni las cifras de otros cajeros mediante filtros o exportación.

Coordinación, Docente, cuentas sin habilitación e identidades técnicas no obtienen
acceso general. No se confunde habilitación para cobrar con acceso institucional
completo. Se reconsulta la cuenta al autorizar cada vista/servicio/exportación.
No se crean permisos ni se ejecuta `configurar_roles`.

Las rutas admiten solo GET, llevan `no-store` y conservan la redacción de rutas
privadas existente. Cada consulta se obtiene dentro de una transacción de lectura
para mantener una instantánea coherente. No utiliza el mutex escritor de caja.
Los resultados no incluyen DPI, domicilios, teléfonos, encargados, fotografías,
rutas privadas, credenciales o claves de sesión.

## 5. Excel, impresión e interfaz

Se reutiliza openpyxl instalado, sin nuevas dependencias. Cada XLSX contiene
resumen y hojas de detalle, nombre y logotipo institucional vigentes, fecha local,
filtros, importes numéricos con formato GTQ, encabezados, filtros de hoja y títulos
inmovilizados. Todo texto se escribe como literal, incluso si empieza con `=`,
`+`, `-` o `@`; no se crean fórmulas o hipervínculos desde los datos. La ausencia
de logo es válida. El archivo institucional solo se lee, sin sustituirlo.

La impresión reutiliza `includes/encabezado_institucional.html`, tamaño carta
horizontal, cabeceras de tabla repetidas y numeración física de Chrome. Oculta
navegación y controles. Los documentos indican **Reporte interno — No constituye
factura fiscal**. Se utiliza Imprimir del navegador; no se incorpora un exportador
PDF al producto.

Los filtros ocupan exactamente dos filas desde 1024 px, usando doce columnas.
En móvil se distribuyen de manera legible y las tablas se presentan como registros
con etiquetas. Se mantiene la paleta institucional y funcionamiento sin JavaScript.
No cambia el login, dashboard principal, logo, formularios de cobro ni caja.

Chrome temporal verificó 40 casos con WSGI real y SQLite exclusivamente en memoria:
1520, 1440, 1024, 390 y 320 px, filtros, paginación, texto al 200 %, operación sin
JavaScript, consulta propia de Secretaría e impresión. No se detectaron
desbordamientos, recursos/imágenes rotos, IDs duplicados, descripciones de errores
inválidas o fallos de contraste en las comprobaciones realizadas. No se declara
certificación completa de accesibilidad.

Se abrieron y comprobaron seis XLSX, sus imágenes incorporadas, valores/tipos y
ausencia de fórmulas o enlaces. La inspección visual utiliza una representación
de sus valores y estilos, no Microsoft Excel. Se generaron seis PDF de QA carta
horizontal: 4, 3, 19, 4, 4 y 2 páginas, con datos ficticios y referencias completas.
Se inspeccionaron capturas y páginas renderizadas, incluidos logo, totales y
numeración. La evidencia queda excluida en `tmp/csarep02/visual/`.

## 6. Pruebas, conservación y límites

Se añaden exactamente seis pruebas agrupadas: recaudación por concepto y filtros;
abonos/saldos históricos y estado de cuenta; mensualidades/anticipos/fecha local;
cajeros y alcance de Secretaría; anulaciones posteriores al período y movimientos
anteriores a caja; permisos, Excel literal, impresión y lectura sin escrituras.
Las 342 pruebas anteriores permanecen sin modificar. Las 20 focalizadas de
reportes nuevos, administrativos y caja aprobaron. Las seis nuevas finales
aprobaron en 4.247 segundos.

Comprobaciones finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

`check` sin problemas; modelos sin cambios y plan de migraciones sin operaciones.
La suite integral aprobó **348 pruebas en 90.751 segundos**, conservando las
342 anteriores y añadiendo seis. Se ejecutó una sola vez al finalizar.
No se crean ni ejecutan migraciones: se conservan las **37 aplicadas**.

La auditoría final comprobó huellas completas de SQLite principal, `.env` y logo,
además de igualdad por fila en las **50 tablas** iniciales. Todo permanece intacto;
integridad `ok` y cero infracciones de claves foráneas. Los 349 archivos previos
fuera del alcance conservan sus huellas, incluidos modelos, servicios financieros,
permisos y los métodos/aserciones de las 342 pruebas anteriores. Se revisaron
368 candidatos versionables sin secretos ni archivos privados y `git diff --check`
aprobó. Solo aparecen los avisos habituales LF/CRLF de Windows. El índice está vacío.

No hay escrituras sobre SQLite principal; por ello no se genera otro respaldo.
Se conservan los respaldos verificados anteriores. Las bases ficticias y medios
de QA están aislados; no se habilitan cuentas ni se abren/cierran jornadas reales.
No se modifican servicios financieros, modelos, tarifas, expedientes o permisos.

Git queda en `main`, HEAD `ec21e16`; CSA-REP-02 sin commit ni cambios preparados,
sin push. SQLite, `.env`, logo cargado, fotografías, respaldos y temporales quedan
excluidos. README, navegación y enlace de ficha se integran con módulos nuevos de
consulta, exportación, plantillas y recursos, sin añadir dependencias.

Los reportes y exportaciones son síncronos; deben acotarse los conjuntos grandes.
Se aplica un límite explícito de 50 000 cobros/obligaciones o filas exportadas,
sin truncar silenciosamente totales. El control de inscripción consulta los saldos
mediante su servicio por expediente, por lo que listados grandes requieren medir
rendimiento antes de una carga masiva. La impresión se verificó en Chrome; otros
navegadores necesitan revisar soporte de contadores y paginación. No se representa
un balance histórico a una fecha pasada ni un libro cronológico de ajustes.

Siguen pendientes el procedimiento institucional de conciliación física de
anulaciones y las decisiones anteriores de ingresos tardíos/vencimientos. No se
implementan devoluciones, depósitos, retiros, pagos electrónicos, documentos
fiscales o CSA-07. La etapa se detiene para revisión.
