# CSA-01.6 — Configuración inicial de base de datos y administración

Fecha: 13 de octubre de 2026, America/Guatemala.

Resultado: configuración inicial completada y verificada para desarrollo local.

## 1. Revisión inicial y archivos

Se confirmó el directorio de trabajo exclusivo del proyecto:
`C:\Users\Precision\Documents\sistema-colegio-santiago-apostol`.
La estructura inicial contiene `manage.py`, `config/`, `apps/usuarios/`,
`docs/`, `media/`, `static/`, `templates/` y `.venv/`.
El entorno utiliza Python 3.12.10 y Django 5.2.18; no se actualizaron versiones.

El modelo `Usuario` hereda de `AbstractUser`. La aplicación está registrada como
`apps.usuarios.apps.UsuariosConfig`, con etiqueta `usuarios`, y
`AUTH_USER_MODEL = "usuarios.Usuario"` resuelve correctamente al modelo.
No fue necesario modificar `models.py`, `apps.py` ni las rutas existentes del admin.

Archivos modificados:

- `apps/usuarios/admin.py`: registro de `Usuario` mediante una clase que hereda
  de `UserAdmin`, conservando los formularios de usuarios, grupos y permisos de Django.
- `apps/usuarios/tests.py`: ocho pruebas de integración y autenticación básica.
- `config/settings.py`: `LANGUAGE_CODE = 'es'` y
  `TIME_ZONE = 'America/Guatemala'`. `USE_TZ = True` se conservó.

Archivos creados:

- `apps/usuarios/migrations/0001_initial.py`: migración inicial del modelo personalizado.
- `.gitignore`: exclusión de `.venv/`, SQLite local y sus archivos auxiliares,
  `.env`, cachés de Python, archivos temporales y todo el contenido de `media/`.
- `db.sqlite3`: base local nueva, excluida de Git.
- `docs/CSA-01.6-configuracion-inicial.md`: este reporte.

## 2. Migraciones generadas y aplicadas

Antes de generar migraciones se comprobó que no existía la base SQLite configurada.
No hubo bases existentes que eliminar, sobrescribir o reconvertir.

La migración `usuarios.0001_initial` crea `Usuario`, sus relaciones con grupos y
permisos y su administrador de modelo `UserManager`. Depende de
`auth.0012_alter_user_first_name_max_length`.

Se aplicaron correctamente 19 migraciones:

| Aplicación | Migraciones aplicadas |
| --- | --- |
| `usuarios` | `0001_initial` |
| `contenttypes` | `0001_initial` y `0002_remove_content_type_name` |
| `auth` | Las 12 migraciones estándar, de `0001_initial` a `0012_alter_user_first_name_max_length` |
| `admin` | `0001_initial`, `0002_logentry_remove_auto_add`, `0003_logentry_add_action_flag_choices` |
| `sessions` | `0001_initial` |

Las migraciones de `auth` se registran como aplicadas, pero el modelo intercambiado
evita crear la tabla `auth_user`: la tabla de usuarios es `usuarios_usuario`.
La relación del historial de Django Admin apunta a esa tabla personalizada.

## 3. Resultados de las verificaciones

Comandos ejecutados con el intérprete del entorno virtual:

```powershell
.\.venv\Scripts\python.exe manage.py makemigrations usuarios
.\.venv\Scripts\python.exe manage.py migrate --plan
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

Resultados:

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio detectado.
- `test`: ocho pruebas aprobadas en 13.956 segundos.

Las pruebas comprueban el modelo activo, el registro mediante `UserAdmin`, las
rutas del admin, la creación con contraseña almacenada como hash, la autenticación
correcta, el rechazo de claves incorrectas y usuarios inactivos y el inicio de sesión.
Los usuarios y credenciales ficticias se utilizaron únicamente en la base aislada
de pruebas, que Django destruyó al finalizar.

También se verificó el arranque de las aplicaciones WSGI y ASGI. Se inició
`runserver` brevemente en un puerto local disponible, con `--noreload`, y
`/admin/login/` respondió HTTP 200 con idioma español y formulario con protección
CSRF. El proceso de verificación se detuvo al terminar.

## 4. Advertencias y control de alcance

- Esta carpeta todavía no es un repositorio Git. No se inicializó Git ni se
  realizaron commits o push.
- Las reglas de `.gitignore` se comprobaron con Git en un repositorio temporal:
  diez exclusiones verificadas y cuatro rutas aptas para versionarse, incluyendo
  `migrations/0001_initial.py` y `migrations/__init__.py`.
- No se encontraron incompatibilidades con `AUTH_USER_MODEL` ni problemas en las pruebas.
- La configuración sigue siendo de desarrollo local. No se modificaron
  configuraciones de producción, otros proyectos, WordPress ni el hosting.
- No se crearon módulos de estudiantes, inscripciones o pagos, ni superusuarios.

## 5. Estado final de la base de datos

Base: `db.sqlite3`, dentro del directorio del proyecto CSA.

- Base nueva con 19 migraciones aplicadas.
- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: sin infracciones.
- Tabla de usuarios: `usuarios_usuario`; no existe `auth_user`.
- Usuarios: 0. Superusuarios: 0.
- Grupos y permisos disponibles mediante la estructura estándar de Django.
- No se eliminaron datos ni se añadieron cuentas reales.

## 6. Crear el primer superusuario e iniciar el servidor

Desde PowerShell:

```powershell
Set-Location "C:\Users\Precision\Documents\sistema-colegio-santiago-apostol"
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

`createsuperuser` solicita interactivamente los datos y la contraseña, que no debe
añadirse al código ni al reporte. Después, abrir `http://127.0.0.1:8000/admin/`.
Para detener el servidor local, utilizar `Ctrl+C`.
