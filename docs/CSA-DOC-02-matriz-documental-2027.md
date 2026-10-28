# CSA-DOC-02: matriz documental 2027 y verificación de archivo

Fecha: 28/10/2026. Sistema Integral de Gestión Escolar, Colegio Santiago Apóstol.

## Revisión previa

Se confirmó el directorio sistema-colegio-santiago-apostol y la rama main. Las 14 comprobaciones focalizadas de CSA-INS-02 aprobaron en SQLite temporal (15.169 s). Se revisaron sus cambios y la exclusión de base, fotografías, secretos, respaldos y temporales. Se creó el commit local solicitado **b7c3c9f**, «CSA-INS-02: modalidades de ingreso calendario y fotografia». CSA-DOC-02 queda separado y sin commit; no hubo push.

## Matriz institucional

Se reutilizan los tipos de nacimiento, certificación de estudios y código personal, conservando su identidad y auditando sus nombres actualizados. Se añaden Diploma de Sexto Primaria y Diploma de Tercero Básico. DPI del Encargado, Contrato Firmado y Diploma del Nivel Anterior genérico quedan inactivos para nuevas listas; sus registros y evidencia histórica no se eliminan.

| Nivel y antecedente | Requisitos aplicables |
| --- | --- |
| Prekinder; primer ingreso sin estudios en Kinder/Preparatoria | Nacimiento. |
| Kinder/Preparatoria con estudios anteriores | Nacimiento; certificación si cursó el grado anterior; código si dispone de él. |
| Primero Primaria sin estudios anteriores | Nacimiento. |
| Primero Primaria con antecedentes | Nacimiento; certificación si cursó el grado anterior; código si cursó Preparatoria y dispone de él. |
| Segundo a Sexto Primaria | Nacimiento, certificación del grado anterior y código personal. |
| Primero a Tercero Básico | Los anteriores y Diploma de Sexto Primaria. |
| Las cuatro carreras de Diversificado | Los anteriores y Diploma de Tercero Básico. |

Los traslados utilizan su nivel, grado y antecedentes sin cambiar de modalidad. No se infiere procedencia de la existencia del expediente. La falta de respuesta determinante genera **Pendiente de definir requisito**. Una condición conocida falsa se presenta como **No aplica según antecedentes**, separada de la evidencia de recepción. Las listas pueden mostrar esos renglones informativos sin exigir su entrega. Declaraciones incompatibles con el grado requieren revisión, nunca una conclusión automática.

## Verificación física de reingresos

Las nuevas listas de reingreso tienen finalidad **Verificación en archivo**, con la indicación «Verificar documentación existente en el archivo físico del colegio». Cada documento pertinente comienza pendiente de verificar. Se permiten Verificado en archivo, No localizado y No aplica autorizado, con responsable, fecha, observaciones e historial.

Una recepción antigua se enlaza como evidencia consultable; no se transforma automáticamente en verificación del nuevo ciclo o de una lista que cambia de finalidad. Una revisión de la misma lista y finalidad conserva marcas legítimas y su fecha original, con vínculo explícito a la evidencia. No se exige una nueva entrega por ser reingreso.

## Configuración y revisión individual

El motor existente sigue resolviendo requisitos por ciclo, nivel, grado y condición. Se amplía con criterios de antecedentes y finalidad de lista; no se crea otro motor documental.

El comando existente admite **--actualizar-matriz --motivo**. En instalaciones nuevas carga directamente cinco tipos y 24 reglas, sin superposiciones para las 23 ofertas. En instalaciones configuradas reconoce la matriz histórica esperada; cualquier variante incompatible se informa como conflicto antes de escribir.

Procedimiento explícito:

    python manage.py configurar_documentos_2027 --actualizar-matriz --motivo "Actualización institucional CSA-DOC-02" --dry-run
    python manage.py configurar_documentos_2027 --actualizar-matriz --motivo "Actualización institucional CSA-DOC-02"

Puede indicarse --actor-id de Dirección. Solo se selecciona automáticamente cuando existe una única cuenta institucional elegible. La simulación es exclusivamente de lectura; la confirmación repite validaciones dentro de la transacción. Las reglas previas se retiran mediante versiones con autor, fecha y motivo. Repetir el comando no duplica tipos ni reglas. --actualizar-diploma queda obsoleto y remite a la actualización integral explícita.

Desde Documentación física, Dirección/Coordinación pueden **Revisar y actualizar lista**: diferencias, confirmación y motivo obligatorios, comprobación de cambios concurrentes y nueva versión. Las versiones anteriores y documentos retirados permanecen consultables sin edición. Se bloquea la revisión ante procedencia pendiente, conflictos o correcciones pendientes. Secretaría registra recepción/verificación; no actualiza por sí sola la matriz ni regulariza listas. Continúan permisos institucionales, CSRF, acceso privado y auditoría.

La ficha muestra únicamente grupos con contenido: por entregar, pendientes de definir, recibidos, por verificar, verificados, no localizados o no aplicables. No se admiten cargas digitales. Los reportes comprueban también que los antecedentes coincidan con la lista aplicada antes de declararla completa.

## Independencia financiera y pruebas

La documentación pendiente no bloquea preinscripción, primer pago ni mensualidades. Las operaciones documentales no cambian matrícula, tarifas, pagos ni caja. No se establecen fechas límite para papelería.

Se conservaron los métodos de prueba anteriores y se agregaron exactamente seis escenarios, con variantes para las 23 ofertas, modalidades, antecedentes conocidos/desconocidos, archivo, versiones, permisos, CSRF y conservación financiera. Las expectativas antiguas sobre seis tipos/diez reglas y diploma genérico se adaptaron a la nueva matriz; la evidencia histórica sigue comprobándose.

El primer alcance de 20 pruebas detectó dos errores de plantilla al intentar mostrar el usuario de un documento sin responsable; se corrigió el estado vacío. Después aprobaron 34 pruebas documentales, de reportes y procedencia (93.488 s); la revalidación final de matriz/reportes aprobó 12 (40.070 s), y las seis nuevas aprobaron tras las etiquetas finales (5.670 s).

Chrome 156.0.8078.48 completó cuatro comprobaciones: confirmación de diferencias con CSRF, verificación con responsable/fecha, ficha y panel a 390 px, y entrega física sin grupos vacíos. Todo utilizó SQLite en memoria, medios y perfil temporales. Los ajustes del guion de navegador fueron la admisión de su URI en memoria y el selector del botón, que inicialmente pulsaba Cerrar sesión. Al cerrar el navegador hubo un aviso de conexión cerrada del servidor temporal; las comprobaciones finalizaron con salida 0.

La base principal, configuración privada y fotografías permanecieron intactas durante todas las pruebas. No se ejecutó flush ni se cargaron datos ficticios en SQLite principal.

## Cierre integral y aplicación autorizada

La suite integral se ejecutó **una sola vez** sobre el código final: **378 pruebas, cero omisiones, cero fallos y cero errores, 94.012 s, salida 0**. Los últimos cambios posteriores a esa ejecución fueron exclusivamente este registro documental y la aplicación autorizada de esquema/configuración; no se modificó código.

Respaldo SQLite previo verificado: **backups/pre_csa_doc02_20261028_144843.sqlite3**, 1.265.664 bytes. SHA-256: 4945a25a5a572647bbb4f5af5091972cdcb8621200aa67004c99275a28cd23f3. Integridad correcta y cero claves huérfanas. El respaldo permanece excluido de Git.

Se revisó el SQL de **documentacion.0002_matriz_documental_2027**: ampliación de criterios, estados y trazabilidad, más relación de listas versionadas con una única vigente. SQLite reconstruye las tablas documentales mediante copia de columnas; no hay instrucciones de modificación de datos financieros. Se aplicó únicamente esa migración: **40 aplicadas en total**. Antes de actualizar el catálogo se comprobó que las columnas preexistentes de las 48 tablas de datos permanecían exactamente iguales.

Después de una simulación real sin escrituras se ejecutó explícitamente --actualizar-matriz con motivo institucional y la cuenta de Dirección elegible. Se retiraron mediante nuevas versiones las diez reglas vigentes iniciales. El resultado conserva ocho tipos en total (cinco activos), 49 versiones de reglas en total (24 vigentes), incluyendo los antecedentes de versionado que ya existían.

La verificación posterior confirmó:

| Elemento preservado | Resultado |
| --- | ---: |
| Estudiantes | 6 |
| Inscripciones | 6 |
| Listas, sin regularización | 6, todas v1 |
| Documentos históricos | 31 |
| Recepciones confirmadas | 1 |
| Verificaciones nuevas | 0 |
| Relaciones huérfanas | 0 |

Las huellas y cantidades de las 46 tablas ajenas al catálogo documental y al registro de migraciones coinciden exactamente con el estado previo. Se comprobaron además los campos inmutables de tipos/reglas anteriores, la conservación de listas e historial, y las huellas de configuración privada y medios. No cambiaron pagos reales, arqueos, Caja General, tarifas, fotografías ni expedientes.

Controles finales: **check sin problemas**, **makemigrations --check --dry-run: No changes detected**, **migrate --plan sin operaciones pendientes**, **git diff --check limpio**. La simulación final del comando confirma «Sin cambios pendientes».

## Archivos y pendientes

Cambios en modelos, servicios, formularios, vistas y rutas de documentacion; catálogo y comando 2027; nuevos matriz_2027.py y revision.py; migración documental 0002; integración de ficha/reportes de inscripciones; plantillas físicas, revisión e historial; seis pruebas en test_matriz_doc02.py, helper temporal testing.py y expectativas afectadas de las dos clases de catálogo anteriores; este documento.

No hubo conflictos con la configuración real existente. Queda pendiente la revisión institucional individual de procedencia y documentación física de los seis expedientes, fuera de esta ejecución. Sus listas no se actualizaron automáticamente. CSA-07 continúa pospuesta. Estado final: rama main, HEAD b7c3c9f; CSA-DOC-02 sin staging ni commit, sin push ni despliegue.
