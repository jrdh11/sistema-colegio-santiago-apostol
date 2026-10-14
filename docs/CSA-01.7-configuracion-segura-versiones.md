# CSA-01.7 — Configuración segura y control de versiones

Fecha: 13 de octubre de 2026, America/Guatemala.

Resultado: configuración sensible separada del código y repositorio Git local
inicializado en `main`, con la base de datos y el superusuario conservados.

## 1. Inspección y alcance

Se confirmó el directorio exclusivo del proyecto:
`C:\Users\Precision\Documents\sistema-colegio-santiago-apostol`.

La estructura conserva `config`, `apps/usuarios`, `docs`, `media`, `static`,
`templates` y `.venv`. El modelo activo sigue siendo `usuarios.Usuario`.
Al comenzar existía `db.sqlite3`, con 19 migraciones aplicadas, un usuario y un
superusuario activo con acceso al admin. No existían `.env` ni un repositorio Git.

No se modificaron otros proyectos ni se crearon módulos académicos. No se
ejecutaron migraciones, `flush`, creación de superusuarios ni comandos de
eliminación o reinicialización de SQLite.

## 2. Archivos creados y modificados

| Archivo o directorio | Acción | Propósito |
| --- | --- | --- |
| `config/settings.py` | Modificado | Carga de `.env` y lectura de las tres variables solicitadas. |
| `.gitignore` | Modificado | Exclusiones de secretos, entornos, SQLite, copias de seguridad, cachés y archivos privados. |
| `.env` | Creado; privado y excluido | Clave nueva generada de forma segura y valores de desarrollo local. |
| `.env.example` | Creado; versionable | Nombres de variables y marcador ilustrativo, sin secretos reales. |
| `requirements.txt` | Creado | Versiones instaladas de las dependencias necesarias. |
| `README.md` | Creado | Preparación en Windows, entorno, ejecución, migraciones, pruebas y Git. |
| `config/tests.py` | Creado | Ocho pruebas aisladas para la configuración del entorno. |
| `docs/CSA-01.7-configuracion-segura-versiones.md` | Creado | Este reporte. |
| `.git/` | Inicializado | Metadatos del repositorio Git local, con rama inicial `main`. |

`db.sqlite3`, el modelo de usuarios, su migración inicial y las ocho pruebas de
usuarios de CSA-01.6 no se modificaron. Los archivos temporales de auditoría se
retiraron al finalizar.

## 3. Variables de entorno y dependencias

`python-dotenv` carga el `.env` ubicado en `BASE_DIR`, con `override=False`.
Las variables del sistema tienen prioridad.

- `DJANGO_SECRET_KEY`: obligatoria, sin clave real en el código fuente. Se
  rechazan una clave ausente o vacía y el marcador de `.env.example`. La clave
  local se generó mediante `secrets.token_urlsafe(64)` y no se mostró en la salida.
- `DJANGO_DEBUG`: acepta `true/false`, `1/0`, `yes/no` y `on/off`, ignorando
  mayúsculas y espacios. Un valor inválido produce un error claro. El valor
  predeterminado es `False`; el `.env` local establece `True`.
- `DJANGO_ALLOWED_HOSTS`: lista separada por comas, con espacios y entradas
  vacías eliminados. El entorno local utiliza `localhost`, `127.0.0.1` y `[::1]`.

Se mantuvieron SQLite, español, `America/Guatemala`, `USE_TZ=True` y
`AUTH_USER_MODEL = "usuarios.Usuario"`.

| Dependencia | Versión instalada y fijada | Uso |
| --- | --- | --- |
| Django | 5.2.18 | Framework del proyecto; versión conservada. |
| python-dotenv | 1.2.4 | Carga de variables desde `.env`; dependencia añadida. |
| asgiref | 3.12.1 | Dependencia de Django. |
| sqlparse | 0.6.0 | Dependencia de Django. |
| tzdata | 2026.5 | Datos de zonas horarias, necesarios en Windows. |

Python se mantuvo en 3.12.10. No se actualizaron Django ni sus dependencias
existentes. `pip check` no detectó dependencias incompatibles.

La primera instalación restringida de `python-dotenv` dejó de responder y se
interrumpió. El segundo intento, con permiso para acceder fuera del entorno
restringido, instaló correctamente la dependencia en `.venv`.

## 4. Verificaciones

Comandos ejecutados con el intérprete del entorno virtual:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe -m pip check
```

Resultados:

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio detectado; no se generaron migraciones.
- `test`: 16 pruebas aprobadas, incluyendo las ocho de CSA-01.6 y ocho nuevas.
- `pip check`: ninguna dependencia incompatible.

Las nuevas pruebas utilizan una copia temporal de `settings.py`, archivos `.env`
ficticios y variables aisladas. Comprueban carga del archivo, prioridad del
entorno, valores predeterminados, claves ausentes o ilustrativas, booleanos válidos
e inválidos y normalización de hosts. No acceden al `.env` ni a SQLite del proyecto.

WSGI y ASGI inicializan correctamente. Un servidor local temporal respondió
HTTP 200 en `/admin/login/`, en español y con protección CSRF. Se detuvo el
servidor al concluir la verificación.

## 5. Base de datos y superusuario

Se comparó la huella SHA-256 de `db.sqlite3` antes y después de las tareas:
el archivo se conserva idéntico byte por byte. Su tamaño y fecha de modificación
tampoco cambiaron.

- Migraciones aplicadas: 19.
- Usuarios: 1.
- Superusuarios: 1, activo y con acceso al admin.
- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: sin infracciones.

La comprobación se realizó mediante conexiones SQLite de solo lectura. La
identidad, correo y contraseña del superusuario no se muestran en este reporte.
No se solicitó ni se probó su contraseña real; los ensayos de autenticación se
ejecutaron con usuarios ficticios en la base aislada de pruebas.

## 6. Estado de Git y exclusión de secretos

Se ejecutó `git init -b main` exclusivamente en el directorio CSA.

- Rama inicial: `main`.
- Commits: 0.
- Archivos preparados en el índice: 0.
- Remotos: ninguno.
- Archivos candidatos para versionarse: 22, incluyendo este reporte.
- Los archivos aparecen como no rastreados hasta su incorporación autorizada.

Se comprobó con Git que 18 rutas representativas quedan excluidas: `.env` y
variantes locales, entornos virtuales, SQLite y archivos auxiliares, copias de
seguridad, cachés, archivos de `media`, archivos temporales, claves, certificados
privados y registros locales.

El código, las migraciones, `.env.example`, `requirements.txt`, `.gitignore` y la
documentación quedan disponibles para versionarse. `.env.example` contiene
únicamente nombres de variables y valores ilustrativos.

La auditoría de los archivos candidatos comprobó que no incluyen la clave nueva
ni la antigua clave literal del código. También revisó formatos comunes de claves
privadas, credenciales y hashes de contraseñas; no encontró credenciales reales.
Las claves de los archivos de pruebas son datos ficticios identificados como tales.

## 7. Problemas y decisiones pendientes

No quedan bloqueos técnicos detectados. El primer commit queda pendiente de
autorización. No se creó ni se configuró un repositorio remoto y no se realizó push.

Al sustituir la clave secreta, las sesiones o firmas anteriores pueden dejar de
ser válidas. Si el administrador tenía una sesión abierta, debe volver a iniciar
sesión; su cuenta y contraseña se conservan.

La instalación actual mantiene el desarrollo local habilitado. No se añadieron
ajustes de producción que impidan su funcionamiento.
