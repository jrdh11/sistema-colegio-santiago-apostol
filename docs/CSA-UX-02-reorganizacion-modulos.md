# CSA-UX-02 — Unificación y reorganización de módulos

Fecha: 5 de noviembre de 2026, America/Guatemala.

Se agrupan las entradas del menú institucional en **Estado de Cuenta**,
**Correcciones y Anulaciones** y **Reportes**. Los servicios de matrícula,
pagos, Caja General, documentación, eventos y auditoría permanecen intactos.

## Estado de Cuenta

La sección presenta pestañas **Resumen**, **Pagos** y **Cuotas extraordinarias**
según las facultades actuales. El acceso inicial permite buscar un estudiante o
expediente con resultados paginados, sin descargar el catálogo completo. Resumen
y Pagos utilizan el estado de cuenta financiero existente: el primero muestra
saldos y mensualidades; el segundo, el historial de cobros y reversiones. Excel
e impresión conservan el informe completo. Cuotas extraordinarias mantiene su
listado, búsqueda de participantes o encargados, administración por Coordinación,
comprobantes y permisos propios. Una habilitación exclusiva de eventos no concede
la consulta de saldos de inscripción o mensualidad.

## Correcciones, Anulaciones y Reportes

Las bandejas y detalles de correcciones y anulaciones incorporan pestañas
compartidas. Cada una conserva sus rutas, formularios POST, CSRF, estados,
separación de responsables y controles de servidor. Las pestañas aparecen solo
cuando la cuenta tiene acceso a la función correspondiente. La reorganización no
genera devoluciones ni cambia la ejecución financiera de una anulación.

Los reportes de inscripciones y financieros se alcanzan desde una sola entrada
**Reportes**. Las pestañas preservan ciclo, jornada, nivel, carrera y grado al
cambiar de apartado. Cada reporte conserva sus filtros propios, paginación,
Excel, impresión, resultados y reglas de acceso. El acceso financiero redirige
al apartado permitido de cada rol conservando los parámetros compartidos.

## Compatibilidad y conservación

Permanecen las URL individuales para fichas, recibos, exportaciones, eventos y
operaciones históricas. No se modifican cálculos, permisos, tablas, modelos ni
migraciones. Las respuestas privadas siguen utilizando los controles de acceso
y caché existentes. Las consultas nuevas del índice de estados de cuenta son
GET de solo lectura y están limitadas y paginadas.

Se conservaron los 433 métodos de prueba anteriores y se agregaron tres de
navegación, roles y conservación de filtros. Las 15 focalizadas finales
aprobaron, incluida la presentación del resumen para una cuenta habilitada
solo para inscripción. Las pruebas y Chrome utilizaron SQLite y medios aislados;
no se escribieron registros en la base principal.

## Verificación final

Chrome temporal comprobó 60 combinaciones de páginas, roles y anchos de 1440,
1024, 390 y 320 px. Se verificaron las pestañas autorizadas, el menú móvil, la
ausencia de desbordamientos e imágenes rotas y la conservación del ciclo al
cambiar de reporte. No hubo errores JavaScript en ese recorrido. Se inspeccionaron
capturas de escritorio y móvil. Chrome, servidor y perfil temporal quedaron
cerrados; la evidencia permanece excluida en `tmp/csaux02/nav-qa/`.

Una ejecución integral inicial se interrumpió antes de terminar para corregir
un mensaje vacío contradictorio en Resumen; no se contó como suite aprobada.
La **única suite integral final completada aprobó 436 pruebas en 323.731 s**,
sin fallos ni errores. `manage.py check` no detectó problemas,
`makemigrations --check --dry-run` no detectó cambios y `migrate --plan` no
mostró operaciones. Permanecen 53 migraciones aplicadas; no se creó ni ejecutó
ninguna sobre SQLite principal. `git diff --check` aprobó.

Git permanece en `main`, HEAD `dd17094`. CSA-UX-02 queda sin staging ni commit,
sin push. SQLite, `.env`, fotografías, logo cargado, respaldos y temporales
siguen excluidos. CSA-07 continúa pospuesta.
