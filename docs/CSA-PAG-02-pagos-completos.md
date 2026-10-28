# CSA-PAG-02: pagos completos y financiamiento externo

Fecha: 28/10/2026. Colegio Santiago Apóstol, rama main.

## Cierre de CSA-MORA-01

Se revisaron los cambios de mora, su migración, pruebas y exclusiones de SQLite, secretos, medios, respaldos y temporales. Aprobaron 12 pruebas focalizadas de mora/reportes en SQLite aislada (10.495 s). Se creó únicamente el commit local **36bd13a**, «CSA-MORA-01: vencimientos y mora de mensualidades». CSA-PAG-02 permanece separado, sin staging ni commit; no hubo push.

## Pago completo obligatorio

El servicio de mensualidades exige liquidar exactamente el saldo principal neto y toda la mora exigible en la operación. El importe procede del servidor y de la intención conservada en la sesión; se revalida al confirmar. No existe captura libre de un importe parcial. Sin confirmación de recepción efectiva no se registra dinero.

Se retiraron las acciones de solicitud, aprobación y cobro de parcialidades mensuales. Sus rutas rechazan nuevas operaciones y los servicios también las impiden. Una autorización antigua no habilita un nuevo abono. Las solicitudes y sus resoluciones históricas permanecen consultables. No se alteró el procedimiento de pago de inscripción ni sus autorizaciones.

| Caso | Nuevo cobro permitido |
| --- | --- |
| Tarifa Q250 sin beca ni mora | Q250 completos. |
| Beca interna aprobada del 40 % sobre Q250 | Q150 completos; los Q100 son descuento, no efectivo. |
| Beca interna del 100 % | Sin cobro ficticio; permanece cubierta por beca. |
| Cobertura externa prevista Q150 y familiar Q100 | Q250 completos; ninguna promesa reduce la deuda. |
| Abono histórico válido Q100 sobre Q250 | Liquidación del saldo Q150, sin reescribir el abono. |
| Principal pendiente Q100 y mora exigible Q25 | Q125 en una operación completa. |

No hay anticipos transitorios para completar una cuota. Si el principal ya está cubierto y queda un cargo histórico de mora, solo se admite liquidar todo ese saldo de mora. Las anulaciones conservan su procedimiento administrativo y no simulan una devolución física.

## Beca interna y financiamiento externo

La beca interna conserva solicitud, aprobación por Dirección, separación solicitante/aprobador, descuento histórico y revisión financiera expresa de cuotas existentes. Secretaría no puede autorizar descuentos internos. No se mezclan automáticamente coberturas internas y externas.

El financiamiento externo se guarda como **REGISTRADA — Financiamiento externo registrado**, sin autoridad ni fecha de aprobación ficticias. Secretaría autorizada y Dirección pueden registrarlo en la inscripción o ficha y modificar su información posteriormente. Se conservan cobertura prevista porcentual o fija, meses, financiador, motivo, actor y fecha. Registrar o modificar no genera efectivo, no formaliza matrícula ni altera su precio.

La edición informativa conserva identidad de la inscripción y ciclo, usa confirmación y revisión firmada contra cambios concurrentes, y añade evidencia anterior/posterior al historial. Permite finalizar el registro. Un registro externo antiguo aprobado conserva su evidencia anterior; no se migran automáticamente sus estados. La corrección explícita deja el nuevo estado informativo y la auditoría correspondientes.

Las cuotas existentes no se reescriben por cambios de financiamiento. La consulta muestra la cobertura informativa vigente para el mes, separada del neto y de los cobros. Las instantáneas ya almacenadas permanecen intactas. Los comprobantes conservan el financiador y aportes que tenían cuando se emitieron. Registrar financiamiento no concede habilitación de caja ni permisos adicionales.

## Aportes dentro de un solo cobro

El cajero selecciona Familia, Tercero financiador o Mixto. Para Mixto ambos aportes son positivos y suman exactamente el efectivo completo, incluida la mora que se liquida. La suma visible es una ayuda; el servidor valida con Decimal y centavos.

Cuando existe financiamiento externo vigente se reutiliza su identificación. Sin ese registro puede identificarse al tercero que efectivamente aporta el dinero, sin crear automáticamente una beca. La aportación real no está limitada por una promesa previa: debe reflejar el efectivo recibido, no una autorización especial de cobertura.

Cada operación produce **un PagoMensualidad, una entrada física de Caja General y un comprobante**. Los campos aporte_familia/aporte_tercero desglosan ese mismo monto; no generan nuevos ingresos. El cajero receptor permanece identificado. Los pagos anteriores mantienen ambos campos en NULL y su clasificación histórica; no se infiere el aportante de efectivo antiguo.

## Mora, historial y concurrencia

Se mantienen los cinco días hábiles, inicio en el sexto, enero exento, Q25 una sola vez, excepciones, activación exclusiva de Dirección, estado inicial deshabilitado y ausencia de retroactividad automática. Se retira únicamente el bloqueo por compromiso externo pendiente: la mora corresponde a la obligación, sin atribuir responsabilidad personal a familia o financiador.

Los GET no materializan cargos. Una mora estimada elegible requiere confirmación expresa en el POST; el cobro y el cargo se confirman atómicamente. Si falla el importe, la caja o cualquier validación, no queda un cargo creado por ese intento ni se registra efectivo. La mora ya registrada se liquida completa junto con el saldo principal.

Se conservan el mutex/transacción institucional, permisos actuales, jornada, CSRF y tokens idempotentes. El mismo reintento devuelve el comprobante previo; otro token no permite cobrar una cuota liquidada. Una competencia SQLite devuelve un rechazo recuperable, sin propagar un bloqueo técnico ni duplicar dinero. La prueba concurrente usa dos conexiones independientes.

Las reversiones reabren los saldos originales de principal y mora. No cambian los aportes ni comprobantes del pago anulado. No se modifican custodia, arqueos ni el motor físico de Caja General.

## Interfaz y reportes

Mensualidades muestra «Total de mensualidad a pagar», principal, mora y saldo resultante cero. Los campos de aportación mixta permanecen disponibles mediante formulario de servidor; JavaScript solo ayuda a visualizar la suma. Ficha e inscripción distinguen el registro externo de la aprobación interna.

Comprobante y estado de cuenta separan descuento, principal, mora y efectivo de cada origen. Los aportes por origen describen el efectivo total recibido, incluida la mora, sin asignar responsabilidad del cargo. Los reportes conservan cajero, reversiones y recaudación real: el desglose de familia/tercero está incluido en el total y no se vuelve a sumar. Dashboard reutiliza su cálculo de efectivo y deuda; no se añadieron indicadores ni promesas como ingresos.

## Pruebas aisladas e interfaz

Se conservaron los 390 métodos anteriores y se añadieron exactamente seis: pago completo; neto interno; registro/edición externa sin aprobación; pago mixto; rechazo de autorización antigua y saldo histórico; mora/reintento/reversión/concurrencia. Incluyen falta de confirmación del efectivo, cajero sin habilitación, CSRF, edición obsoleta y ausencia de dinero al registrar financiamiento.

Las pruebas antiguas de parcialidades ahora preparan evidencia histórica explícita mediante un helper exclusivo de SQLite temporal; siguen verificando sus importes, reversión, caja e historial. No se relajó el servicio de producción para construir fixtures ni se ejecutaron datos sintéticos en SQLite principal.

Las primeras focalizadas detectaron una validación de estado que aún exigía aprobación externa, una comparación de reintento desalineada y la preparación de datos iniciales tras el flush interno de TransactionTestCase. Se corrigieron. La revisión HTTP/Chrome detectó que el estilizado validaba el campo tipo antes de fijarlo como externo; ahora se declara oculto y no editable desde la definición del formulario. La competencia simultánea detectó un bloqueo SQLite previo al mutex, que ahora recibe el mismo rechazo recuperable existente.

Alcance focalizado final: **113 pruebas, cero omisiones, fallos y errores, 74.282 s, salida 0**. Comprende pagos, becas, mora, anulaciones, caja, reportes, inscripción HTTP/UX y dashboard.

Chrome **156.0.8078.48** completó siete comprobaciones: inscripción externa, ficha/historial, edición por Secretaría con CSRF, cobro mixto completo sin JavaScript, comprobante, estado de cuenta y presentación móvil a 390 px. Se inspeccionaron capturas. Servidor, SQLite, perfil y medios fueron temporales. Al cerrar Chrome hubo un aviso de conexión cerrada del servidor después de completar las comprobaciones, salida 0. Las huellas de la base principal y medios permanecieron iguales.

## Esquema y conservación

Se revisó el SQL de **pagos.0010_pagos_completos_financiamiento**. Añade dos importes anulables de aportantes, estado externo REGISTRADA, origen MIXTO y restricciones de consistencia. SQLite reconstruye las tablas de beca/pago copiando sus columnas; no hay migración de datos que registre financiamiento, reclasifique pagos o cambie obligaciones. Las filas antiguas conservan aportes NULL. No se crean modelos ni permisos nuevos.

Respaldo SQLite consistente verificado: **backups/pre_csa_pag02_20261028_162601.sqlite3**, **1.413.120 bytes**, SHA-256 **6d0388aaa53a50dd307c3697b3a37209f5ab7b9cc4e523438fb86c3608ad2b2c**. Integridad correcta, cero claves huérfanas y 42 migraciones previas. Antes del respaldo coincidían todas las huellas de tablas y archivos privados con el inicio de la etapa. El respaldo y las evidencias permanecen excluidos de Git.

La suite integral se ejecutó **una sola vez** sobre el código final: **396 pruebas, cero omisiones, cero fallos y cero errores, 117.265 s, salida 0**. Se conservan los 390 métodos anteriores y se añaden seis. Después solo se actualizó este documento y se aplicó el esquema autorizado; no hubo cambios funcionales posteriores.

Se aplicó exclusivamente **pagos.0010_pagos_completos_financiamiento**: **43 migraciones aplicadas**. La comparación con el respaldo confirmó conservación exacta de filas y columnas preexistentes de **53 tablas**; únicamente cambia el registro esperado de migraciones. No se añadieron tipos técnicos ni permisos.

| Estado real preservado | Conteo |
| --- | ---: |
| Estudiantes | 6 |
| Inscripciones | 6 |
| Mensualidades históricas | 40 |
| Pagos de mensualidad | 0 |
| Becas y eventos de beca | 0 |
| Configuraciones/activaciones de mora | 0 |
| Cargos y excepciones de mora | 0 |

Los pagos de inscripción, Caja General, arqueos, custodias, tarifas, documentación, permisos y demás registros anteriores permanecen iguales. Las fotografías y archivos privados conservan sus huellas. Integridad SQLite correcta; cero relaciones huérfanas. La ausencia de configuración mantiene la mora **deshabilitada**.

Controles finales: **check sin problemas**, **makemigrations --check --dry-run: No changes detected**, **migrate --plan sin operaciones pendientes**, **git diff --check limpio**. Se revisaron también UTF-8, sintaxis Python y espacios finales en archivos nuevos/modificados. No se ejecutó flush ni se registraron operaciones financieras reales.

Git final: rama **main**, HEAD **36bd13a**. CSA-PAG-02 queda sin staging ni commit. Respaldos, SQLite, secretos, fotografías y temporales continúan excluidos. No hubo push ni despliegue.

## Archivos y decisiones

Cambios en modelos, servicios, formularios, vistas y plantillas de becas/mensualidades; política de nuevas parcialidades; integración de mora y reportes; migración pagos.0010; ayuda visual pagos/js/aportes.js; seis métodos en test_pagos_completos.py y fixtures históricos/expectativas afectadas de pruebas anteriores; este documento.

No se requiere una aprobación especial de Dirección para el financiamiento externo o el cobro ordinario completo. No se implementan cuotas extraordinarias, depósitos, pasarelas, devoluciones ni CSA-07. Dirección mantiene pendiente la revisión del calendario antes de activar mora real; las excepciones posteriores a un cargo y condonaciones requieren un procedimiento adicional. No se registraron becas, cobros o cargos reales ni se activó mora.
