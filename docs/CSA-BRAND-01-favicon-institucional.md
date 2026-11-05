# CSA-BRAND-01 — Favicon institucional

Se preparó `static/core/img/favicon-institucional.png` a partir del logotipo
institucional cargado. Se recortaron únicamente los márgenes transparentes y se
generó un PNG de 64 × 64 píxeles con transparencia. El archivo original y la
configuración de identidad no se modificaron.

`templates/base.html` incluye el recurso mediante `{% static %}` y
`rel="icon"`; todas las páginas que heredan esa plantilla reciben el icono.
El parámetro `?v=csa-brand-01` distingue esta versión de cachés anteriores.
Si el navegador aún muestra otro icono, recargar forzadamente la página o
probar en una ventana privada. Una sustitución futura del logotipo cargado no
actualiza automáticamente este recurso estático: deberá prepararse otra versión.

No se modificaron lógica de negocio, permisos, estilos ni plantillas derivadas.
Esta etapa queda sin despliegue para revisión.

Verificación: `manage.py check` aprobó y `findstatic` localizó el PNG. Chrome
temporal comprobó la carga HTTP en login y dashboard: respuesta 200 `image/png`,
decodificación de 64 × 64 píxeles e imagen visible al reducirla a 16 × 16. El
perfil y servidor de prueba quedaron cerrados; SQLite principal y `.env`
conservaron sus huellas. `git diff --check` aprobó. La evidencia temporal está
excluida de Git en `tmp/csabrand01/`.
