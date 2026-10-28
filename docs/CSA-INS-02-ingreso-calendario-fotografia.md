# CSA-INS-02: procedencia, calendario y fotografía

Fecha: 28/10/2026. Proyecto Colegio Santiago Apóstol, rama main.

## Estado previo y Git

El directorio confirmado fue sistema-colegio-santiago-apostol. El estado inicial estaba limpio: CSA-INS-UX-01 ya estaba registrado en 870a2a0, «mejoras operativas del formulario de inscripcion». Se revisó su alcance y la exclusión de base, secretos, fotografías, respaldos y temporales. No se creó un commit duplicado. CSA-INS-02 queda sin commit; no hubo push ni despliegue.

## Procedencia y plazos

Se conserva estudia_en_colegio como asistencia al colegio el año anterior. La modalidad explícita distingue reingreso, nuevo ingreso con estudios anteriores, primer ingreso sin estudios anteriores y traslado durante el ciclo. Los expedientes históricos quedan pendientes de revisión; no se clasifican por existir previamente.

Los antecedentes de grado anterior, Preparatoria y disponibilidad de código personal admiten información pendiente. El código efectivo sigue en Estudiante. El traslado utiliza establecimiento y tipo existentes, más inicio del ciclo en origen, fecha, referencia y actor verificador. La validación es del servidor; no basta cambiar una etiqueta para formalizar después del corte. Las modificaciones de procedencia pasan por la corrección autorizada y auditada existente, con aprobación de Dirección.

El ciclo 2027 tiene fecha ordinaria inclusiva 31/03/2027, sujeta a validación institucional. Dirección configura por ciclo los plazos y referencia mediante /inscripciones/calendario/<id>/, con motivo, control de edición concurrente y auditoría. No se asigna esta fecha a otros ciclos. La preparación anticipada permanece permitida.

El formulario de formalización y el primer cobro verifican el límite con fecha local de Guatemala. Después del corte solo puede formalizarse traslado válido y administrativamente verificado, dentro de los plazos de traslado y fin de ciclo configurados. Los abonos de matrículas ya formalizadas conservan su contrato histórico. Las diez reglas documentales y sus documentos aplicados no cambian.

Pendiente: Dirección debe verificar el calendario oficial aplicable a 2027 y configurar el plazo de traslados correspondiente. La [página oficial del MINEDUC](https://www.mineduc.gob.gt/mineduc/es/calendario-escolar) consultada no permitió confirmar una fecha ordinaria de 2027; no se extrapoló la de 2026.

## Fotografía: causa reproducida y solución

Chrome reprodujo que el JavaScript anterior descartaba una captura pendiente al guardar sin pulsar «Usar fotografía». La imagen no llegaba como archivo al servidor. No se atribuye ese recorrido concreto al usuario sin evidencia de su sesión; los seis expedientes locales no tenían fotografía asociada.

Ahora el envío se detiene mientras exista una captura pendiente, conserva la vista previa y pide confirmarla. Al confirmar, tanto webcam como archivo usan la validación y almacenamiento privados existentes. La ficha muestra la imagen actual con proporción conservada; si falta el archivo o falla la carga, muestra un estado vacío. Se mantiene autorización y caché no-store; no se publica MEDIA ni se duplican archivos.

Una captura anteriormente descartada no puede recuperarse desde el expediente: deberá capturarse y confirmarse de nuevo. No se modificaron fotografías reales.

## Verificación

Se agregaron exactamente seis métodos de prueba y se conservaron los métodos anteriores. Se ajustaron exclusivamente los datos explícitos de procedencia de fixtures temporales existentes.

- Alcance focalizado: 75 pruebas, cero omisiones/fallos/errores, 64.161 s.
- Revalidación final afectada: 14 pruebas, cero omisiones/fallos/errores, 14.559 s.
- Suite integral, ejecutada una vez al finalizar: 372 pruebas, cero omisiones/fallos/errores, 286.715 s, salida 0.
- Chrome 156.0.8078.48: siete comprobaciones correctas, con webcam simulada, formulario/modalidad, corte ordinario, ficha con/sin foto, acceso privado y ausencia de desbordamiento móvil. Perfil, servidor, medios y datos aislados; no se utilizó información ficticia en SQLite principal.

## Migraciones y preservación

Antes de migrar se creó backups/pre_csa_ins02_20261028_002809.sqlite3 (1.249.280 bytes), mediante respaldo SQLite consistente, con integridad correcta y cero claves huérfanas.

Se aplicaron academico.0002_ingreso_calendario e inscripciones.0003_ingreso_calendario: 39 migraciones aplicadas en total. Las comparaciones de cantidades y huellas de todas las columnas preexistentes de 48 tablas confirmaron conservación exacta, excluyendo únicamente el registro esperado de las nuevas migraciones. Los seis estudiantes y seis inscripciones se preservaron. También se conservaron archivos privados y configuración de entorno. No se cambiaron pagos, caja, tarifas ni documentos históricos.

Controles finales: check sin problemas; makemigrations --check --dry-run: No changes detected; migrate --plan sin operaciones pendientes; integridad SQLite correcta; cero claves huérfanas; git diff --check limpio. Respaldo y evidencias temporales permanecen excluidos de Git.

CSA-07 continúa pospuesta. No hubo flush, despliegue, commit de esta etapa ni push.
