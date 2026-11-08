# CSA-PRE-03 — Comprobantes y reportes

Fecha: 8 de noviembre de 2026, America/Guatemala.

La adaptación SIRE 2026 quedó cerrada por separado en el commit local
`40f5208` después de comprobar 178 antecedentes precargables, cero omitidos y
178 avisos no bloqueantes sobre apellidos aún sin división verificada. El XLSX
no se importó a SQLite institucional ni se preparó para Git.

## Comprobante de inscripción y mensualidades

La recepción integrada presenta dos copias en una hoja carta vertical: arriba
Familia/Estudiante, abajo Colegio, con línea central de corte. Ambas muestran
la identidad institucional y su logotipo configurado, estudiante, encargado,
oferta, fechas, cajero, número del comprobante, conceptos y total histórico.
Los meses con la misma tarifa, descuento, mora e importe recibido se agrupan.
Los consecutivos usan un rango; los separados se enumeran. Las referencias
individuales, pagos y movimientos permanecen intactos en la base y sus vistas.

Las contraseñas temporales aparecen solamente en la copia familiar de la
respuesta privada al POST que confirma por primera vez la inscripción. La
copia del colegio no incluye ese bloque. El GET ordinario posterior y los
reenvíos no recuperan contraseñas. La respuesta inicial conserva `no-store`;
no se crea PDF persistente ni se guarda la contraseña en sesión, base o log.
Una cuenta existente conserva su usuario y no recibe contraseña nueva. Si la
entrega inicial se pierde, se utiliza el restablecimiento autorizado.

Para imprimir: elegir **carta, vertical, escala 100 %** y desactivar en Chrome
«Encabezados y pies de página». CSS no puede forzar esa preferencia del
navegador. La plantilla reserva 127 mm por copia dentro del área imprimible
de carta con márgenes de 10 mm; operaciones excepcionales con muchos conceptos
de distinto importe requieren revisar la vista previa antes de entregar.

## Estado de cuenta

La pestaña Resumen presenta Concepto, Período, Estado, Monto y Saldo pendiente.
Los estados se expresan por texto y color discreto. Descuentos internos,
financiamiento externo y mora registrada se señalan sin modificar cálculos.
La pestaña Pagos conserva el historial detallado, referencias reales,
reversiones y responsables. Excel e impresión mantienen el informe íntegro.
Cuotas extraordinarias continúan en su apartado separado y con sus permisos.

## Reportes de inscripciones

La entrada inicial muestra cuatro gráficas de matrículas activas con respaldo
de pago: nivel, jornada, grado con nivel y carrera aplicable. Los filtros
académicos y el ciclo se aplican antes de agrupar; los retirados, anulados y
expedientes para revisión no se cuentan como activos. Una categoría sin
resultados muestra un estado vacío. El listado histórico está en la pestaña
**Listado de inscripciones**. PREINSCRITO ya no figura en el selector visible;
los registros antiguos y su filtro por URL siguen disponibles.

Con JavaScript, el cambio de filtros envía el GET automáticamente y la búsqueda
espera 350 ms. Las combinaciones académicas incompatibles se limpian con el
catálogo de ofertas, sin descargar estudiantes. El botón Buscar permanece
para usar la pantalla sin JavaScript. Excel e impresión conservan su GET,
autorización y datos históricos.

## Verificación y límites

Las pruebas utilizan SQLite y medios temporales. No se modifican modelos,
migraciones, saldos, tarifas, caja, permisos ni registros institucionales.
La primera revisión no pudo inspeccionar la impresión porque faltaba el control
de navegador integrado. La revisión de cierre posterior utilizó Chrome local
en modo headless y un renderizador PDF temporal; sus resultados figuran abajo.

Las pruebas focalizadas de comprobantes, entrega de credenciales, estado de
cuenta y reportes aprobaron. La suite integral final, ejecutada con SQLite en
memoria y medios temporales, aprobó **456 pruebas en 184.299 segundos**, sin
fallos. La primera ejecución había detectado una expectativa histórica sobre
el texto «Contraseña temporal»; se corrigió ese texto y se comprobó el caso.
Una ejecución intermedia terminó sin salida recuperable, por lo que se repitió
con registro temporal excluido de Git para verificar el resultado completo.

`manage.py check` no encontró problemas; `makemigrations --check --dry-run` no
detectó cambios y `migrate --plan` no mostró operaciones pendientes, todo sobre
base aislada. Permanecen **57 migraciones aplicadas** en la base local; no se
crearon ni ejecutaron otras. `git diff --check` aprobó. En esa revisión Git
estaba en `main`, HEAD `40f5208`, tres commits por delante de `origin/main`,
con CSA-PRE-03 sin staging ni commit. No hubo push, despliegue ni escrituras
en la base principal.

## Cierre visual con Chrome local

Chrome 157.0.8103.38 se ejecutó en modo headless con WSGI real, SQLite
compartida en memoria, medios y perfil temporales. Se crearon exclusivamente
cinco inscripciones ficticias dentro de esa base. El logotipo de QA fue
ficticio; la plantilla mantuvo la ruta privada del logotipo configurado.
El control de conexión y el cotejo de huellas confirmaron que SQLite principal,
`.env` y el logotipo oficial no cambiaron. El servidor y Chrome se cerraron.

Se generaron diez PDF, entrega inicial y reimpresión de cada operación. Chrome
recibió papel carta vertical, escala `1` y encabezados/pies desactivados. El
renderizado de PDF confirmó **612 × 792 puntos y una página por archivo** en
los cinco casos: 1, 2, 5 y 10 mensualidades, y enero/marzo/junio no
consecutivos. Se inspeccionaron las páginas renderizadas: dos copias legibles,
desglose y total coherentes, línea central de corte, sin cortes ni
superposiciones. La primera entrega de un estudiante y un encargado nuevos
mostró dos claves ficticias solo arriba; al reutilizar al encargado, mostró
solo la clave ficticia del estudiante. Las cinco reimpresiones carecieron de
claves. No se guardaron contraseñas generadas por Django en la evidencia.

La revisión detectó «Cortar aquí» duplicado en la línea; se retiró el texto
repetido de las dos plantillas y se imprimió nuevamente. Una impresión
intermedia de la ruta GET salió en dos páginas porque el guion de QA imprimió
antes de que terminara de cargar su CSS; el guion ahora espera la hoja de
estilos. La pasada final y los PDF renderizados confirmaron una página en
entrega y reimpresión para todos los escenarios. No se cambió lógica funcional.

Estado de Cuenta, Resumen gráfico y Listado de inscripciones se capturaron
en **1440, 1024, 390 y 320 px**. La inspección mostró contenido legible,
estados y gráficas reales de los datos ficticios, sin desbordamiento horizontal,
imágenes rotas ni errores JavaScript detectados. Las siete pruebas focalizadas
posteriores al ajuste visual aprobaron. Toda la evidencia y el renderizador
quedaron excluidos en `tmp/csapre03/`; no se repitió la suite integral de 456.
La etapa queda lista para el commit local, sin push ni despliegue.
