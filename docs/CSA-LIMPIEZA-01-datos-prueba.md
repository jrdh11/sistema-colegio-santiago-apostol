# CSA-LIMPIEZA-01 — Limpieza controlada de csa_test

Procedimiento preparado; **no se ha ejecutado una eliminación ni se ha conectado
este cambio al VPS**. Requiere autorización institucional posterior y una ventana
de mantenimiento sin escrituras. Nunca usarlo para `csa_prod`.

## Alcance del inventario y de la eliminación

`python manage.py limpiar_datos_prueba --dry-run` consulta exclusivamente
PostgreSQL `csa_test`. Imprime cantidades por modelo, total por grupo y una
huella SHA-256 del contenido operativo, sin nombres ni datos personales:

| Grupo | Filas previstas |
| --- | --- |
| Estudiantes, encargados y precarga | Estudiante, Encargado, vínculos, Familia y sus vínculos, ImportacionSIRE, RegistroSIRE, perfiles de acceso familiares y su historial de confirmación/reasignación |
| Inscripciones y convenios | Inscripcion, VerificacionTraslado, RetiroInscripcion, ConvenioEscolar y RecepcionInscripcion |
| Documentación y correcciones | ListaDocumental, DocumentoInscripcion, HistorialDocumento, SolicitudCorreccion y Notificacion |
| Cobros, becas y mora | Pagos de inscripción y mensualidad, mensualidades, solicitudes parciales, anulaciones y reversiones, notificaciones, becas y mora aplicada |
| Cuotas extraordinarias | Eventos, solicitudes, participantes, pagos, anulaciones, reversiones e historial |
| Jornadas y custodia de Caja | Jornadas, movimientos, cortes, arqueos y sus denominaciones, depósitos y evidencia, cierres, autorizaciones, conteos, historial y custodia |
| Sesiones temporales | Sesiones web, para impedir que una sesión vieja conserve contexto de expedientes eliminados |
| Auditoría operativa del administrador | Entradas `LogEntry` cuyos tipos de contenido pertenecen a los modelos anteriores; se conservan las entradas administrativas de configuración |

La vista previa dará las **cantidades reales**; no se conocen todavía sin
consultar `csa_test`. El comando elimina todas las filas de esos modelos;
antes de autorizarlo hay que confirmar que realmente son ficticias. La
eliminación usa tablas explícitas, transacción única, bloqueos que fallan si
hay actividad concurrente, orden de claves foráneas y verificación de conteos.
No usa `flush`, `CASCADE`, `dropdb` ni reinicia secuencias. Si aparece un modelo
desconocido, una tabla ajena con FK hacia una de las tablas objetivo, una
variación del inventario o un error, aborta sin confirmar la transacción.

Se conservan `Usuario` y contraseñas, grupos, permisos y sus delegaciones,
habilitaciones individuales, `ConfiguracionInstitucional` y logotipo, ciclos,
niveles, grados, carreras, jornadas, ofertas, tarifas, historial de tarifas,
horarios e historial, catálogo/requisitos documentales, configuración de mora,
la única `CajaInstitucional`, tablas de Django y migraciones. Las cuentas
familiares vinculadas se desprenden al eliminar sus perfiles, pero **los
usuarios siguen existiendo**: revisarlos administrativamente antes de registrar
personas reales. El comando no desactiva ni cambia esas cuentas.

Las fotografías privadas son archivos fuera de PostgreSQL. La vista previa
indica cuántos estudiantes tienen fotografía referenciada. El comando elimina
las referencias de BD, pero **no borra archivos del directorio privado**:
una retirada de medios necesita inventario y respaldo propios, con cuidado de
conservar el logotipo y otros archivos institucionales. No tratar una limpieza
de filas como limpieza completa de los medios; revisar esa tarea antes de
poner datos reales en servicio.

## Preparación y respaldo en el VPS, tras autorización

Estos comandos son para la futura ventana de mantenimiento. La versión del
comando debe estar instalada en el VPS antes de usarlos. Verificar manualmente
la ruta del checkout de pruebas y la identidad del entorno; el acceso local de
pruebas usa `~/csa-test-app` y `~/.config/csa/test.env`.

```bash
cd "$HOME/csa-test-app"
. "$HOME/csa-venv/bin/activate"
set -a
. "$HOME/.config/csa/test.env"
set +a
test "$DJANGO_SETTINGS_MODULE" = config.settings_production
test "$CSA_DB_NAME" = csa_test
python manage.py limpiar_datos_prueba --dry-run
```

Detener escrituras del entorno de **pruebas** durante el respaldo y la
ejecución, sin cambiar servicios de producción. No guardar la salida del
inventario en un directorio público. El `pg_dump` solicita la contraseña
interactivamente, sin incluirla en la línea de comandos ni en esta guía:

```bash
umask 077
mkdir -p "$HOME/csa-respaldos"
chmod 700 "$HOME/csa-respaldos"
respaldo="$HOME/csa-respaldos/csa_test-$(date +%Y%m%d-%H%M%S).dump"
pg_dump --format=custom --dbname=csa_test --username="$CSA_DB_USER" --host="$CSA_DB_HOST" --port="$CSA_DB_PORT" --password --file="$respaldo"
chmod 600 "$respaldo"
pg_restore --list "$respaldo" >/dev/null
pg_restore --file=/dev/null "$respaldo"
sha256sum "$respaldo"
```

Respaldar **por separado** el directorio privado de medios, con acceso
restringido y fuera del repositorio. Comprobar tamaño, integridad y custodia de
ambos respaldos; hacer una restauración de ensayo en otra base de prueba antes
de aprobar la limpieza. No restaurar sobre `csa_prod`. Si el respaldo falla,
detener el procedimiento. El comando exige un dump custom de `csa_test` de
menos de seis horas, privado (0600), legible por `pg_restore` y con SHA-256
coincidente.

## Ejecución futura y comprobación

Con la misma ventana sin escrituras, copiar únicamente la **huella del
inventario** y el **SHA-256 del respaldo** a las opciones siguientes. Son
hashes, no credenciales ni datos personales. La huella debe proceder de un
`--dry-run` inmediatamente anterior al respaldo y la ejecución:

```bash
python manage.py limpiar_datos_prueba --execute --confirmar csa_test \
  --inventario-sha256 '<SHA256_DEL_INVENTARIO>' \
  --backup-file "$respaldo" --backup-sha256 '<SHA256_DEL_RESPALDO>'
python manage.py limpiar_datos_prueba --dry-run
python manage.py check
```

Confirmar que todos los grupos operativos y la auditoría operativa indiquen
cero, que `CajaInstitucional` siga siendo una, y que usuarios, permisos,
ofertas, tarifas y configuración mantengan sus conteos. Revisar integridad
referencial y el acceso administrativo. Las sesiones eliminadas obligarán a
iniciar sesión de nuevo. Mantener el respaldo fuera de Git y bajo la política
institucional de conservación; decidir la retirada controlada de fotografías
privadas tras cotejar su inventario con el respaldo de medios.

No ejecutar ninguno de los comandos destructivos hasta recibir autorización
explícita para la instancia `csa_test`, el inventario concreto y sus respaldos.
