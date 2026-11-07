# CSA-PROD-01 — Preparación para producción

Fecha: 5 de noviembre de 2026, America/Guatemala. Preparación para Ubuntu 24.04,
Python 3.12, PostgreSQL, Gunicorn, Nginx y `sistema.cosanta.edu.gt`. No se ha
desplegado, creado una base de producción ni trasladado datos locales. Rama
`main`, último commit publicado al iniciar: `481ec925` (favicon institucional).

## Configuración y variables

Desarrollo conserva `config.settings`, `.env`, SQLite y la ejecución Windows.
El servicio Linux deberá definir `DJANGO_SETTINGS_MODULE=config.settings_production`;
ese módulo no lee el `.env` local y exige una clave de producción distinta,
dominios explícitos y PostgreSQL. Copiar
`deploy/production.env.example` a `/etc/csa/csa.env` **fuera del repositorio**,
reemplazar todos los marcadores y restringirlo a root (`0600`). No compartir
claves entre desarrollo, producción o copias de prueba.

| Variable | Uso |
| --- | --- |
| `DJANGO_PROD_SECRET_KEY` | Clave aleatoria exclusiva, al menos 50 caracteres. |
| `DJANGO_DEBUG` | `False`; `True` impide arrancar. |
| `DJANGO_ALLOWED_HOSTS` | Dominios explícitos; debe incluir `sistema.cosanta.edu.gt`. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Orígenes HTTPS explícitos de los hosts autorizados. |
| `CSA_DB_NAME`, `CSA_DB_USER`, `CSA_DB_PASSWORD`, `CSA_DB_HOST`, `CSA_DB_PORT` | Conexión PostgreSQL dedicada. |
| `CSA_STATIC_ROOT` | Destino absoluto de `collectstatic`, separado de `static/` y de medios privados. |
| `CSA_PRIVATE_MEDIA_ROOT` | Directorio absoluto privado fuera del código, sin alias Nginx. |
| `CSA_HSTS_SECONDS` | Inicio `300` después de comprobar HTTPS; aumentar por etapas. |

La configuración activa `DEBUG=False`, HTTPS, cookies seguras, `X-Frame-Options:
DENY`, `nosniff`, política de referencia y aislamiento de apertura. Django confía
en `X-Forwarded-Proto` **solo** bajo el Nginx local que sustituye ese encabezado;
Gunicorn debe escuchar exclusivamente en `127.0.0.1`. Nunca exponer su puerto.
HSTS no incluye subdominios ni preload, porque existe otra página institucional.
Los errores de Django se registran por nivel y código HTTP, sin URL, parámetros,
excepciones o datos personales. Desactivar también los logs de acceso del proxy;
revisar sus permisos y retención. Con `DEBUG=False`, Django no presenta trazas a
visitantes.

## Preparación futura del VPS

Los siguientes son procedimientos para una etapa de despliegue posterior; **no
se ejecutaron aquí**. Instalar Python 3.12 con `venv`, compilador y cabeceras
`python3.12-dev`/`libpq-dev`, PostgreSQL 14 o superior y Nginx. Preparar un
usuario de sistema `csa` sin privilegios y una base/rol PostgreSQL exclusivos.
Crear la cuenta de base con `createuser --pwprompt` para no poner la contraseña
en el historial de shell; crear la base UTF-8 a su nombre. Restringir conexiones
de PostgreSQL a loopback o socket local. Instalar en un entorno virtual Linux:

```bash
python3.12 -m venv /srv/csa/venv
/srv/csa/venv/bin/python -m pip install -r /srv/csa/app/requirements-prod.txt
```

`requirements-prod.txt` añade Gunicorn y `psycopg[c]` al conjunto actual. La
extensión C usa las bibliotecas del sistema, por lo que requiere las cabeceras
indicadas. El WSGI existente es `config.wsgi:application`. Para la primera
puesta en marcha, con variables de servicio ya preparadas y una **base nueva**:

```bash
cd /srv/csa/app
/srv/csa/venv/bin/python manage.py check --deploy --settings=config.settings_production
/srv/csa/venv/bin/python manage.py migrate --plan --settings=config.settings_production
/srv/csa/venv/bin/python manage.py migrate --noinput --settings=config.settings_production
/srv/csa/venv/bin/python manage.py collectstatic --noinput --settings=config.settings_production
```

No ejecutar estos comandos sobre SQLite local. `collectstatic` reúne el CSS y
JavaScript propios, Bootstrap local, imágenes de `static/` y
`core/img/favicon-institucional.png`; nunca copia `media/`. Nginx solo lee
`CSA_STATIC_ROOT`. Dar a `csa` escritura en el almacén privado y restringirlo
para impedir la lectura por `www-data`.

Ejemplo de servicio `/etc/systemd/system/csa.service` para preparar más adelante:

```ini
[Unit]
Description=CSA Django
After=network.target postgresql.service

[Service]
User=csa
Group=csa
WorkingDirectory=/srv/csa/app
EnvironmentFile=/etc/csa/csa.env
ExecStart=/srv/csa/venv/bin/gunicorn --bind 127.0.0.1:8000 --workers 3 --access-logfile /dev/null --error-logfile - config.wsgi:application
Restart=on-failure
PrivateTmp=true
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

Ejemplo de bloques Nginx, sujeto a revisión de certificados y rutas reales:

```nginx
server {
    listen 80;
    server_name sistema.cosanta.edu.gt;
    access_log off;
    return 301 https://sistema.cosanta.edu.gt$request_uri;
}
server {
    listen 443 ssl;
    server_name sistema.cosanta.edu.gt;
    ssl_certificate /etc/letsencrypt/live/sistema.cosanta.edu.gt/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/sistema.cosanta.edu.gt/privkey.pem;
    access_log off;
    error_log /var/log/nginx/csa-error.log crit;
    client_max_body_size 8m;

    location /static/ {
        alias /srv/csa/staticfiles/;
    }
    location ^~ /media/ { return 404; }
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-Host "";
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_read_timeout 60s;
    }
}
```

Nginx **sobrescribe** el protocolo recibido del visitante en el bloque TLS;
no debe reenviar un `X-Forwarded-Proto` suministrado por el cliente. Verificar
certificado y redirección HTTP antes de subir HSTS de 300 a 86400 y luego a un
valor mayor. No activar `includeSubDomains` ni preload. El favicon es estático;
el logotipo institucional configurado sigue sirviéndose por su vista dedicada.
Las fotografías usan `estudiantes:foto`, con autorización en servidor y `no-store`;
no crear alias a `media/` ni copiar el directorio local al VPS.

## Inicialización institucional posterior

`migrate` crea el esquema y unos registros técnicos, **no** reproduce la
configuración aprobada de la base local ni las tarifas vigentes de 2027. Antes
de operar se deberá ejecutar y revisar, con autoridad institucional:

1. `configurar_roles --dry-run` y luego `configurar_roles`; crea grupos y permisos,
   sin crear ni asignar personas.
2. `configurar_oferta_2027 --dry-run` y luego la carga inicial; revisar sus 23
   ofertas. La carga inicial usa tarifas originales y no equivale a la matriz
   actualizada de CSA-AJ-02. Dirección deberá confirmar en la pantalla **Tarifas
   2027** la revisión versionada de los 23 importes de
   `docs/CSA-AJ-02-retiros-y-tarifas.md`; comprobar cada versión e importe.
3. Configurar la matriz física mediante `configurar_documentos_2027 --dry-run`
   y el procedimiento autorizado, con cuenta de Dirección y motivo cuando el
   comando lo exija. Validar el calendario académico y sus fechas límite.
4. Crear una cuenta técnica inicial de forma protegida y una cuenta ordinaria
   individual de Dirección mediante el procedimiento de personal. Completar el
   cambio de contraseña y asignar solo habilitaciones operativas necesarias.
   La cuenta técnica no reemplaza a Dirección como autoridad ordinaria.

No se ejecutó ninguna de estas acciones ni se cargaron estudiantes, pagos o
fotografías de desarrollo en producción.

## Respaldo, verificación y actualización

Antes de publicar, comprobar `check --deploy`, DNS, TLS, encabezados, login,
CSRF, permisos por rol, favicon, CSS/JS, imagen institucional y respuesta 404 de
`/media/` sin permisos. Probar lectura autorizada de una foto ficticia solo en
un entorno aislado. Confirmar que errores 500 no muestran trazas ni imprimen
datos privados en journald/Nginx. Probar la integridad de una copia de respaldo.

Respaldar PostgreSQL con `pg_dump --format=custom` y el directorio de medios
privados con permisos restrictivos, juntos bajo una misma ventana de consistencia.
Guardar copias cifradas fuera del VPS, con retención y comprobación de lectura.
La restauración se ensaya primero en un servidor aislado: detener escrituras,
restaurar `pg_restore` a una base vacía compatible, restituir medios, validar
permisos, integridad, migraciones y operaciones ficticias; después decidir la
ventana de recuperación real. Nunca restaurar encima de la base activa sin
respaldo y plan de indisponibilidad.

Para una actualización posterior: guardar el commit anterior, respaldar base y
medios, revisar SQL y compatibilidad de migraciones, instalar dependencias del
commit nuevo, ejecutar `check --deploy`, aplicar migraciones aprobadas,
`collectstatic`, reiniciar el servicio y hacer pruebas de humo. Si falla,
detener escrituras y volver al commit anterior solo cuando el esquema siga
siendo compatible; de lo contrario, restaurar el respaldo validado y medios de
la misma ventana. No automatizar todavía estas operaciones.

## Rutas preparadas y verificación de esta etapa

`config/settings.py` conserva desarrollo; `config/settings_production.py` y
`config/logging.py` aíslan seguridad y registros; `requirements-prod.txt` añade
el servidor y controlador; `deploy/production.env.example` enumera variables
sin secretos; `config/test_production.py` comprueba los rechazos de configuración.
`config/wsgi.py` no necesitó cambios.

El entorno Windows no tiene PostgreSQL, Nginx ni Gunicorn en ejecución. Por ello
no se afirma compatibilidad de las migraciones o concurrencia financiera en
PostgreSQL; deberán ensayarse en un servidor aislado antes de publicar. Las
migraciones existentes usan operaciones Django y `RunPython` con alias de
conexión; no se encontraron `RunSQL` ni sentencias SQLite en ellas. El
comportamiento de desarrollo, los modelos y las migraciones permanecen.

`manage.py check` aprobó; `makemigrations --check --dry-run` con SQLite en memoria
no detectó cambios. Las diez pruebas focalizadas de ajustes aprobaron. La única
suite integral final aprobó **442 pruebas en 137.702 s**: conserva las 440
anteriores y agrega dos. La suite y los medios utilizaron exclusivamente rutas
temporales; la huella de SQLite principal y `.env` quedó intacta.

`check --deploy` se ejecutó con los ajustes de producción temporales y la base
sustituida por SQLite en memoria para el chequeo. Mostró únicamente
`security.W005` (sin HSTS de subdominios) y `security.W021` (sin preload), ambos
deliberados. El binario Psycopg descargado a `tmp/` fue bloqueado por el control
de aplicaciones de Windows; **no** se comprobó una conexión PostgreSQL aquí.
El entorno virtual de desarrollo no se modificó. `collectstatic` en un directorio
temporal incluyó favicon, CSS, JavaScript y Bootstrap, sin `.env`, SQLite ni
`media/`. Una petición HTTPS a `/media/` devolvió 404 y una HTTP redirigió a
HTTPS. `git diff --check` aprobó. La etapa permanece sin commit ni push.

Fuentes de configuración: [lista de despliegue de Django 5.2](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/),
[base PostgreSQL de Django 5.2](https://docs.djangoproject.com/en/5.2/ref/databases/),
[instalación de Psycopg](https://www.psycopg.org/psycopg3/docs/basic/install.html)
y [despliegue de Gunicorn](https://gunicorn.org/deploy/).
