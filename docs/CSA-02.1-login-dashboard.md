# CSA-02.1 — Login institucional y Dashboard

Fecha: 13 de octubre de 2026, America/Guatemala.

Resultado: login institucional y dashboard responsivo implementados, con
autenticación y permisos nativos de Django, sin modificar la base existente.
Los cambios de esta etapa quedan pendientes de revisión.

## 1. Resumen de implementación

Se verificaron el directorio exclusivo del colegio y la rama `main`. Antes de
implementar la interfaz se revisaron los 22 archivos del estado inicial y el
índice de Git: no se encontraron claves reales, bases, entornos ni archivos
privados entre los archivos preparados.

Se creó el punto de restauración del código mediante el único commit local:

```text
e924736
CSA-01: configuracion inicial segura del sistema escolar
```

Después se creó `apps.core` mediante `manage.py startapp` y se registró como
`apps.core.apps.CoreConfig`. Core contiene el dashboard privado, el catálogo
central de módulos y las utilidades de control de acceso futuro. No define
modelos ni requiere tablas o migraciones nuevas.

La interfaz utiliza plantillas compartidas, CSS propio y Bootstrap 5.3.8 local.
El CSS y JavaScript de Bootstrap se verificaron con los hashes SHA-384 de la
[documentación oficial](https://getbootstrap.com/docs/5.3/getting-started/download/).
La licencia MIT se conserva junto a los archivos. No se añadieron dependencias
Python ni herramientas de compilación.

El espacio del logotipo está reservado con texto y borde discontinuo. No se
inventó un logotipo. La paleta azul y verde es provisional y no se presenta como
la identidad gráfica oficial del colegio.

## 2. Archivos creados y modificados

Modificados:

- `config/settings.py`: registro de Core, directorio estático y rutas de login,
  dashboard y logout.
- `config/urls.py`: inclusión de rutas con namespaces, conservando Django Admin.
- `apps/usuarios/views.py`: `InicioSesionView`, basada en `LoginView`.
- `README.md`: estructura, nuevas rutas, verificaciones y estado de Git.

Creados:

- `apps/core/__init__.py`, `apps.py`, `admin.py`, `models.py`, `views.py`,
  `tests.py` y `migrations/__init__.py`: estructura estándar de la aplicación.
- `apps/core/constants.py`: año escolar 2027 y nombres de roles previstos.
- `apps/core/modules.py`: catálogo inmutable de los ocho módulos.
- `apps/core/permissions.py`: comprobación nativa de permisos y decorador para
  futuras vistas de módulos.
- `apps/core/urls.py`: rutas del inicio y dashboard.
- `apps/usuarios/forms.py`: formulario institucional basado en `AuthenticationForm`.
- `apps/usuarios/urls.py`: login y logout.
- `apps/usuarios/test_autenticacion.py`: pruebas HTTP y de seguridad del acceso.
- `templates/base.html` y `templates/dashboard_base.html`: estructura compartida.
- `templates/includes/brand.html`, `icon.html` y `messages.html`: componentes reutilizables.
- `templates/usuarios/login.html` y `templates/core/dashboard.html`: pantallas de esta etapa.
- `static/core/css/csa.css`, `js/csa.js` e `img/icons.svg`: estilos, mejora opcional
  de contraseña e iconos de interfaz; los iconos no son un logotipo institucional.
- `static/vendor/bootstrap/`: CSS, bundle JS, licencia y referencia de procedencia.
- `docs/CSA-02.1-login-dashboard.md`: este reporte.

Las capturas de revisión con datos ficticios se conservaron localmente en
`tmp/csa021-visual/`, excluido de Git. Los perfiles y servidores temporales se
cerraron y los scripts de revisión se retiraron al finalizar.

## 3. Rutas disponibles

| Ruta | Método | Namespace | Comportamiento |
| --- | --- | --- | --- |
| `/` | GET | `core:inicio` | Redirige al dashboard, que exige autenticación. |
| `/login/` | GET, POST | `usuarios:login` | Formulario y autenticación institucional. |
| `/dashboard/` | GET | `core:dashboard` | Panel de usuarios autenticados. |
| `/logout/` | POST | `usuarios:logout` | Cierra la sesión y redirige al login; GET devuelve 405. |
| `/admin/` | Rutas nativas | `admin:index` | Administración nativa, con comprobaciones de acceso de Django. |

El dashboard anónimo redirige a `/login/?next=/dashboard/`. Sin un destino `next`
válido, el login correcto redirige al dashboard. Django rechaza destinos externos.
Un usuario ya autenticado que visite el login vuelve al dashboard.

## 4. Estado de autenticación y permisos

Se mantienen `usuarios.Usuario`, el backend nativo, los hashes de contraseñas,
las sesiones y los middleware de seguridad de Django. Login y logout cuentan con
CSRF. El error de credenciales es claro y no confirma si una cuenta existe. No se
vuelve a renderizar la contraseña introducida.

Logout utiliza `LogoutView` de Django 5.2: el cierre requiere POST con CSRF.
El dashboard aplica `login_required` y evita el almacenamiento en caché de su
contenido privado. El acceso a Django Admin sigue protegido en el servidor;
su enlace aparece únicamente para usuarios con `is_staff`.

No hay registro público, recuperación de contraseñas ni creación automática de
cuentas. No se cambiaron contraseñas, grupos o permisos de la base real.

Los roles Dirección, Coordinación Académica, Secretaría y Docente quedan
declarados como referencia para CSA-02.2. No se crearon grupos en la base existente.

`can_access_module` requiere usuario autenticado y activo, módulo habilitado,
ruta configurada y permiso concedido mediante `user.has_perm`. Esto reconoce
permisos directos, permisos de grupos y el comportamiento nativo del superusuario.
`module_access_required` comprueba lo mismo en el servidor: redirige a usuarios
anónimos y deniega el acceso a quienes no tengan el permiso. Las futuras vistas
de cada módulo deberán utilizar ese decorador.

Todos los módulos actuales están deshabilitados. Por eso sus tarjetas y elementos
del menú son informativos y no apuntan a rutas inexistentes, incluso al entrar
como superusuario. El superusuario sí puede ingresar al dashboard y al admin.

| Tarjeta | Estado actual |
| --- | --- |
| Inscripciones | En desarrollo — Inscripciones 2027 |
| Calendario de Actividades | Próximamente |
| Horario diario | Próximamente |
| Registro de Calificaciones | Próximamente |
| Pagos | Próximamente |
| Estado de Cuenta | Próximamente |
| Notas | Próximamente |
| Noticias | Próximamente |

## 5. Resultados de pruebas y conservación de datos

Comandos ejecutados:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio detectado.
- `test`: 45 pruebas aprobadas en 6.913 segundos.
- Se conservan las 16 pruebas anteriores; se añadieron 18 de autenticación
  institucional y 11 de permisos de módulos.

Las pruebas cubren login, credenciales incorrectas, usuarios inactivos, sesión,
rutas privadas, redirecciones locales y externas, logout POST y rechazo de GET,
CSRF obligatorio, superusuario, Django Admin y permisos nativos. Los grupos y
usuarios ficticios se crearon exclusivamente en la base aislada de pruebas,
destruida al finalizar.

La revisión visual utilizó las plantillas reales y un usuario ficticio sin guardar,
en una instancia headless de Chrome con perfil temporal. La herramienta Browser
de la sesión no disponía de un ejecutor utilizable; se empleó el navegador local
aislado para obtener capturas y comprobar el diseño.

Se revisaron anchos reales de 1440, 390 y 320 píxeles, sin desbordamiento horizontal.
Se comprobó la apertura del menú móvil y el botón de mostrar contraseña. Se
corrigió el espaciado del menú de escritorio detectado durante la revisión.
El diseño incluye etiquetas de formulario, mensajes de error accesibles, enlace
para saltar al contenido, controles con nombres accesibles, foco visible y soporte
para preferencia de movimiento reducido.

WSGI y ASGI iniciaron correctamente. `runserver` respondió HTTP 200 en el login y
sirvió CSS, JS e iconos locales. El dashboard anónimo redirigió al login, y Django
Admin conservó su pantalla de acceso. El servidor de verificación quedó detenido.

Se compararon las huellas de los archivos antes y después:

- `db.sqlite3`: idéntica byte por byte, con tamaño y fecha de modificación iguales.
- `.env`: sin cambios.
- `apps/usuarios/models.py`: sin cambios.
- Migraciones aplicadas: 19.
- Usuarios reales: 1; superusuario activo con acceso al admin: 1.
- Integridad SQLite: `ok`; claves foráneas sin infracciones.

No se solicitó ni se probó la contraseña real del superusuario. La conservación
de toda la base confirma que su cuenta y hash de contraseña permanecen intactos.

## 6. Estado de Git

- Rama: `main`.
- Único commit: `e924736`, correspondiente al estado previo de CSA-01.
- Cambios de CSA-02.1: modificados o no rastreados, pendientes de revisión.
- Índice después del commit inicial: sin cambios preparados.
- Remotos: ninguno. No se realizó push ni un segundo commit.

Se conservaron las exclusiones de `.gitignore`. `.env`, SQLite, `.venv`, archivos
temporales y contenido privado de `media/` permanecen fuera del control de versiones.
Las migraciones, plantillas, código y archivos estáticos sí pueden versionarse.

## 7. Instrucciones para probar la interfaz

Desde PowerShell:

```powershell
Set-Location "C:\Users\Precision\Documents\sistema-colegio-santiago-apostol"
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

1. Abrir `http://127.0.0.1:8000/login/` e introducir las credenciales de la cuenta
   existente, sin compartirlas ni incluirlas en archivos.
2. Comprobar que aparece `/dashboard/`, el nombre del usuario, el año 2027 y las
   ocho tarjetas con sus estados.
3. Reducir la ventana o usar un dispositivo móvil y abrir el menú lateral con
   el botón de navegación.
4. Entrar en Administración con el superusuario para verificar el acceso nativo.
5. Pulsar Cerrar sesión y comprobar que vuelve al login. Visitar directamente
   `/dashboard/` después del cierre debe volver a solicitar autenticación.
6. Detener el servidor con `Ctrl+C`.

## 8. Limitaciones y pendientes

- Pendiente de revisión del usuario antes de continuar a CSA-02.2.
- El logotipo oficial y la validación de colores institucionales están pendientes.
- CSA-02.2 completará la creación y asignación detallada de grupos y permisos.
- Los ocho módulos son tarjetas informativas: no hay formularios de inscripciones,
  pagos, calificaciones, movimientos financieros ni datos académicos simulados.
- No se implementó registro público ni recuperación de contraseñas.
- No se modificaron WordPress, hosting, tarifas, producción ni otros proyectos.
- No se realizaron cambios de base, borrados de información, `flush` ni creación
  de superusuarios en la base real.
- El año 2027 se configura expresamente en `apps/core/constants.py`; todavía no
  existe un modelo de ciclos escolares.
