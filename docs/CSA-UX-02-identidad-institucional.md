# CSA-UX-02 — Identidad institucional y logotipo configurable

Fecha: 16 de octubre de 2026, America/Guatemala.

Configuración centralizada del colegio, carga autorizada del logotipo y cabeceras
institucionales reutilizables. La configuración real permanece **sin logotipo**;
no se proporcionó todavía el archivo oficial. No se utilizan imágenes sustitutas
en la base principal. Los cambios quedan sin commit, pendientes de revisión.

## 1. Alcance y estado anterior

Se verificó exclusivamente el directorio CSA, rama `main`, último commit
`4862e47f52c069c88c0495faf43cc16b2f41840c`.
Los doce archivos pendientes de CSA-REV-03, relativos a avisos de cobro, se
conservan. No se cambian tarifas, servicios financieros, importes históricos,
estados de matrícula, expedientes o permisos de caja.

## 2. Configuración y acceso

`core.ConfiguracionInstitucional` conserva nombre, archivo del logotipo,
tipo de imagen, revisión UUID, responsable y fecha de actualización. La clave
primaria fija y una restricción SQL permiten exclusivamente la configuración
`id=1`. Se bloquean eliminación, edición ordinaria y escrituras masivas.

El nombre inicial es **Colegio Santiago Apóstol**. Se muestra como identidad
actual; esta pantalla permite sustituir el logotipo, sin editar libremente el
nombre. El servicio `obtener_identidad` y el contexto global comparten la misma
configuración entre módulos. Consultar páginas no crea una configuración.
Sin tabla, registro o imagen disponible, se conserva el nombre y se omite el
elemento de imagen, sin romper el login o los documentos.

La pantalla **Configuración institucional** aparece en el menú de Dirección.
Requiere cuenta activa, contraseña inicial completada, rol real y el permiso
`usuarios.configurar_identidad_institucional`. Es el único permiso añadido;
el catálogo declarativo lo asigna exclusivamente al grupo Dirección, que pasa
de 16 a 17 capacidades heredadas. No se añaden permisos individuales.
Coordinación, Secretaría y Docente no reciben esa autorización.

El superusuario técnico utiliza el modelo desde Django Admin. El formulario
técnico emplea las mismas validaciones y servicio; no permite altas adicionales
ni eliminación. El acceso técnico no concede autoridad institucional automática
en la pantalla ordinaria.

## 3. Carga, almacenamiento y sustitución

1. Entrar a Configuración institucional con la autoridad correspondiente.
2. Seleccionar el PNG o JPEG oficial y revisar la vista previa.
3. Marcar la confirmación y guardar.
4. Las páginas posteriores utilizan automáticamente el nuevo logotipo.

El formulario funciona sin JavaScript; la previsualización local es una mejora
del navegador. El servidor vuelve a validar siempre:

- PNG/JPEG reales con extensión correspondiente, hasta **2 MiB**.
- Hasta **4096 px por lado y 8 millones de píxeles**; imagen estática.
- Decodificación y reconstrucción mediante Pillow, sin EXIF, comentarios,
  metadatos innecesarios ni contenido añadido al archivo.
- Rechazo de SVG, HTML, ejecutables y archivos incompatibles o sobredimensionados.
- Confirmación, revisión vigente y lista cerrada de campos; sin rutas elegidas
  por el navegador ni altas mediante formularios de otros módulos.

El servidor genera el nombre UUID y guarda en `media/identidad/`. No se publica
`media/`, ni se reutilizan las vistas privadas de fotografías estudiantiles.
Solo `/identidad/logotipo/<uuid:revision>/` entrega la imagen institucional
vigente. La ruta valida el registro, nombre interno y MIME; no admite rutas
arbitrarias. Usa `nosniff`, política restrictiva de contenido y caché pública
por revisión. Sustituir el logo cambia su URL; la revisión anterior devuelve 404.

`actualizar_identidad` revalida actor y revisión dentro de una transacción
durable. Un fallo elimina exclusivamente el archivo nuevo y revierte los datos;
el anterior se retira después del commit. La vista técnica evita la transacción
exterior habitual de ModelAdmin para respetar esa frontera. No se sobrescriben
archivos por su nombre original. Se conservan responsable y fecha de la última
actualización, sin añadir un historial de versiones del archivo.

La carga aplica límites tempranos y redacción de parámetros privados. Las
respuestas de configuración no se almacenan en caché. La única excepción nueva
al bloqueo por contraseña temporal es la entrega pública del logo; las páginas
privadas siguen protegidas.

## 4. Marca y documentos

El logotipo opcional aparece en el login flotante, menú lateral/móvil, ambos
comprobantes, constancia de anulación y reportes de caja por jornada o intervalo.
No cambian los campos de autenticación ni la estructura del login.

`includes/encabezado_institucional.html` centraliza logo, nombre, subtítulo y
referencia para reutilizarlos en documentos futuros. No se implementan ahora
boletas, certificaciones ni estados de cuenta nuevos.

En los comprobantes se intercambian exactamente los tamaños anteriores:

| Elemento | Antes | Ahora |
| --- | --- | --- |
| Nombre institucional | 14 px | 24 px, azul `#101E3B` |
| Comprobante interno | 24 px | 14 px, gris `#444444` |

La cabecera queda centrada. El logo conserva proporción mediante `object-fit:
contain`, sin depender de fondos del navegador. Referencias, fechas, conceptos,
montos, saldos, receptor, indicadores de anulación y advertencias no fiscales
mantienen sus valores. Las hojas de impresión usan tamaño carta y ocultan
navegación y controles web.

## 5. Respaldo, migración y conservación

Respaldo consistente mediante origen SQLite de solo lectura y
`sqlite3.Connection.backup()`, con acceso local restringido:

```text
backups/csaux02-20261017-011045-34e5bce3/respaldo-previo.sqlite3
Tamaño: 1069056 bytes
SHA-256: 4841f34e01c9bdc53a8c4fa5c9834a0b558d762693bc538446d4d2ecf7c5e348
```

Se verificaron esquema, filas, integridad `ok`, claves foráneas y origen intacto
al respaldar; las huellas se comprobaron de nuevo inmediatamente antes de migrar.
La fecha del nombre del respaldo utiliza UTC; corresponde a la tarde del día 16
en Guatemala. La copia y su manifiesto permanecen excluidos de Git.

Se revisaron SQL y plan de `core.0001_identidad_institucional`: crea únicamente
una tabla y su índice, con las restricciones indicadas, y prepara su registro
único sin imagen ni responsable ficticio. No altera tablas anteriores ni genera
permisos nativos adicionales. Se aplicó correctamente: **34 migraciones**.

Después se comprobó el plan exacto de `configurar_roles --dry-run`: un permiso
nuevo y una relación al grupo Dirección, sin retiros. Se aplicó bajo transacción
y una segunda planificación no encontró diferencias.

La comparación por fila confirmó **37 tablas anteriores de negocio y cuentas
intactas**. Los cuatro conjuntos de metadatos anteriores conservan sus registros
y añaden únicamente migración, ContentType, permiso y relación autorizada.
Se preservan los tres usuarios existentes, cinco relaciones de permisos directos,
habilitaciones de caja, tres expedientes/inscripciones y los pagos previos.
Las 23 ofertas y tarifas permanecen intactas.

Durante el trabajo cambió el contenido y vencimiento de una sesión existente,
compatible con navegación concurrente. Se preservó esa actividad; no se restauró
la base ni se alteraron cuentas para recuperar una huella anterior. Las pruebas
y la revisión visual usan SQLite aislada y verifican que no cambie la principal.
`.env` conserva su huella. El logo real sigue vacío.

## 6. Pruebas y revisión visual

Se añadieron exactamente cinco pruebas agrupadas: configuración única y ausencia
segura; PNG/JPEG, limpieza y URL pública; archivos inválidos y reversión de
archivo/transacción; permisos, CSRF y Admin; marca global y conservación de
evidencia financiera. Incluyen acceso al logo con cambio inicial pendiente sin
abrir ninguna vista privada. Se actualizan únicamente las expectativas de cuatro
archivos anteriores para reflejar el permiso adicional de Dirección.

Aprobaron las 44 pruebas focalizadas de identidad/roles, 43 de finanzas/HTTP
y las cinco nuevas después de incorporar la compensación de archivos.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe manage.py migrate --plan
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
```

- `check`: ningún problema detectado.
- Comprobación de modelos: ningún cambio pendiente.
- Suite integral: **316 pruebas aprobadas en 58.464 segundos**, conservando las
  311 anteriores y añadiendo cinco. Una sola ejecución integral al finalizar.
- Plan de migraciones y simulación de roles: sin operaciones pendientes.
- SQLite: integridad `ok`, sin infracciones de claves foráneas.

Chrome revisó **80 casos** contra Django WSGI real, con datos exclusivamente en
SQLite en memoria, en 1440, 768, 390 y 320 px. Se recorrieron login, menú lateral
y móvil, configuración con carga real POST/CSRF y vista previa, comprobantes,
constancia y reportes de jornada/intervalo, tanto sin logo como con uno ficticio.
También se verificó la disponibilidad del formulario sin JavaScript.

No hubo desbordamientos, imágenes/recursos rotos, errores JavaScript, IDs
duplicados o referencias de errores inválidas en las comprobaciones realizadas.
Se confirmaron centrado, colores y tamaños de 24/14 px. No se declara una
certificación completa de accesibilidad.

Se generaron **diez PDF de tamaño carta, 612 × 792 puntos**, con fondos de
impresión desactivados. Se renderizaron a PNG mediante una biblioteca de QA
instalada exclusivamente en `tmp/`, y se inspeccionaron las capturas: logo
proporcional, cabecera completa, importes/referencias legibles y navegación
oculta. Algunos reportes utilizan más de una página sin eliminar su contenido.

Las 6085 consultas de QA quedaron restringidas a memoria; los movimientos y
saldos ficticios no cambiaron al cargar la identidad o consultar documentos.
La ruta del logo entregó PNG válido a un cliente anónimo. Chrome, perfil y
servidor temporales quedaron cerrados; SQLite principal y `.env` conservaron
sus huellas durante la revisión. Evidencia privada excluida:
`tmp/csaux02/visual/results.json`, capturas y PDF.

## 7. Git y pendientes

No se crea commit ni push. La migración, código, plantillas, recursos y este
reporte son versionables. SQLite, `.env`, fotografías, archivos cargados,
respaldos, renderizador temporal de PDF y evidencia de `tmp/` quedan excluidos.
El renderizador se utiliza exclusivamente para QA y no se añade a requirements.

Se revisaron 314 archivos candidatos, sin la clave local, claves privadas o
archivos privados. Los doce cambios anteriores mantienen sus huellas. La revisión
por AST confirmó que se conservan los 311 métodos anteriores y se añaden solamente
cinco. `git diff --check` aprobó; solo aparecen avisos habituales LF/CRLF.
El índice permanece vacío y HEAD sigue en `4862e47`.

Pendiente: recibir y cargar el logotipo oficial mediante una cuenta autorizada.
La ausencia de logo es un estado válido. No se implementan documentos digitales,
documentos futuros, facturación fiscal, despliegues ni cambios académicos o
financieros. Se detiene la etapa para revisión.
