# CSA-REV-05D.1 — Intentos de inicio de sesión

Se usa `django-axes==9.0.0` con su manejador de base de datos. Los intentos
quedan compartidos por los trabajadores de Gunicorn mediante PostgreSQL, sin
caché local ni servicio adicional. El límite predeterminado es cinco fallos
por combinación de usuario e IP en quince minutos. Una autenticación correcta
reinicia el contador de esa combinación. El bloqueo vence automáticamente y
los intentos durante el bloqueo no prolongan el plazo.

`CSA_LOGIN_FAILURE_LIMIT` y `CSA_LOGIN_LOCKOUT_MINUTES` permiten ajustar los
valores antes de iniciar Django. Se conserva el mensaje de error genérico
para usuarios existentes e inexistentes; el bloqueo devuelve HTTP 429 con un
mensaje genérico. El mecanismo también cubre el login administrativo porque
ambas rutas utilizan el backend de autenticación de Django.

El registro de seguridad guarda usuario, IP, fecha y resultado del intento.
Las contraseñas se enmascaran en los datos de la solicitud; tampoco se guarda
el token CSRF en claro. No se modifican cuentas ni contraseñas existentes.

## Requisito de proxy

La IP de `X-Forwarded-For` se acepta solo si el par inmediato de Gunicorn es
`127.0.0.1` o `::1`, el encabezado tiene una sola IP válida y Caddy lo ha
sobrescrito. Para conexiones directas o encabezados ambiguos se usa
`REMOTE_ADDR`. Antes de activar la protección en el servidor se debe verificar
que Gunicorn escuche solo en loopback, que Caddy sea el único proxy hacia él y
que no se haya personalizado el reenvío para confiar en cabeceras del cliente.
Si hay otro proxy anterior, la cadena de IP se tratará como ambigua y se
utilizará loopback hasta definir explícitamente la cadena de confianza.

## Instalación pendiente en el entorno de ejecución

Instalar las dependencias fijadas con `python -m pip install -r requirements.txt`
y aplicar las migraciones **propias de Axes** con `python manage.py migrate axes`
en la base de datos autorizada, antes de iniciar la aplicación con estos
ajustes. Axes crea tablas de intentos, expiraciones y eventos de acceso. La
aplicación necesita permiso de lectura y escritura en esas tablas; iniciar los
trabajadores antes de migrarlas puede impedir el login. Se debe ensayar primero
con una base aislada y verificar `python manage.py check`. Este trabajo no
ejecutó migraciones institucionales ni accedió al VPS.
