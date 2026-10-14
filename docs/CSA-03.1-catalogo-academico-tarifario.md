# CSA-03.1 — Catálogo académico y tarifario 2027

Fecha: 13 de octubre de 2026, America/Guatemala.

Resultado: catálogo académico y tarifario oficial 2027 implementado, migrado y
cargado. Existen 23 ofertas disponibles y 23 tarifas verificadas. Las 136 pruebas
aprobaron; se conserva toda la información previa. Pendiente de revisión antes
de implementar inscripciones.

## 1. Revisión y punto de restauración

Se confirmó el directorio exclusivo del proyecto y la rama `main`. Antes de
modificar modelos se ejecutaron las 84 pruebas anteriores, `check` y
`makemigrations --check --dry-run`: todos correctos.

Se revisaron los cambios pendientes de roles, identidad visual y login flotante,
incluido el ajuste existente del placeholder a «Tu usuario». La auditoría de 61
archivos candidatos y los 25 archivos preparados no encontró secretos, bases,
entornos ni archivos privados.

Se creó el único commit autorizado de esta etapa, correspondiente al estado previo:

```text
8e6566e
CSA-02: roles institucionales e identidad visual
```

La preparación y el commit no cambiaron SQLite. No se crearon remotos ni se hizo push.

## 2. Modelos y relaciones

| Modelo | Datos y función |
| --- | --- |
| `CicloEscolar` | Año único, activo, fechas opcionales y periodo de mensualidades. En 2027: enero a octubre. |
| `Jornada` | Código estable, nombre y estado activo. |
| `NivelEducativo` | Código, nombre, orden, estado, necesidad de carrera y jornadas permitidas. |
| `Carrera` | Nombre completo, código, nivel, duración, ordinal inicial y estado de catálogo. |
| `Grado` | Código, nombre, ordinal, nivel, orden y estado. Identificación única dentro del nivel. |
| `OfertaAcademica` | Ciclo, jornada, nivel, carrera opcional, grado y disponibilidad. |
| `TarifaAcademica` | Oferta, revisión, inscripción y mensualidad `DecimalField(10, 2)`, moneda GTQ y estado. |

```mermaid
graph TD
  CicloEscolar --> OfertaAcademica
  Jornada --> OfertaAcademica
  NivelEducativo <-->|Jornadas permitidas| Jornada
  NivelEducativo --> Carrera
  NivelEducativo --> Grado
  NivelEducativo --> OfertaAcademica
  Carrera -->|Opcional según nivel| OfertaAcademica
  Grado --> OfertaAcademica
  OfertaAcademica -->|Revisiones históricas| TarifaAcademica
```

Las referencias entre modelos usan `PROTECT`. Desactivar un catálogo o una
oferta conserva registros y tarifas. Los códigos evitan depender de nombres
para identificar registros durante la carga.

Las validaciones comprueban nivel de grado y carrera, jornada permitida,
necesidad de carrera y rango de grados según su duración. Preprimaria, Primaria
y Básico admiten Matutina sin carrera; Diversificado admite Vespertina con carrera.
Los ordinales de Preprimaria indican el orden interno de sus tres grados.

Los modelos ejecutan `full_clean()` antes de `save()`. Los índices y restricciones
SQL garantizan unicidad, importes no negativos, moneda GTQ, revisiones positivas,
fechas ordenadas y meses válidos. Dos índices únicos parciales impiden duplicar
ofertas con o sin carrera, incluyendo el caso `NULL` en SQLite.

Se protege la identidad estructural de ciclos, grados, carreras y ofertas cuando
ya tienen referencias. El formulario de Nivel y una guardia `m2m_changed` vetan
retirar jornadas utilizadas, incluso desde la relación inversa o por ofertas
desactivadas. Esta señal solo valida; no inserta datos ni carga catálogos al migrar.

## 3. Archivos creados y modificados

Modificados:

- `config/settings.py`: registro de `apps.academico.apps.AcademicoConfig`.
- `README.md`: aplicación, carga inicial, pruebas, política de tarifas y Git.

Creados:

- `apps/academico/__init__.py`, `apps.py`, `views.py` y `tests.py`: estructura estándar.
- `apps/academico/models.py`: modelos, validaciones, restricciones y consulta de disponibilidad.
- `apps/academico/catalogo_2027.py`: datos oficiales declarativos y versionables.
- `apps/academico/configuracion.py`: planificación de lectura y aplicación atómica.
- `apps/academico/forms.py` y `admin.py`: administración técnica y validación de jornadas.
- `apps/academico/signals.py`: protección de relaciones utilizadas, sin carga automática.
- `apps/academico/management/__init__.py` y `management/commands/__init__.py`.
- `apps/academico/management/commands/configurar_oferta_2027.py`: comando reproducible.
- `apps/academico/migrations/__init__.py` y `0001_initial.py`.
- `apps/academico/test_catalogo.py`, `test_configuracion.py` y `test_admin.py`.
- `docs/CSA-03.1-catalogo-academico-tarifario.md`: este reporte.
- `backups/CSA-03.1-previo-20261013-225656-8b8bc4.sqlite3`: respaldo privado, excluido de Git.

No se añadieron dependencias. Login, CSS flotante, dashboard, rutas, `.env`,
usuarios, roles y controles de UserAdmin/GroupAdmin permanecen iguales.

## 4. Migración y respaldo previo

Se generó y revisó `academico.0001_initial` mediante `migrate --plan` y
`sqlmigrate academico 0001`. Solo crea modelos, tabla intermedia e índices de
`academico`. Las reconstrucciones internas de SQLite afectan tablas académicas
recién creadas y vacías, sin tocar tablas anteriores.

Antes de aplicarla se creó el respaldo mediante `sqlite3.Connection.backup()`,
leyendo el origen con `mode=ro` y escribiendo un archivo nuevo, sin sobrescribir
respaldos existentes. Se compararon esquema y filas entre origen y copia.

- Respaldo: `backups/CSA-03.1-previo-20261013-225656-8b8bc4.sqlite3`.
- Tamaño: 131072 bytes.
- Esquema y datos: idénticos lógicamente.
- `PRAGMA integrity_check`: `ok`; claves foráneas sin infracciones.
- Estado preservado: 19 migraciones y un usuario real.
- Huella del origen: sin cambios durante el respaldo.
- Exclusión comprobada con `git check-ignore`.

El respaldo corresponde al código estable `8e6566e`, previo a la aplicación
académica. No se realizó ninguna restauración o sustitución de bases.

Se aplicó exclusivamente:

```powershell
.\.venv\Scripts\python.exe manage.py migrate academico
```

Resultado: `academico.0001_initial` aplicada correctamente; total 20 migraciones.
No se incluyeron migraciones de datos ni señales de carga automática.

## 5. Oferta y tarifas registradas

Todos los importes son GTQ y corresponden a inscripción y mensualidad. Las 23
tarifas iniciales tienen revisión 1 y estado activo.

| Jornada | Nivel o carrera | Grado | Inscripción | Mensualidad |
| --- | --- | --- | ---: | ---: |
| Matutina | Preprimaria | Prekinder | Q250.00 | Q140.00 |
| Matutina | Preprimaria | Kinder | Q250.00 | Q140.00 |
| Matutina | Preprimaria | Preparatoria | Q250.00 | Q140.00 |
| Matutina | Primaria | Primero | Q260.00 | Q150.00 |
| Matutina | Primaria | Segundo | Q260.00 | Q150.00 |
| Matutina | Primaria | Tercero | Q260.00 | Q150.00 |
| Matutina | Primaria | Cuarto | Q260.00 | Q150.00 |
| Matutina | Primaria | Quinto | Q260.00 | Q150.00 |
| Matutina | Primaria | Sexto | Q260.00 | Q150.00 |
| Matutina | Básico | Primero | Q275.00 | Q200.00 |
| Matutina | Básico | Segundo | Q275.00 | Q225.00 |
| Matutina | Básico | Tercero | Q275.00 | Q225.00 |
| Vespertina | Perito Contador con Orientación en Computación | Cuarto | Q350.00 | Q225.00 |
| Vespertina | Perito Contador con Orientación en Computación | Quinto | Q350.00 | Q250.00 |
| Vespertina | Perito Contador con Orientación en Computación | Sexto | Q350.00 | Q250.00 |
| Vespertina | Perito en Administración de Empresas con Orientación en Computación | Cuarto | Q350.00 | Q225.00 |
| Vespertina | Perito en Administración de Empresas con Orientación en Computación | Quinto | Q350.00 | Q250.00 |
| Vespertina | Perito en Administración de Empresas con Orientación en Computación | Sexto | Q350.00 | Q250.00 |
| Vespertina | Magisterio Infantil Intercultural | Cuarto | Q350.00 | Q225.00 |
| Vespertina | Magisterio Infantil Intercultural | Quinto | Q350.00 | Q250.00 |
| Vespertina | Magisterio Infantil Intercultural | Sexto | Q350.00 | Q250.00 |
| Vespertina | Bachillerato en Ciencias Biológicas | Cuarto | Q375.00 | Q350.00 |
| Vespertina | Bachillerato en Ciencias Biológicas | Quinto | Q375.00 | Q350.00 |

Se conservan seis carreras autorizadas: las cuatro ofertadas y Diseño Gráfico
(dos años) y Perito en Mecánica Automotriz (tres años). Las últimas dos permanecen
activas como catálogo autorizado, con cero ofertas y cero tarifas 2027. Los grados
de Diversificado son compartidos por nivel; no hay ofertas asociadas a esas carreras.

La selección futura debe utilizar `OfertaAcademica.objects.disponibles()`, que
filtra también el estado del ciclo, jornada, nivel, grado y carrera. Se debe
exigir una tarifa vigente antes de formalizar una inscripción u obligación.

## 6. Comando e historial tarifario

Desde la raíz del proyecto:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_oferta_2027 --dry-run
.\.venv\Scripts\python.exe manage.py configurar_oferta_2027
```

La simulación real planificó 1 ciclo, 2 jornadas, 4 niveles, 6 carreras, 15 grados,
23 ofertas y 23 tarifas. Su huella, tamaño y fecha de SQLite permanecieron iguales.
La carga creó esos 74 registros y cuatro relaciones de jornadas permitidas.

El comando compara los registros existentes antes de escribir y vuelve a
planificar dentro de `transaction.atomic`. Solo crea lo ausente. Si difieren
importes, estados o datos de catálogo, si aparecen revisiones adicionales o una
oferta 2027 disponible ajena al catálogo, informa el conflicto y aborta todo.
No hay opción para forzar reemplazos, reactivar bajas o modificar tarifas.

Una segunda ejecución indicó «Sin cambios pendientes» y no cambió la huella,
tamaño ni fecha de SQLite. La simulación posterior también planificó cero altas.
El comando no modifica usuarios, grupos, permisos ni sus asignaciones.

Los importes, moneda, oferta y número de revisión de una tarifa guardada son
inmutables. Cada oferta admite como máximo una revisión activa. Una futura
revisión autorizada deberá conservar la anterior e incorporarse mediante un
servicio explícito; esa interfaz no forma parte de esta etapa.

`valores_para_obligacion()` proporciona los importes `Decimal`, moneda, revisión,
identificador y meses que el futuro módulo deberá copiar a la obligación, junto
con su referencia histórica. No basta con recalcular desde una tarifa vigente.
No se generaron obligaciones o registros de mensualidades por estudiante.

## 7. Administración

Los siete modelos están registrados con filtros, búsquedas y ordenamiento.
Se reutiliza `TechnicalSuperuserAdminMixin`, exigiendo usuario activo, staff y
superusuario técnico en el servidor, aunque otro staff tenga permisos nativos.

Se permite administrar catálogos y disponibilidad. Los campos estructurales
utilizados quedan protegidos, las tarifas son de consulta y el borrado académico
está bloqueado. UserAdmin y GroupAdmin mantienen sus controles anteriores.
Los grupos institucionales no reciben permisos académicos ni flags administrativos.

## 8. Pruebas y comprobaciones

Comandos ejecutados:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio pendiente.
- Suite completa: 136 pruebas aprobadas en 55.654 segundos.
- 84 pruebas anteriores conservadas; 52 nuevas: 32 de catálogo, 12 de carga y 8 de Admin.

Se comprobaron las 23 tarifas mediante expectativas independientes del catálogo
fuente, validaciones y restricciones SQL, coherencia académica, meses enero–octubre,
historial, disponibilidad, cargas parciales compatibles, idempotencia sin UPDATE,
dry-run sin SQL de escritura, conflictos sin sustitución y rollback ante un fallo
intermedio. Las pruebas M2M cubren ambos sentidos y ofertas desactivadas.

Las peticiones HTTP de Admin comprueban acceso técnico, rechazo de staff incluso
con permisos completos, bloqueo de escrituras y retiro de jornadas, y compatibilidad
de dashboard, UserAdmin, GroupAdmin y política financiera institucional.
Todos los actores de ensayo se utilizaron exclusivamente en la base aislada.

La verificación real posterior leyó SQLite con `mode=ro`, contrastó los 23 casos
con los importes solicitados y comprobó integridad y claves foráneas: todo correcto.

## 9. Conservación de información y Git

Se compararon huellas por fila de todas las tablas anteriores con el estado
previo: ninguna fila fue modificada o eliminada. Se conservan el usuario, hash
de contraseña, flags, grupos, 19 relaciones grupo-permiso y sesión existentes.
No se mostraron identidades, correos, contraseñas o valores de `.env`.

Además de los nuevos datos académicos, Django añadió siete ContentTypes, 28
permisos nativos de los modelos y un registro de migración. No se cambiaron
permisos previos ni se asignaron los nuevos a usuarios o grupos.

Estado final:

- Usuarios reales: 1; superusuario activo con acceso a Admin: 1.
- Grupos institucionales: 4; asignaciones personales sin cambios.
- Catálogo: 1 ciclo, 2 jornadas, 4 niveles, 6 carreras y 15 grados.
- Ofertas disponibles y tarifas: 23 y 23.
- Migraciones: 20; integridad SQLite `ok`, sin infracciones de claves foráneas.
- `.env`, frontend, usuarios y controles de acceso anteriores: conservados.
- Rama `main`; tres commits locales, último `8e6566e`.
- CSA-03.1 queda modificado o no rastreado, sin preparar para commit.
- Sin remotos ni push; secretos, bases, respaldo, entornos y `media/` excluidos.

La comparación de archivos previos confirmó que solo cambiaron `README.md` y
el registro de la aplicación en `config/settings.py`. La revisión final de 80
archivos candidatos no encontró la clave secreta local ni claves privadas.
La migración académica es versionable y el respaldo conserva su huella original.

## 10. Observaciones y pendientes

- Esperar revisión antes de implementar estudiantes, expedientes o inscripciones.
- La tarjeta Inscripciones y los otros siete módulos continúan deshabilitados.
- No hay pagos, cobros ni registros financieros implementados.
- La gestión institucional detallada del catálogo y las revisiones tarifarias
  requieren servicios y permisos futuros; actualmente se reserva al administrador técnico.
- Las comparaciones entre entidades se validan en modelos y formularios. Evitar
  `bulk_create`, `bulk_update`, `QuerySet.update`, SQL y escrituras directas de
  tablas intermedias que omitan esas validaciones; requieren un procedimiento revisado.
- El año del dashboard conserva su presentación 2027; el futuro módulo deberá
  utilizar el ciclo y ofertas de la base, sin incluir importes en vistas o formularios.
- WordPress, hosting, producción, contraseñas y variables de entorno no se modificaron.

Para revisar los catálogos, iniciar el servidor local y entrar en `/admin/` con
la cuenta técnica existente. El login y dashboard mantienen sus rutas y apariencia.
