# CSA-PRE-02 — Credenciales y accesos familiares

Fecha: 8 de noviembre de 2026, America/Guatemala.

## Cierre anterior

CSA-PRE-01 quedó en el commit local `7a03cb19795a6fd35873c5cb4e10989c8df19ec4`, sin push. Se revisaron apellidos, parentescos, familias, SIRE, dos migraciones, exclusiones y cinco pruebas focalizadas antes de confirmarlo. El árbol quedó limpio para iniciar esta etapa.

## Cuentas en la inscripción

La inscripción pagada crea o reutiliza vínculos uno a uno entre la cuenta Django y las identidades concretas de estudiante y encargado. No se empareja por nombre, teléfono ni familia. La creación ocurre después de validar todos los conceptos y movimientos, dentro de la misma transacción de cobro. Si falla el cobro, no quedan cuentas ni expedientes parciales. Un reenvío usa la recepción original y no emite otra contraseña. La importación SIRE no llama a este servicio ni crea cuentas.

El nombre de usuario se obtiene de la primera letra del primer nombre y del primer apellido confirmado, sin tildes, espacios ni caracteres incompatibles. Ante una colisión se añade el primer entero disponible (`jdeleon`, `jdeleon1`, `jdeleon2`). La restricción única del usuario y la transacción de Caja General protegen los registros concurrentes. Los nombres originales permanecen intactos.

El formulario solicita nombres, primer apellido y segundo apellido del encargado nuevo, sin pedir una segunda copia del nombre completo. La búsqueda de personas existentes continúa asociada a la entrada de nombres y usa su selección firmada. Un encargado histórico sin componentes confirmados requiere que Dirección o Coordinación verifique esos datos mediante la ficha; el texto histórico se conserva y se registra la persona y hora de la confirmación. No se divide automáticamente el nombre libre. Si un estudiante histórico todavía tiene apellidos ambiguos, se usa el procedimiento de corrección académica antes de emitirle una cuenta nueva.

## Entrega y acceso

Se genera una contraseña temporal criptográfica para cada cuenta nueva y se almacena solo el hash de Django. Tras confirmar el efectivo, el POST muestra una vez los datos de entrega en una respuesta privada `no-store`. No se guardan contraseñas en sesión, URL, base de datos, auditoría ni comprobante recuperable. El comprobante institucional GET y su copia no contienen secretos. Si una cuenta del encargado ya existe, se reutiliza sin cambiar su contraseña. Al primer ingreso se obliga el cambio; si se pierde la contraseña, la autoridad académica puede generar otra mediante restablecimiento explícito y entrega inmediata. No se envía correo automático.

Las cuentas de estudiante y encargado tienen un panel mínimo y solo ven expedientes unidos por vínculos explícitos. Las rutas institucionales se rechazan en el servidor. Un docente vinculado tras verificación autorizada conserva su cuenta; inicia en contexto Docente y cambia mediante POST y CSRF al contexto Padre/Encargado. El contexto no asigna permisos. Un encargado vinculado a varias familias ve únicamente los estudiantes relacionados con su identidad de encargado. No se habilitan notas ni pagos en línea.

Si una cuenta familiar ya fue emitida antes de verificar que la misma persona es docente, la vinculación autorizada desactiva aquella cuenta, invalida su contraseña y conserva una fila de reasignación con las dos identidades y la autoridad responsable. El nombre de usuario anterior no se reutiliza. La contraseña docente se mantiene; su restablecimiento corresponde a Administración de usuarios. Los expedientes ya confirmados no reciben cuentas de oficio.

La entrega se integra como paso posterior inmediato al cobro y queda preparada para el formato de media hoja de CSA-PRE-03. Al imprimir el comprobante desde su ruta ordinaria no aparecen contraseñas. No se intenta reconstruir una contraseña antigua para reimpresión.

## Verificaciones y conservación

Se añadieron `usuarios.0007` y `usuarios.0008`, que crean cuatro tablas de vínculos y auditoría sin reconstruir tablas anteriores. El SQL se revisó. Antes de aplicar se creó el respaldo consistente excluido `backups/csa-pre-02-20261108-001931.sqlite3`, de 1.867.776 bytes y SHA-256 `a90b5bea5d7198df0334c897675d0e0e6cb09fcd4cee6820d2b16c91ef632e4a`. Un ensayo en copia aislada conservó las 71 tablas anteriores y dejó vacías las cuatro nuevas. Tras verificar otra vez la igualdad lógica con el respaldo, se aplicaron solo las dos migraciones a SQLite local: **57 aplicadas**, sin cuentas creadas. El cotejo posterior preservó todas las filas anteriores; integridad y claves foráneas correctas.

Las pruebas utilizan SQLite en memoria y medios temporales. Se conservan los 447 métodos anteriores y se añaden ocho escenarios de usuarios compuestos y colisiones, transacción y reenvío, reutilización de encargado, entrega y restablecimiento, contexto docente, CSRF, aislamiento y confirmación de nombre histórico. Los cambios en pruebas anteriores actualizan exclusivamente las expectativas de la respuesta privada inmediata y los datos ficticios que antes omitían apellidos estructurados.

Las pruebas focalizadas de PRE-01 aprobaron antes de su commit. Durante PRE-02 aprobaron las focalizadas de cuentas, inscripción, pagos, documentación y SIRE. La única suite integral final completada aprobó **455 pruebas en 195.511 segundos**, sin fallos ni errores: 447 anteriores más ocho nuevas. `manage.py check` no detectó problemas, `makemigrations --check --dry-run` no encontró cambios, `migrate --plan` quedó sin operaciones y `git diff --check` aprobó.

Git permanece en `main`, HEAD `7a03cb1`. El código, la migración, las pruebas y este informe de PRE-02 quedan sin staging ni commit para revisión. SQLite, `.env`, medios, fotografías, logotipo cargado, respaldo y evidencia temporal continúan excluidos. No hubo push, despliegue ni acceso al VPS. No se importó un archivo SIRE real ni se crearon cuentas en la base principal. La maquetación del comprobante de media hoja y cualquier habilitación de notas o pagos en línea siguen fuera de esta etapa.
