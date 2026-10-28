# CSA-BEC-01: becas internas y externas

Fecha: 28/10/2026. Colegio Santiago Apóstol, rama main.

## Cierre anterior

Se revisaron CSA-DOC-02, su alcance y las exclusiones de base, secretos, respaldos, medios y temporales. Aprobaron 12 comprobaciones focalizadas documentales/reportes en SQLite aislada (45.893 s). Se creó exclusivamente el commit local **f103cf5**, «CSA-DOC-02: matriz documental y verificacion fisica 2027». Las becas quedan en cambios separados, sin commit ni push.

## Solicitud, vigencia y autorización

BecaEstudiante pertenece a una inscripción; estudiante y ciclo se obtienen de ella, sin duplicar identidades. Conserva tipo, porcentaje o monto fijo externo, meses enero–octubre, tercero cuando corresponde, motivo, solicitante, autoridad, fechas y token de solicitud. HistorialBeca registra solicitudes, aprobación, rechazo, finalización y aplicaciones explícitas a cuotas.

No se trasladan becas entre ciclos ni se mezclan coberturas. Se rechazan porcentajes fuera de (0,100], coberturas sin valor monetario representable, importes que excedan la mensualidad, rangos incompatibles y solicitudes/aprobaciones superpuestas. El monto fijo externo sustituye al porcentaje; no se suman ambos. Las becas solicitadas o aprobadas conservan sus datos: una nueva propuesta requiere un registro nuevo y resolver primero los conflictos.

Secretaría y Dirección pueden solicitar y consultar. Dirección resuelve; quien solicitó no puede aprobarse a sí mismo. Si Dirección registra una solicitud, otra cuenta de Dirección debe resolverla. Coordinación, Docente y cuentas técnicas no reciben acceso financiero por esta implementación. Se reutilizan roles y permisos institucionales, sin concesiones a usuarios reales.

El formulario de inscripción incorpora Estudiante becado y campos condicionales. La solicitud es atómica con la preinscripción; no cambia el importe de matrícula, no formaliza y no reemplaza su primer pago. La ficha permite solicitar posteriormente y consultar el panel Becas e historial. Las acciones son POST con CSRF y permisos comprobados nuevamente en los servicios.

## Mensualidades y conservación

La tarifa oficial permanece en importe_historico. Cada cuota conserva descuento_beca, cobertura_externa, vínculo y copia de la autorización aplicada; importe_neto es tarifa menos descuento. Se utiliza Decimal y redondeo monetario a centavos, sin alterar tarifas académicas.

- Interna: reduce exclusivamente el neto exigible. Al 100 % se muestra Cubierta por beca (sin cobro); no existe pago ficticio, comprobante ni entrada de caja.
- Externa: conserva el neto completo. El compromiso del tercero no disminuye el saldo. Porcentaje y monto fijo quedan documentados, sin contabilizarlos como recaudación.

El generador existente prepara enero–octubre al formalizar la inscripción. Aplica una beca solamente si está aprobada, corresponde a esa inscripción/mes y no es retroactiva. Consultar una ficha no genera obligaciones. Aprobar o finalizar después de generar cuotas **no cambia ninguna cuota existente**.

Dirección dispone de revisión individual con diferencias, confirmación, motivo y comprobante firmado de la intención con caducidad. El servidor revalida la cuota bajo la transacción de inscripción. Solo se admite la primera aplicación a una cuota actual/futura habilitada, sin beca previa, pagos históricos ni parcialidades pendientes/aprobadas. Se preserva el neto anterior en la evidencia. No se reemplazan becas ya aplicadas, no se reabren cuotas pagadas ni se producen devoluciones automáticas. La finalización impide futuras aplicaciones automáticas; no retira descuentos históricos.

La fecha de referencia es local de Guatemala. La inscripción debe estar vigente y las correcciones académicas pendientes se resuelven antes de aplicar un beneficio. Se reutiliza el bloqueo/transacción de mensualidades; no existe un segundo motor de obligaciones o caja.

## Efectivo de terceros

El origen del efectivo acompaña la solicitud de parcialidad, autorización, cobro y comprobante. El nombre del tercero se obtiene de la autorización conservada por la cuota, no de un campo libre del cobro. Los pagos externos no exceden la cobertura pendiente ni el saldo total; admiten abonos sucesivos.

Se conserva la política de parcialidades: todo abono inferior al saldo requiere autorización vigente de Dirección para ese importe, cuota y cajero. Una beca externa no concede por sí sola permiso de parcialidad. El cobro requiere habilitación de caja, jornada y confirmación de efectivo; utiliza el mismo PagoMensualidad y su única entrada en Caja General. El reintento idéntico devuelve el pago previo.

Las reversiones siguen el procedimiento existente; se descuentan de los cobros vigentes y reabren el saldo correspondiente, sin inventar devolución física. Cajero y tercero permanecen en el comprobante original.

Los pagos previos a esta etapa reciben solamente el nuevo marcador neutro «Histórico sin clasificación». No se infiere quién entregó ese dinero ni se reescriben sus columnas históricas.

## Estado de cuenta y reportes

Mensualidades y estado de cuenta distinguen tarifa oficial, descuento institucional, neto, compromiso externo, pagos reales de tercero/familia y saldo pendiente. El reporte también separa pagos históricos sin clasificación. Recaudación identifica origen y tercero conservando cajero, reversión y entrada física, sin sumar nuevamente el desglose de terceros a los ingresos.

El dashboard descuenta las becas internas del saldo exigible, manteniendo la misma recaudación real. Los resúmenes aprovechan los pagos ya consultados: no añaden consultas por cada cuota para desglosar origen.

No se implementó mora. La separación de tarifa, descuento, obligación neta, cobros y saldo permite una etapa posterior; siguen pendientes CSA-MORA-01 y CSA-07. No se añadieron fechas de entrega documental, depósitos ni pasarelas.

## Verificación y migración

Se conservaron los métodos de prueba anteriores y se agregaron exactamente seis, con variantes para porcentajes/100 %, cobertura fija/porcentual externa, abonos reales, reintentos, reversión, permisos, CSRF, conservación, revisión explícita por HTTP, reportes y dashboard.

Las primeras focalizadas detectaron una importación local que ocultaba uuid y una exclusión ORM de una beca todavía no guardada; se corrigieron. Un comando de validación nombró test_dashboard en vez de test_dashboard_indicadores: sus 55 pruebas reales aprobaron, pero la carga de ese módulo falló. Se ejecutó después el módulo correcto; 11 pruebas aprobaron (37.164 s). La revisión individual por HTTP aprobó (1 prueba, 3.440 s). El alcance final de becas, mensualidades, reportes y dashboard aprobó **25 pruebas, cero omisiones, fallos o errores, 62.010 s, salida 0**.

Chrome 156.0.8078.48 completó seis comprobaciones sobre servidor/base en RAM, medios y perfil temporales: casilla y campos de inscripción, aprobación con CSRF, ficha/mensualidades, comprobante de tercero, estado de cuenta y panel móvil a 390 px. El cierre de Chrome produjo un aviso de conexión cerrada del servidor temporal después de completar las comprobaciones. La base principal permaneció intacta.

El SQL de pagos.0008_becas_estudiante es aditivo. SQLite reconstruye tablas mediante copia de columnas; incorpora valores neutros a cuotas y pagos anteriores. No contiene un proceso de asignación de becas ni recalcula saldos.

Antes de migrar se creó el respaldo consistente **backups/pre_csa_bec01_20261028_152212.sqlite3**, 1,314,816 bytes, SHA-256 215fcd9a090fd8a9747c2ff90c20fd1913fd54aa4aa44f9b863368856f705113. Integridad correcta y cero claves huérfanas; 40 migraciones previas. Las 49 tablas y archivos privados coincidían con las huellas iniciales. El respaldo permanece excluido de Git.

La suite integral se ejecutó **una sola vez** sobre el código final: **384 pruebas, cero omisiones, cero fallos y cero errores, 350.842 s, salida 0**. Conserva las 378 anteriores y añade seis. Después solo se actualizó este documento y se aplicó el esquema autorizado; no hubo cambios funcionales posteriores.

Se aplicó únicamente **pagos.0008_becas_estudiante**: **41 migraciones aplicadas**. La comparación contra el respaldo verificó las columnas y filas preexistentes de las 48 tablas de datos. Se admitieron exclusivamente dos nuevos tipos técnicos de Django (BecaEstudiante e HistorialBeca) y el registro de la migración; las filas previas de tipos y todos los permisos permanecen iguales.

Estado real final: **6 estudiantes, 6 inscripciones, 40 mensualidades históricas, 0 pagos de mensualidad, 0 becas y 0 eventos de beca**. Las cuotas tienen descuento/cobertura cero y ninguna beca aplicada. Los pagos de matrícula, Caja General, arqueos, custodias, tarifas, documentación y demás datos preexistentes permanecen exactamente iguales. Archivos privados y fotografías intactos. Integridad SQLite correcta y cero claves huérfanas.

Controles finales: **check sin problemas**, **makemigrations --check --dry-run: No changes detected**, **migrate --plan sin operaciones pendientes**, **git diff --check limpio**. No se concedieron permisos reales ni se ejecutaron operaciones financieras en la base principal.

Git final: rama **main**, HEAD **f103cf5**. CSA-BEC-01 permanece sin staging ni commit. No hubo push ni despliegue.

## Archivos

Nuevos beca_models.py, beca_services.py, beca_forms.py, beca_views.py y beca_urls.py en pagos; migración 0008; seis métodos en test_becas.py; plantillas pagos/becas; script de campos condicionales inscripciones/js/becas.js y este documento. Integración en inscripción, mensualidades, comprobantes, reportes e indicadores existentes.

## Decisiones conservadas

No se combinan becas internas/externas. La sustitución de una beca ya aplicada, retroactividad y redistribución del compromiso hacia otro tercero requieren una política y procedimiento posteriores; esta etapa no los improvisa. Las cuotas ya generadas necesitan revisión individual expresa. No se asignaron becas reales ni se alteraron pagos, caja, arqueos, custodias, tarifas, permisos, documentos, fotografías, logo o configuración institucional. Sin despliegue, flush o push.
