# Sistema Integral de Gestión Escolar del Colegio Santiago Apóstol

Proyecto CSA: plataforma Django destinada a evolucionar hacia la gestión integral
del colegio. Actualmente incluye el modelo personalizado `usuarios.Usuario`,
autenticación institucional, dashboard responsivo, grupos, permisos y Django Admin.
Los módulos académicos todavía no se han implementado.

## Tecnologías

- Python 3.12.10.
- Django 5.2.18.
- SQLite para desarrollo local.
- `python-dotenv` para configuración mediante variables de entorno.
- Bootstrap 5.3.8, servido desde archivos locales, y CSS/JavaScript propios.
- Windows 11, PowerShell y Git.

Las versiones instaladas están fijadas en `requirements.txt`, incluyendo las
dependencias de Django y los datos de zonas horarias necesarios en Windows.

## Estructura actual

```text
apps/
  core/                 Dashboard, catálogo de módulos y controles de acceso
  usuarios/             Modelo Usuario, administración, pruebas y migraciones
config/                  Configuración, URLs, WSGI, ASGI y pruebas del entorno
docs/                    Reportes de las etapas CSA
media/                   Fotografías y documentos privados; excluidos de Git
static/                  Archivos estáticos del proyecto
templates/               Plantillas del proyecto
.env                     Configuración local privada; excluida de Git
.env.example             Variables ilustrativas para nuevas instalaciones
.gitignore               Exclusiones del control de versiones
db.sqlite3               Base local; excluida de Git
manage.py                Comandos administrativos de Django
requirements.txt         Dependencias con versiones fijadas
```

Git no registra directorios vacíos. `static/`, `templates/` y `media/` pueden estar
ausentes en una copia obtenida desde Git hasta que se necesiten.

## Preparación del entorno en Windows

Desde PowerShell, situarse en el directorio del proyecto. Para una instalación
nueva, crear el entorno virtual si todavía no existe:

```powershell
Set-Location "C:\Users\Precision\Documents\sistema-colegio-santiago-apostol"
if (-not (Test-Path -LiteralPath .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Los comandos usan directamente el intérprete del entorno virtual y no requieren
activarlo ni cambiar la política de ejecución de PowerShell.

## Variables de entorno

Si `.env` ya existe, conservarlo. Para una instalación nueva:

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

Reemplazar el marcador de la clave con este comando. Genera una clave aleatoria,
la escribe en `.env` sin mostrarla y conserva una clave existente si el marcador
ya no está presente:

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; import secrets; p = Path('.env'); text = p.read_text(encoding='utf-8'); marker = 'REEMPLAZAR_CON_UNA_CLAVE_GENERADA_LOCALMENTE'; p.write_text(text.replace(marker, secrets.token_urlsafe(64)), encoding='utf-8') if marker in text else None"
```

| Variable | Uso |
| --- | --- |
| `DJANGO_SECRET_KEY` | Clave privada propia; obligatoria. El marcador de `.env.example` se rechaza. |
| `DJANGO_DEBUG` | `True` para desarrollo local. Admite `true/false`, `1/0`, `yes/no` y `on/off`, sin distinguir mayúsculas. Si falta, usa `False`; un valor inválido produce un error claro. |
| `DJANGO_ALLOWED_HOSTS` | Hosts separados por comas, sin esquema ni puerto. El ejemplo usa `localhost,127.0.0.1,[::1]`. Si falta, usa esos hosts locales. |

`config/settings.py` carga exclusivamente el `.env` situado en la raíz del
proyecto. Las variables definidas en el sistema tienen prioridad sobre el archivo.
No compartir `.env` ni guardar claves reales en documentación, código o commits.
Cambiar `DJANGO_SECRET_KEY` puede invalidar sesiones y firmas previas; las cuentas
y sus contraseñas se conservan.

La configuración regional es español, `America/Guatemala` y `USE_TZ=True`.

## Migraciones y ejecución local

En una instalación nueva o cuando existan migraciones pendientes:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
```

La base existente del proyecto ya contiene las 19 migraciones de la etapa
CSA-01.6 y un superusuario creado manualmente. No debe eliminarse ni recrearse.
La base no viaja en Git; una copia nueva comienza con su propia SQLite.

Iniciar el servidor:

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Abrir `http://127.0.0.1:8000/login/` e iniciar sesión con la cuenta existente.
El panel privado está en `/dashboard/`; cerrar sesión utiliza un formulario POST
protegido por CSRF. Django Admin permanece disponible en `/admin/`.
Detener el servidor con `Ctrl+C`.

Solo en una instalación nueva que aún no tenga un administrador, crearlo
manualmente con `manage.py createsuperuser`, utilizando el intérprete del entorno
virtual. La contraseña se introduce de forma interactiva y no se versiona.

## Verificaciones y desarrollo

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

Las pruebas usan una base aislada y configuración ficticia; no crean usuarios en
`db.sqlite3`. Después de un cambio deliberado en modelos, generar y revisar las
migraciones con `manage.py makemigrations`, y aplicar únicamente las revisadas.
Los archivos Python de `apps/usuarios/migrations/` deben versionarse.

La suite cuenta con 84 pruebas, incluyendo autenticación, CSRF, redirecciones,
logout, dashboard, roles institucionales y permisos nativos. El año escolar del panel está fijado en
2027 mediante `apps/core/constants.py`. El catálogo de módulos y los controles
para sus futuras vistas se encuentran en `apps/core/modules.py` y
`apps/core/permissions.py`; todos los módulos permanecen deshabilitados.

## Roles institucionales

`apps/core/role_catalog.py` declara los 14 permisos, sus autoridades y la matriz
de Dirección, Coordinación Académica, Secretaría y Docente. Los permisos se
asocian al ContentType existente de `usuarios.Usuario`; no hay migraciones nuevas.

Para consultar y aplicar la configuración:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_roles --dry-run
.\.venv\Scripts\python.exe manage.py configurar_roles
```

El comando es idempotente y transaccional. Sincroniza únicamente los permisos de
este catálogo en los cuatro grupos, preservando otros grupos y permisos ajenos.
No crea usuarios, no asigna grupos a cuentas ni cambia flags o contraseñas.
La matriz de estos grupos se mantiene en el catálogo; una edición manual de sus
permisos gestionados se reconciliará en la siguiente ejecución.

Dirección recibe 9 permisos, Coordinación 6, Secretaría 4 y Docente 0. Todos los
usuarios activos autenticados conservan acceso al dashboard. Los permisos de
cobro y solicitudes financieras requieren asignación individual explícita al
personal de caja autorizado; no se conceden a los grupos por defecto.

Las futuras vistas deben usar `module_access_required` y, para cada operación,
`institutional_permission_required`. Las autorizaciones financieras requieren
pertenecer a Dirección y una asignación real del permiso específico, incluso
para un superusuario técnico. `can_authorize_correction` impide autoaprobar
correcciones. No hay operaciones financieras implementadas.

La validación de delegación está en `apps/core/teacher_access.py`: Coordinación
o Dirección solo podrán habilitar consultas académicas permitidas a otro docente
activo cuando exista el módulo funcional. No habilita cobros, aprobaciones o
permisos administrativos. La interfaz y la asignación persistente quedan pendientes.

Usuarios y grupos en Django Admin están reservados al superusuario técnico.
Los grupos institucionales no conceden `is_staff` ni `is_superuser`.

## Control de versiones

La rama inicial es `main`. El commit `e924736` conserva el estado de CSA-01;
`84d62b7` conserva el login y dashboard de CSA-02.1. Los cambios de CSA-02.2 quedan
pendientes de revisión, sin un commit adicional.
Revisar los archivos antes de cualquier incorporación:

```powershell
git status --short --untracked-files=all
git ls-files --others --exclude-standard
git check-ignore -v .env db.sqlite3 .venv media
```

Se versionan el código, las migraciones, `requirements.txt`, `.env.example`,
`.gitignore` y la documentación. Se excluyen los secretos, entornos virtuales,
bases locales, copias de seguridad, cachés y archivos privados de `media/`.
El repositorio no tiene remotos y no se ha realizado push.

Reportes: [CSA-01.6](docs/CSA-01.6-configuracion-inicial.md),
[CSA-01.7](docs/CSA-01.7-configuracion-segura-versiones.md) y
[CSA-02.1](docs/CSA-02.1-login-dashboard.md).

Política institucional: [CSA-02.2](docs/CSA-02.2-roles-permisos.md).
