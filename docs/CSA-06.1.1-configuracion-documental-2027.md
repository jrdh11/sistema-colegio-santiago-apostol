# CSA-06.1.1 — Configuración inicial de documentación 2027

Fecha: 14 de octubre de 2026, America/Guatemala.

**Regla vigente desde CSA-06.1.2:** el diploma se incluye en todas las ofertas
solo si `Inscripcion.estudia_en_colegio=False`. Los pendientes permiten inscribir
y cobrar; los documentos pueden entregarse posteriormente. Las secciones 1–6
conservan el cierre histórico de CSA-06.1.1 (doce reglas); la sección 7 documenta
la configuración actual de diez reglas vigentes y su actualización auditada.

Se configuraron los seis documentos expresamente solicitados, con doce reglas
obligatorias para 2027. No se agregaron otros documentos, archivos digitales,
estudiantes ni inscripciones. El catálogo queda sujeto a confirmación institucional
y posibles ampliaciones; no constituye una declaración de requisitos legales.

## 1. Documentos y aplicación inicial histórica

| Documento | Aplicación en 2027 | Reglas |
| --- | --- | --- |
| Certificado de Nacimiento del Estudiante | Todos los niveles y grados. | 1 |
| DPI del Encargado | Todos los niveles y grados. | 1 |
| Código Personal | Todos los niveles y grados. | 1 |
| Certificación de Estudios Anteriores | Kinder y Preparatoria; todos los grados de Primaria, Básico y Diversificado. | 5 |
| Diploma del Nivel Anterior | Primero Primaria, Primero Básico y Cuarto Diversificado, incluyendo sus cuatro carreras ofertadas. | 3 |
| Contrato Firmado | Todos los niveles y grados. | 1 |

Las reglas aplican por igual a estudiantes nuevos y de continuidad, mediante
la condición Todos. Son disjuntas dentro de cada tipo documental y no duplican
documentos en una inscripción. No modifican ofertas, grados ni tarifas.

Se comprobaron las 23 ofertas para cada condición: Prekinder recibe cuatro
requisitos; seis ofertas que inician nivel reciben seis; las otras dieciséis
reciben cinco. Son 120 documentos aplicables por condición si se consideran
las 23 ofertas, sin crear expedientes para comprobarlo.

Nacimiento, DPI y contrato se clasifican en el ámbito Administrativo; código
personal, certificación y diploma en el Académico. Esta clasificación utiliza
la política existente: Coordinación administra el ámbito académico y Dirección
ambos ámbitos, sin cambiar permisos.

## 2. Comando y conservación histórica

```powershell
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027 --dry-run
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027
```

La simulación utiliza exclusivamente consultas SELECT, sin transacciones de
escritura ni servicios ejecutados para luego revertirlos. La carga completa es
atómica, obtiene el bloqueo de escritor SQLite, repite la validación del plan
y reutiliza `crear_tipo_documento` y `configurar_requisito`.

El responsable auditado es una cuenta ordinaria activa de Dirección con permiso
real para ambos ámbitos y cambio inicial de contraseña completado. Solo se
selecciona automáticamente cuando existe una única cuenta elegible. Si hay varias,
se debe indicar `--actor-id` de la autoridad responsable. No se crean cuentas
ni se modifican flags, contraseñas o asignaciones.

Se comparan nombres, códigos, ámbitos, orden, actividad, obligatoriedad y alcances.
Un conflicto se informa antes de escribir. No se sobrescriben configuraciones
diferentes, reactivan reglas retiradas ni sustituyen versiones históricas.
Una regla vigente de 2027 ajena al conjunto inicial también exige revisión.
Los cambios posteriores se realizan desde la interfaz de versiones existente.

La primera aplicación creó seis tipos y doce reglas, todos en versión 1. Una
segunda ejecución y otra simulación no hicieron escrituras ni cambiaron la huella
de SQLite. No se invoca preparación de listas históricas durante la carga.
Las futuras inscripciones obtienen sus documentos mediante el servicio existente;
las listas anteriores conservan su configuración y evidencias.

## 3. Interfaz y alcance de los cambios

La sección Documentación de la ficha conserva lista, obligatoriedad, pendientes,
recepción física, responsable, fecha e historial. Se añadió un aviso discreto sobre
la revisión institucional del catálogo 2027 en el panel y la configuración.

Recibido, Pendiente y Observado utilizan los servicios existentes: volver a
Pendiente o corregir una recepción confirmada requiere autoridad, motivo y
confirmación según CSA-06.1. No se amplían las facultades de Secretaría.

Se añadieron el manifiesto `catalogo_2027.py`, el plan conservador `inicial_2027.py`,
el comando y cuatro pruebas en `apps/documentacion/`. Se modificaron únicamente
la vista documental, sus plantillas de panel y requisitos y README, además de
este reporte. No cambian modelos, migraciones, login, dashboard, permisos,
servicios de recepción o código financiero respecto al inicio de esta etapa.

## 4. Respaldo y base de datos

Respaldo consistente mediante `sqlite3.Connection.backup()`, origen de solo
lectura, destino nuevo y permisos locales restringidos:

```text
backups/csa0611-20261014-195509-681cad12/respaldo-previo.sqlite3
Tamaño: 1069056 bytes
SHA-256: f9dcb0b7f7b2e43adb15b045bdf3a4394e86101b9f938b7a3e1ac13726f3771a
```

Se verificaron esquema y filas idénticos, integridad `ok`, cero infracciones
de claves foráneas y origen intacto al copiar. Antes de escribir se comprobaron
nuevamente las huellas de SQLite, `.env` y el respaldo. La copia queda excluida
de Git; no fue necesario restaurarla.

La comparación por fila confirma 40 tablas intactas. Solo se agregan seis tipos,
doce reglas y el avance correspondiente de sus secuencias técnicas. El esquema
permanece idéntico: 33 migraciones aplicadas, sin nuevas migraciones.
Se conservan 2 usuarios, 4 grupos, 101 objetos Permission, 32 relaciones de grupo
y cero permisos individuales. Dirección mantiene 16 permisos heredados.
Las 23 ofertas y tarifas, cuentas, contraseñas almacenadas, sesiones y registros
financieros no cambian. Listas, documentos e historial reales siguen vacíos.

## 5. Verificaciones

Se añadieron exactamente cuatro pruebas: carga e idempotencia con simulación sin
escrituras; aplicación exacta en las 23 ofertas para ambas condiciones; conflictos
y reversión integral ante fallo; conservación de listas y estados históricos con
recepción POST auditada e independencia financiera.

Las doce pruebas focalizadas de documentación aprobaron en 18.040 segundos.
La revisión cubre también el aviso institucional y la indicación de pendientes.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- Suite integral: **307 pruebas aprobadas en 178.069 segundos**; se conservan
  las 303 anteriores y se agregan cuatro. Una única ejecución integral al finalizar.
- `migrate --plan`: ninguna operación pendiente; no se ejecutaron migraciones.

Las pruebas utilizan SQLite aislada y datos ficticios temporales. La comprobación
real de las 23 ofertas usó instancias sin guardar, sin generar listas ni expedientes.
No se declara una nueva revisión visual completa: el cambio de interfaz es un
aviso textual que reutiliza los estilos existentes y se verificó mediante HTTP.

## 6. Git y decisiones pendientes

Rama `main`, siete commits y `812dc6c` como último. CSA-06.1 y CSA-06.1.1 quedan
sin commit ni cambios preparados. No se crean remotos ni se realiza push.
SQLite, `.env`, fotografías, entornos, respaldos y evidencia temporal permanecen
excluidos. Se conservan todos los cambios previos.

La auditoría revisó 296 archivos candidatos, sin encontrar la clave local ni
claves privadas. `git diff --check` aprobó. Los 285 archivos previos fuera del
alcance de esta etapa mantienen sus huellas; tampoco cambian los métodos o
aserciones de las pruebas anteriores.

El colegio podrá confirmar o ampliar estos requisitos mediante nuevas versiones.
No se inventan requisitos adicionales. La sustitución de una lista ya aplicada
continúa pendiente del procedimiento institucional previsto en CSA-06.1.
Los archivos digitales corresponden a CSA-06.2; esta etapa solo controla documentos
físicos y no incorpora rutas públicas ni carga de archivos. Sin conflictos
detectados en la configuración aplicada. Se detiene el trabajo para revisión.

## 7. CSA-06.1.2 — Diploma por procedencia y entrega posterior

Fecha: 14 de octubre de 2026, America/Guatemala.

El Diploma del Nivel Anterior deja de depender del inicio de nivel. La regla
vigente usa exclusivamente `Inscripcion.estudia_en_colegio`: False aplica, True
no aplica, para las 23 ofertas de 2027. Corresponde a condición Nuevo del modelo,
que significa no haber estudiado el año anterior en el colegio; no se deduce de
un nombre o de la existencia de un expediente previo.

| Condición registrada | Prekinder | Cada una de las otras 22 ofertas | Diploma |
| --- | --- | --- | --- |
| No estudió aquí el año anterior | 5 requisitos | 6 requisitos | Incluido. |
| Estudió aquí el año anterior | 4 requisitos | 5 requisitos | Excluido. |

Los otros cinco tipos y sus nueve reglas conservan exactamente su configuración.
La certificación de estudios continúa exceptuando Prekinder. El diploma de un
estudiante sin nivel académico previo se resuelve mediante No aplica autorizado,
con motivo, confirmación e historial; no se registra como recibido.

La obligatoriedad significa completar el expediente posteriormente. No hay
documentos cuya entrega inmediata sea condición para registrar una preinscripción,
formalizarla por pago o cobrar. No se introduce fecha límite. Recibir documentos
conserva fecha y responsable, sin cambiar PREINSCRITO/INSCRITO, saldos o caja.
El panel y la recepción muestran un aviso discreto de entrega posterior.

### Actualización de una base ya configurada

```powershell
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027 --actualizar-diploma --dry-run
.\.venv\Scripts\python.exe manage.py configurar_documentos_2027 --actualizar-diploma
```

La simulación es exclusivamente SELECT, sin BEGIN ni escrituras. El procedimiento
exige los seis tipos y los otros nueve alcances iniciales intactos; reconoce
exactamente las tres reglas originales de diploma, en versión 1, sin antecesor
ni sustitución y con configuración histórica coherente. Cualquier variante o
configuración ajena produce un conflicto antes de escribir.

La carga revalida bajo transacción y reutiliza `configurar_requisito`. Primero
retira Básico y Diversificado mediante versiones 2 no vigentes; después sustituye
la regla de Primaria por una versión 2 general de condición Nuevo. Esta elección
conserva una de las identidades de regla para la nueva aplicación, sin asignarle
prioridad académica. Las tres versiones originales quedan retiradas con fecha
y autoridad; sus valores históricos y configuración original permanecen intactos.

Resultado: seis tipos intactos, quince registros de requisito históricos y diez
vigentes. No se elimina ninguna regla ni se modifica una lista aplicada. Una
instalación nueva usa el comando sin la opción y crea directamente seis tipos y
diez reglas. Ejecutar el comando sin opción sobre las tres reglas anteriores
informa que debe revisarse la actualización explícita. Repetir cualquiera de los
comandos sobre la configuración actual es idempotente y no hace escrituras.

Las listas previas conservan sus requisitos, incluso un diploma histórico de
continuidad; no se oculta ni elimina esa evidencia. Su adecuación debe pasar
por la corrección documental autorizada existente, sin recalcular la lista.
La base principal no contenía listas ni inscripciones al aplicar esta revisión.

### Respaldo y conservación

Respaldo SQLite consistente mediante `sqlite3.Connection.backup()`, origen de
solo lectura, destino nuevo, acceso local restringido y exclusión de Git:

```text
backups/csa0612-20261014-204219-ea4e6a48/respaldo-previo.sqlite3
Tamaño: 1069056 bytes
SHA-256: f2fcfbe7d9b3230f73bce807c017b5e657c329a5066b68d06ba3cf42deee146c
```

Se verificaron esquema y filas idénticos, integridad `ok`, ausencia de infracciones
de claves foráneas y origen sin cambios al respaldar. Se comprobaron nuevamente
las huellas del origen, `.env` y respaldo inmediatamente antes de actualizar.

Las 41 tablas ajenas a requisitos y secuencias conservan todos sus registros.
Los seis tipos y las nueve reglas de los otros documentos no cambian. Solo se
retiran las tres versiones originales con los campos de auditoría autorizados
y se agregan sus tres sucesoras; la secuencia técnica avanza de 12 a 15.
El esquema sigue idéntico: 33 migraciones, sin crear ni ejecutar migraciones.
Dirección conserva cero permisos individuales y 16 heredados; usuarios, grupos,
contraseñas, sesiones, ofertas, tarifas y registros financieros permanecen intactos.
No se crean estudiantes, inscripciones, pagos ni jornadas ficticios en SQLite real.

### Verificaciones y Git

Se mantienen las 307 pruebas anteriores y se agregan exactamente cuatro escenarios:
Diploma para no continuidad en 23 ofertas y No aplica autorizado; exclusión para
continuidad en 23 ofertas; preinscripción y pago con pendientes, seguidos de recepción
auditada sin efectos financieros; actualización atómica e idempotente con conflictos,
reversión ante fallo y conservación de listas y versiones históricas.
Las cuatro pruebas de catálogo anteriores conservan sus métodos y aserciones,
ajustando únicamente las expectativas afectadas por la nueva regla.

Las ocho pruebas focalizadas de catálogo y entrega posterior aprobaron en 4.159 s.
Después aprobaron las dieciséis de documentación en 6.709 s.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
```

- `check`: ningún problema detectado.
- Comprobación de modelos: ningún cambio pendiente.
- Suite integral: **311 pruebas aprobadas en 63.866 segundos**, conservando las
  307 anteriores y añadiendo cuatro. Una sola ejecución integral al finalizar.
- Plan de migraciones: ninguna operación pendiente.
- Integridad SQLite: `ok`; cero infracciones de claves foráneas.

Las pruebas utilizan una base aislada. La huella de la base principal permanece
igual a la obtenida inmediatamente después de actualizar las reglas; las pruebas
no alteraron sus datos. No se ejecutaron nuevas migraciones.

Se modifican el plan y comando declarativos, cuatro expectativas anteriores,
aviso de catálogo/contexto y dos plantillas documentales, README y estos informes.
Se añade únicamente un archivo con cuatro pruebas. No se modifican modelos,
permisos, login, dashboard, servicios de registro/cobro/caja o formularios financieros.

Git permanece en `main`, con siete commits y `812dc6c` como último. CSA-06.1,
CSA-06.1.1 y CSA-06.1.2 quedan sin commit ni cambios preparados. No hay push ni
remotos nuevos. Los datos y respaldos privados permanecen excluidos.
La auditoría revisó 297 archivos candidatos sin la clave local ni claves privadas;
`git diff --check` aprobó. Los 286 archivos previos fuera del alcance mantienen
sus huellas, incluidos modelos, permisos, login, dashboard y código financiero.
Sin conflictos en la actualización aplicada. No se implementan archivos digitales
ni fechas límite de entrega; CSA-07 sigue pospuesta. Se detiene para revisión.

## 8. Cierre y versionado de CSA-06

Fecha: 16 de octubre de 2026, America/Guatemala.

La revisión de cierre confirma seis tipos documentales y diez reglas vigentes
para 2027. El diploma aplica exclusivamente cuando `estudia_en_colegio=False` en
las 23 ofertas. Se conservan quince registros históricos de requisitos, incluidas
las tres versiones originales del diploma y sus tres sucesoras. Los pendientes
permiten preinscribir, formalizar por pago y cobrar; la recepción posterior conserva
responsable, fecha e historial.

`check`, `makemigrations --check --dry-run` y `migrate --plan` aprobaron, sin
cambios ni migraciones pendientes. Las **55 pruebas focalizadas de documentación
y roles aprobaron en 30.309 segundos**. No se añadieron pruebas ni se repitió
la suite integral de 311 casos, ya aprobada en CSA-06.1.2. SQLite mantiene
integridad `ok`, sin infracciones de claves foráneas. SQLite y `.env` conservan
sus huellas durante esta revisión; no se modificaron datos reales.

Se revisaron 297 archivos candidatos y se seleccionaron los 48 cambios de estas
etapas. No incluyen secretos, SQLite, fotografías, respaldos ni evidencia temporal.
`git diff --check` aprobó. Se consolida el código y documentación en `main` mediante
el commit local `CSA-06: control documental fisico y requisitos 2027`, sin push.
Las referencias anteriores a trabajo sin commit describen el cierre histórico
de cada subetapa. No se modifican funcionalidades durante este cierre.

Sin bloqueos detectados. Continúan pendientes el flujo de archivos digitales y
la sustitución controlada de listas documentales aplicadas; CSA-07 permanece
pospuesta. No se inicia otra etapa.
