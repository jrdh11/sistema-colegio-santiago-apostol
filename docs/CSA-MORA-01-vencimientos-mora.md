# CSA-MORA-01: vencimientos y mora de mensualidades

Fecha: 28/10/2026. Colegio Santiago Apóstol, rama main.

## Cierre anterior y alcance

Se revisó CSA-BEC-01 y la exclusión de SQLite, secretos, fotografías, respaldos y temporales. Aprobaron 12 pruebas focalizadas de becas/reportes en SQLite aislada (31.616 s). Se creó únicamente el commit local **d257806**, «CSA-BEC-01: becas internas y externas». La etapa de mora permanece separada y sin commit; no hubo push.

La mora reutiliza las obligaciones, autorizaciones de parcialidad, cobros, comprobantes, anulaciones y Caja General existentes. No modifica tarifas, becas, documentación, fotografías, permisos reales ni configuración institucional preexistente. No implementa CSA-07, cuotas extraordinarias, depósitos o devoluciones físicas.

## Días hábiles y configuración

Por ciclo se calculan el quinto día hábil (vencimiento inclusivo) y el sexto (inicio de mora). La base es lunes–viernes, excluyendo las fechas inhábiles que Dirección registre con motivo. Se utilizan fechas locales de Guatemala; no se importan ni suponen feriados. Enero conserva vencimiento informativo, pero nunca genera mora. Solo se consideran las mensualidades de enero a octubre existentes.

Sin fechas inhábiles, febrero de 2027 vence el viernes 5 y su sexto día hábil es lunes 8. Si Dirección registra el 1 de febrero como inhábil, las fechas pasan a 8 y 9. Este último es únicamente un ejemplo sintético de pruebas, no un feriado cargado en la base real.

Desde Administración institucional se accede a Configuración de mora. Solo Dirección ordinaria autorizada puede habilitar/deshabilitar, registrar o retirar fechas y consultar el historial. La cuenta técnica, Secretaría, Coordinación y Docente no reciben esa facultad. Cada cambio exige confirmación y motivo; conserva ciclo, versión, actor, fecha/hora y calendario. Un formulario desactualizado se rechaza. Se reutiliza la serialización SQLite institucional, junto con transacciones y unicidad por ciclo/versión.

La ausencia de configuración significa **deshabilitada** y consultar no crea una fila. La primera activación inicia su vigencia en ese instante. Para una cuota, la activación debe ser anterior o igual al comienzo local de su sexto día hábil. Activar después, incluso durante ese sexto día, no recupera el cargo de esa cuota. Una mensualidad creada después del corte tampoco recibe un cargo retroactivo.

Desactivar impide cargos nuevos; conserva los registrados y permite recibir su saldo pendiente. Para modificar días inhábiles se deshabilita primero. Reactivar inicia una vigencia nueva, sin recuperar meses cuyo corte ya pasó. Las fechas de cargos confirmados permanecen congeladas en su evidencia.

## Elegibilidad, registro y excepciones

La estimación requiere inscripción válida formalizada, cuota habilitada, saldo principal neto positivo al corte y actualmente, mes febrero–octubre, calendario/vigencia aplicables y ausencia de cargo o excepción. El saldo al corte considera los pagos y las anulaciones vigentes en ese instante. Haber pagado íntegramente dentro del plazo impide generar mora; también se evita crear un cargo nuevo cuando el principal ya está totalmente cubierto.

Un GET solo presenta vencimiento, estimación e incidencias; no genera cargos, cuotas ni caja. Dirección o un cajero habilitado pueden confirmar expresamente el cargo por POST. CargoMora conserva Q25.00, cuota única, configuración, fechas, fundamento, calendario aplicado y responsable. Repetir la confirmación devuelve el mismo cargo. No hay cobro diario ni mora sobre mora.

Dirección puede registrar una excepción motivada para una cuota sin cargo previo. Es evidencia inmutable y no borra cargos ni pagos. Esta etapa no incluye revocación de excepciones o condonación posterior de cargos registrados; requerirían un procedimiento institucional adicional.

Ejemplo: principal pendiente Q100.00 al sexto día hábil, con vigencia válida, produce una estimación Q25.00. Al confirmarla, quedan Q100.00 de principal y Q25.00 de mora registrada: total Q125.00. Reabrir la ficha no añade otros Q25.

## Becas y responsabilidad externa

Una beca interna utiliza el neto histórico de la cuota. Tarifa Q250.00 menos 40 % = Q150.00 de principal; si se paga a tiempo no hay mora. Con beca interna del 100 % no existe principal exigible ni cargo.

El compromiso externo no es un pago. Si al corte sigue pendiente parte de la cobertura del tercero, se presenta una incidencia para decisión institucional y no se materializa automáticamente una penalización para la familia. Esta protección conservadora también se aplica cuando hay saldo familiar simultáneo. Si el tercero cubrió su compromiso a tiempo y solo queda principal familiar, se aplican las reglas ordinarias. No se cobran cargos de mora con origen TERCERO mientras no exista una política explícita de responsabilidad.

Las aplicaciones posteriores de beca no reemplazan una obligación con cargo registrado. Se conservan las autorizaciones y abonos externos existentes.

## Efectivo, comprobantes y reportes

PagoMensualidad conserva monto como efectivo total y añade monto_mora y referencia al cargo; principal recibido es la diferencia. Los registros anteriores reciben cero y referencia nula, sin alterar sus valores históricos. El comprobante nuevo separa principal y mora; los anteriores no muestran un desglose ficticio.

Puede recibirse principal y mora en un solo cobro y una sola entrada física de Caja General. También puede pagarse únicamente el cargo, incluso mediante abonos hasta su saldo, sin reducir principal. El principal parcial sigue requiriendo su autorización vigente de Dirección para cuota, importe y cajero. Confirmar una beca o un cargo no habilita cobros. Los reintentos idénticos conservan el pago original.

El servicio valida saldo, responsabilidad, autorización, jornada y efectivo dentro de la transacción. Una solicitud inválida no deja un cargo huérfano del cobro. Un pago válido del principal puede dejar mora registrada pendiente si no se recibe ese importe; nunca se simula dinero.

Las anulaciones administrativas conservan el comprobante original, reabren los saldos de principal/mora correspondientes y no generan una devolución física ni otra entrada de caja.

La ficha muestra vencimiento, estado y deuda registrada; distingue la estimación no registrada. El estado de cuenta conserva tarifa oficial, descuento, principal neto/recibido/pendiente, mora registrada/pagada/pendiente y total. Reportes por fecha y cajero separan la mora sin sumarla dos veces a recaudación. Dashboard conserva efectivo real y añade únicamente deuda de mora registrada a los saldos. No suma estimaciones o promesas de terceros.

Las operaciones esenciales utilizan formularios del servidor con CSRF y permisos revalidados. La interfaz conserva los estilos institucionales y no requiere JavaScript para configurar, confirmar o cobrar.

## Pruebas e interfaz

Se conservaron los 384 métodos anteriores y se añadieron exactamente seis con variantes: días hábiles, enero, calendario, roles/CSRF, activación sin retroactividad, cargo único, GET sin escrituras, excepciones, becas, parcialidades, cobro combinado, reintento, abonos del cargo, anulación, comprobante, reportes y caja.

La primera ejecución de las seis nuevas aprobó (19.497 s). El alcance de integración aprobó 39 pruebas (26.365 s). Tras ajustar los desgloses por cajero y estados, la revalidación focalizada aprobó **39 pruebas, cero omisiones, fallos o errores, 102.668 s, salida 0**.

Chrome **156.0.8078.48**, con perfil temporal y SQLite en RAM, completó seis comprobaciones: activación con CSRF, estimación/registro explícito, cobro combinado y comprobante, estado de cuenta, ficha/liquidación móvil a 390 px y formulario sin JavaScript. Se inspeccionaron capturas de escritorio y móvil. El primer guion expiró su sesión sintética al adelantar el reloj; se corrigió exclusivamente la preparación temporal. Al cerrar Chrome hubo un aviso de conexión cerrada del servidor temporal después de completar las comprobaciones, salida 0. Las huellas de SQLite principal y archivos privados permanecieron iguales.

## Esquema y conservación

Se revisó el SQL de pagos.0009_vencimientos_mora: tres tablas nuevas de configuración, cargo y excepción; dos campos de desglose en PagoMensualidad y restricciones de consistencia. SQLite reconstruye la tabla de pagos copiando sus columnas originales y añade valores neutros. No hay migración de datos que active mora, cree cargos o recalcule obligaciones.

Respaldo consistente previo: **backups/pre_csa_mora01_20261028_155357.sqlite3**, **1.359.872 bytes**, SHA-256 **86c7032d1fbf0f5387f954abe7dfa7536fc6506586b92a92bd975c8528eca5a6**. Integridad correcta y cero claves huérfanas. Antes del respaldo se compararon todas las tablas y archivos privados con las huellas iniciales: idénticos. El respaldo permanece excluido de Git.

La suite integral se ejecutó **una sola vez** sobre el código final: **390 pruebas, cero omisiones, cero fallos y cero errores, 277.296 s, salida 0**. Se conservan las 384 anteriores y se añaden seis. Después solo se actualizó este documento y se aplicó el esquema; no hubo cambios funcionales posteriores.

Se aplicó únicamente **pagos.0009_vencimientos_mora**: **42 migraciones aplicadas**. La comparación con el respaldo conservó las filas y columnas preexistentes de 50 tablas de datos. Solo se admitieron tres nuevos tipos técnicos de Django (ConfiguracionMora, CargoMora y ExcepcionMora) y el registro de la migración. Todos los permisos anteriores permanecieron iguales.

Estado principal final:

| Elemento | Conteo |
| --- | ---: |
| Estudiantes | 6 |
| Inscripciones | 6 |
| Mensualidades históricas | 40 |
| Pagos de mensualidad | 0 |
| Becas y eventos de beca | 0 |
| Configuraciones/activaciones de mora | 0 |
| Cargos de mora | 0 |
| Excepciones de mora | 0 |

La ausencia de configuración mantiene el módulo **deshabilitado**. Los pagos de inscripción, Caja General, arqueos, custodias, tarifas, documentación y restantes registros preexistentes coinciden exactamente con el respaldo. Los archivos privados y fotografías permanecen intactos. Integridad SQLite correcta y cero relaciones huérfanas.

Controles finales: **check sin problemas**, **makemigrations --check --dry-run: No changes detected**, **migrate --plan sin operaciones pendientes**, **git diff --check limpio**. Se comprobaron además sintaxis Python, UTF-8 y ausencia de espacios finales en los archivos intervenidos, incluidos los nuevos.

Git final: rama **main**, HEAD **d257806**. CSA-MORA-01 queda sin staging ni commit. Respaldos y temporales continúan excluidos de Git. No hubo push, flush, despliegue ni operaciones financieras reales.

## Archivos y decisiones pendientes

Nuevos mora_models.py, mora_services.py, mora_forms.py, mora_views.py y mora_urls.py en pagos; migración 0009; seis métodos de prueba en test_mora.py; plantillas pagos/mora y este documento. Integración en modelos/servicios/formularios/vistas mensuales, becas, anulaciones, reportes, indicadores, dashboard y enlace institucional. No se modifica el motor físico de Caja General.

Dirección debe revisar y registrar el calendario institucional antes de una activación real. Sigue pendiente determinar responsabilidad por incumplimiento del tercero financiador. Las excepciones posteriores a un cargo y la reasignación de mora a un tercero requieren política y autorización adicionales. No se improvisan retroactividad, condonación ni reintegros.

CSA-07 continúa pospuesta. La mora real permanece deshabilitada; no se registraron cargos ni pagos reales.
