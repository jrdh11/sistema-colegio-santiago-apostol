# CSA-05.4.1 — Arqueo detallado por denominaciones

Fecha: 16 de octubre de 2026, America/Guatemala.

Conteo físico por billetes y monedas, total calculado en el servidor y evidencia
inmutable por versión del arqueo. Se conserva Caja General compartida, la
separación entre conteo y aprobación y el logotipo oficial ya cargado.
No se crean movimientos por contar efectivo. La etapa queda sin commit.

## 1. Revisión y alcance

Se confirmó el directorio CSA, rama `main`, HEAD `4862e47`. Los 50 cambios
pendientes de CSA-REV-03 y CSA-UX-02 se revisaron y conservaron. Las ampliaciones
necesarias de las plantillas y CSS de Caja mantienen el encabezado institucional
existente; no se sustituye ni reconfigura la identidad.

Al iniciar había una jornada real, dos pagos de inscripción y dos entradas de
caja; no había arqueos. No se prueban conteos ni cierres sobre esa jornada.
Los datos de pruebas se generan exclusivamente en SQLite aislada.

## 2. Denominaciones y cálculo

| Tipo | Valores admitidos |
| --- | --- |
| Billetes | Q200, Q100, Q50, Q20, Q10, Q5 y Q1. |
| Monedas | Q1, Q0.50, Q0.25, Q0.10, Q0.05 y Q0.01. |

El billete Q1 y la moneda Q1 tienen campos y registros diferentes. El catálogo
de trece denominaciones es cerrado: el navegador solo envía cantidades, nunca
el valor unitario, total contado o efectivo esperado. Los campos vacíos equivalen
a cero. Se rechazan negativos, decimales incluso `1.0`, notación exponencial,
booleanos, floats, campos ajenos y valores repetidos. El límite técnico por
denominación es de mil millones de unidades.

```text
Subtotal = valor unitario × cantidad
Contado = suma de los trece subtotales
Esperado = fondo inicial + entradas físicas originales
Diferencia = contado − esperado
```

El servidor usa centavos enteros y Decimal. JavaScript previsualiza con BigInt;
sus cálculos no autorizan el registro. El efectivo esperado se vuelve a consultar
dentro de la transacción, desde los movimientos de Caja General.

## 3. Modelo y conservación de versiones

`pagos.DetalleDenominacionArqueo` relaciona cada arqueo con tipo, denominación y
cantidad. Usa `PROTECT`, unicidad por arqueo/tipo/denominación y restricciones SQL
para pares válidos y cantidades enteras no negativas. No crea permisos nativos
adicionales. Admin permite exclusivamente consulta técnica.

Cada nuevo arqueo guarda los trece registros, incluidos los de cantidad cero,
dentro de la misma transacción que su cabecera y el paso a EN_ARQUEO. La creación
ordinaria o masiva no puede agregar evidencias al margen del servicio.
Una frontera interna limitada valida que estén las trece combinaciones y que
su suma coincida con el importe de la cabecera antes de confirmar.

`registrar_arqueo` recibe `desglose`, no un total manual. Los reenvíos comparan
actor, jornada, observaciones y las trece cantidades normalizadas. Dos desgloses
distintos con el mismo importe no pueden reutilizar un token. Un fallo revierte
cabecera, detalles y transición de jornada; no deja un conteo parcial.

Los arqueos anteriores sin detalles conservan su total histórico y muestran
**Arqueo histórico sin desglose por denominaciones**. No se inventan cantidades,
rellenan filas ni migran sus importes. Un nuevo conteo crea otra versión; los
anteriores siguen visibles y no admiten edición o eliminación ordinarias.

## 4. Formulario, revisión y cierre

La pantalla actual de arqueo presenta dos tablas en escritorio y una columna
en móvil. Cada fila muestra valor, cantidad y subtotal. Al final aparecen total
de billetes, monedas, contado, esperado, diferencia y resultado: Cuadrado,
Faltante o Sobrante. No existe un campo editable de total contado.

Se conservan observaciones y confirmación. Una diferencia exige justificación,
tanto en el formulario como dentro del servicio. Sin JavaScript, el servidor
calcula todo al enviar y conserva cantidades y errores. No es necesario escribir
un total alternativo para guardar el arqueo.

Registrar un conteo pasa la jornada a EN_ARQUEO y detiene cobros. Dirección
revisa las cantidades y conserva su aprobación exclusiva; no puede aprobar su
propio conteo. El cierre comprueba el UUID de la última versión revisada y vuelve
a validar la integridad del desglose. Una versión nueva obliga a revisar otra vez.
La evidencia de cierre incluye sus trece denominaciones y subtotales.

Se mantiene el cálculo anterior de efectivo físico, neto académico e importes
por conciliar. Una anulación administrativa no resta efectivo físico ni crea
una salida. El conteo tampoco genera ingresos, egresos, depósitos o devoluciones.

## 5. Reporte e identidad

El reporte de la jornada conserva el encabezado reutilizable de CSA-UX-02:
logotipo configurado, nombre institucional y título. Incluye UUID de jornada,
fechas, responsables, todos los conteos y sus versiones, denominaciones,
subtotales, contado, esperado, diferencias, observaciones y autoridad de cierre.
Los reportes antiguos sin desglose continúan disponibles.

La impresión utiliza tamaño carta, sin navegación o controles web. No se duplica
el HTML del logo ni se modifica su archivo, revisión, responsable o configuración.
Los recursos de Caja se versionan para evitar JavaScript antiguo en caché.

## 6. Respaldo y migración

Copia consistente con `sqlite3.Connection.backup()`, origen de solo lectura,
destino nuevo y acceso local restringido:

```text
backups/csa0541-20261017-015615-5ac28fe5/respaldo-previo.sqlite3
Tamaño: 1077248 bytes
SHA-256: 91fd2dd4deffcd3391f9f8b2c7a1838baa232f041704e25eb1bccc18858ef5fb
```

Se verificaron esquema y filas idénticos, integridad `ok`, cero infracciones de
claves foráneas y origen sin cambios al copiar. Se comprobaron de nuevo SQLite,
`.env`, respaldo y logo oficial inmediatamente antes de migrar. La fecha del
nombre del respaldo utiliza UTC. Respaldo y manifiesto quedan fuera de Git.

Se revisaron SQL y plan de `pagos.0005_detalle_denominaciones_arqueo`: crea
exclusivamente la tabla del detalle y su índice de clave foránea. No altera
tablas anteriores ni carga cantidades históricas. Se aplicó correctamente:
**35 migraciones**. No se cambian permisos ni se ejecuta sincronización de roles.

La comparación por fila confirmó **41 tablas anteriores intactas**. Solo se
añaden la migración, un ContentType y la tabla vacía. Se conservan pagos, saldos,
fondos, movimientos, usuarios, permisos, sesiones, catálogo académico y los
campos de configuración institucional. El archivo oficial y `.env` mantienen
sus huellas. No se registra ningún arqueo ficticio en la base principal.

## 7. Pruebas y seguridad

Se añadieron exactamente cinco pruebas agrupadas: cálculo de las trece
denominaciones y ambos Q1; cantidades/POST/SQL inválidos; atomicidad,
idempotencia e inmutabilidad; históricos y nuevas versiones; permisos, CSRF,
separación del cierre y reporte institucional. Las cinco nuevas y las ocho
anteriores de Caja aprobaron durante el desarrollo.

Comprobaciones finales:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- Comprobación de modelos: ningún cambio pendiente.
- Suite integral: **321 pruebas aprobadas en 263.501 segundos**, conservando
  las 316 anteriores y añadiendo cinco. Una sola ejecución integral al finalizar.
- Plan de migraciones: ninguna operación pendiente.
- Integridad SQLite: `ok`; cero infracciones de claves foráneas.

La comparación posterior a las pruebas confirma que SQLite principal conserva
exactamente la huella obtenida después de migrar. El logo y `.env` permanecen
intactos. No se añadieron conteos, cierres o detalles a los datos reales.

Solo se adaptaron las preparaciones `contar` de las pruebas de Caja y el cierre
de jornada vacía en `pagos.testing`, mediante un helper que descompone importes
ficticios en centavos enteros. No se eliminan métodos ni aserciones previas y
no existe un bypass operativo para pruebas.

Una comprobación concurrente adicional, en archivo SQLite temporal, confirmó:
mismo token produce un arqueo y trece detalles; tokens diferentes producen
versiones consecutivas, sin mezclar cantidades; cierre contra nuevo conteo
conserva un resultado coherente. En esa ejecución ganó el cierre y el nuevo
conteo se rechazó. No se crearon movimientos; integridad `ok`, cero infracciones.
SQLite principal, `.env` y logo conservaron sus huellas durante esa comprobación.

Las operaciones mantienen POST, CSRF, cuenta activa, habilitación vigente,
transacciones y orden de bloqueos de Caja General. Los datos no se registran en
logs; las respuestas financieras conservan `no-store`. El motor SQLite se prueba
con su bloqueo de escritor. PostgreSQL y MariaDB requieren pruebas específicas
de aislamiento, bloqueo y reintentos antes de adoptarse.

Chrome verificó **28 casos** contra Django WSGI real y SQLite en memoria, en
1440, 1024, 390 y 320 px. Se comprobaron las trece cantidades, dos columnas en
escritorio y una en móvil, importes máximos, errores del servidor, reenvíos,
POST con CSRF sin JavaScript, revisión y cierre por Dirección. No se detectaron
desbordamientos, recursos rotos, errores JavaScript, IDs duplicados o referencias
inválidas en las descripciones de errores.

Se generaron y renderizaron dos PDF finales de tamaño carta, **612 × 792 puntos**,
con dos páginas cada uno: cierre con versiones detalladas y cierre histórico sin
desglose. Se inspeccionaron sus páginas, además de capturas de escritorio y móvil.
El logo conserva proporción, los títulos quedan junto al conteo y los importes,
responsables, observaciones y aviso no fiscal están completos. No se declara una
certificación completa de accesibilidad.

La identidad y el efectivo ficticios de QA quedaron exclusivamente en memoria
y archivos temporales aislados; no se utilizó ni sustituyó el logotipo oficial.
Servidores y perfiles temporales quedaron cerrados. Evidencia privada excluida:
`tmp/csa0541/visual/results.json`, `visual-final/results.json`, capturas y PDF;
concurrencia en `tmp/csa0541/concurrency-results.json`.

## 8. Git y decisiones pendientes

Rama `main`, HEAD `4862e47`, sin preparar archivos, commit ni push de esta etapa.
Se conservan los cambios pendientes anteriores. Son versionables código,
plantillas, recursos, pruebas, migración y reporte. SQLite, `.env`, logo cargado,
fotografías, respaldos y evidencia de `tmp/` permanecen excluidos.

La auditoría revisó 319 archivos candidatos sin encontrar la clave local, claves
privadas ni archivos sensibles excluidos. Los 300 archivos previos fuera del
alcance de esta etapa conservan sus huellas. `git diff --check` aprobó; solo se
observan los avisos habituales de conversión LF/CRLF en Windows.

Solo se implementa el arqueo del cierre existente. La relación normalizada entre
arqueo y denominaciones permite conservar el desglose si se incorporan futuras
modalidades, pero **CONTROL y ENTREGA no están activados**. Una futura entrega
de custodia no debe crear otra caja ni dividir los ingresos por empleado.
Tampoco se implementan egresos, devoluciones, depósitos o cambios de permisos.
La etapa se detiene para revisión.
