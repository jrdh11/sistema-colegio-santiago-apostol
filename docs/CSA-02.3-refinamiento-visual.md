# CSA-02.3 — Refinamiento visual e identidad institucional

Fecha: 13 de octubre de 2026, America/Guatemala.

Resultado: login y dashboard rediseñados con la paleta propuesta, menos texto y
componentes visuales compartidos. Las 84 pruebas siguen aprobadas y se completó
la revisión visual en los cuatro anchos solicitados. Pendiente de revisión del usuario.

## 1. Problemas visuales identificados

El login distribuía la atención entre un panel de bienvenida, el formulario,
varios mensajes informativos y un pie de página. El marcador del logotipo y la
repetición del nombre del colegio añadían ruido visual.

El dashboard repetía la identidad, el ciclo escolar y textos sobre módulos
futuros. Las tarjetas incluían descripciones, colores diferentes y una tarjeta
destacada aunque todos los módulos estaban deshabilitados. El nombre del usuario
se ocultaba en pantallas pequeñas.

Se revisaron las plantillas reales, los componentes compartidos, el CSS y el
JavaScript existentes antes de modificarlos.

## 2. Textos y elementos eliminados

- Login: panel de bienvenida, lemas, subtítulos, año escolar, ayuda permanente,
  aviso de acceso exclusivo, pie de página y marcador visible del logotipo.
- Dashboard: bienvenida extensa, aviso general de módulos futuros, descripciones
  de tarjetas, contador de módulos, etiquetas redundantes del menú, avatar,
  indicador de sesión activa, identidad repetida en la cabecera y pie de página.
- Estilos: degradados, tratamientos de color distintos por módulo, adornos y
  reglas que correspondían a los componentes retirados.

Se conservaron los mensajes contextuales, los errores de formulario y los estados
de disponibilidad. Inscripciones sigue mostrando «En desarrollo — Inscripciones
2027» y los otros siete módulos «Próximamente».

## 3. Paleta y componentes centralizados

Los tokens se definen en `:root` de `static/core/css/csa.css`.

| Token | Valor | Aplicación |
| --- | --- | --- |
| `--csa-midnight` | `#101E3B` | Fondo del login, menú lateral, texto e iconos. |
| `--csa-yellow` | `#F8D447` | Botón de acceso, foco sobre azul y acentos pequeños. |
| `--csa-white` | `#FFFFFF` | Contenido, campos y tarjetas. |
| `--csa-muted` | `#667085` | Texto secundario y placeholders. |
| `--csa-border` | `#E2E6ED` | Bordes decorativos discretos. |
| `--csa-control-border` | `#7D889A` | Límites visibles de los campos. |
| `--csa-surface-muted` | `#F5F6F8` | Superficies secundarias e iconos de módulos. |

También se centralizaron tipografía del sistema, espaciados, radios, altura de
controles, ancho del menú, colores de error y estados de botones. Las variables
nativas `--bs-btn-*` mantienen la paleta al pasar el cursor y mantener pulsado el
botón, incluso ante las reglas de Bootstrap.

No se utiliza texto amarillo sobre blanco. El contraste mínimo medido de textos
visibles fue 4.97:1; blanco sobre azul alcanza aproximadamente 16.52:1 y azul sobre
amarillo 11.41:1. Los campos tienen un borde con contraste aproximado de 3.58:1.

## 4. Archivos modificados y creados

| Archivo | Acción | Cambio |
| --- | --- | --- |
| `templates/base.html` | Modificado | Color institucional del navegador. |
| `templates/includes/brand.html` | Modificado | Marca tipográfica compartida, sin logotipo inventado ni recuadro pendiente. |
| `templates/usuarios/login.html` | Modificado | Formulario centrado y eliminación de contenido redundante. |
| `templates/dashboard_base.html` | Modificado | Menú y cabecera simplificados; nombre visible en móvil. |
| `templates/core/dashboard.html` | Modificado | Ocho tarjetas uniformes y ciclo escolar visible una sola vez. |
| `static/core/css/csa.css` | Modificado | Tokens, componentes, estados accesibles y adaptación responsiva. |
| `docs/CSA-02.3-refinamiento-visual.md` | Creado | Este reporte. |

`includes/icon.html`, `includes/messages.html` y `static/core/js/csa.js` fueron
revisados y se conservaron. Bootstrap 5.3.8 local y sus archivos permanecen iguales.
No se añadieron dependencias ni frameworks.

## 5. Login

La pantalla presenta el nombre del colegio y el formulario sobre azul medianoche,
con distribución centrada, campos blancos y un botón amarillo con texto azul.
La marca tipográfica puede acompañarse del logotipo oficial cuando esté disponible.

Se mantienen Usuario, Contraseña, mostrar/ocultar contraseña y errores únicamente
cuando corresponden. Los campos conservan sus etiquetas y atributos nativos,
autocompletado y asociaciones accesibles con los errores. El enlace para saltar
al contenido, el foco visible y la preferencia de movimiento reducido siguen presentes.

## 6. Dashboard

El menú lateral utiliza azul medianoche y un acento amarillo para Inicio. La
cabecera muestra el nombre del usuario y Cerrar sesión; en móvil, los controles
de menú y salida tienen nombres accesibles y el nombre permanece visible.

El contenido muestra Módulos y Ciclo escolar 2027. Las ocho tarjetas utilizan
fondo blanco, borde discreto e iconos uniformes. Las tarjetas inactivas conservan
su estado, carecen de enlaces y no presentan efectos hover que sugieran acciones.
Los elementos de menú correspondientes también siguen siendo inactivos.

## 7. Resultados de pruebas

Comandos ejecutados con el entorno del proyecto:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```

- `check`: ningún problema detectado.
- `makemigrations --check --dry-run`: ningún cambio detectado.
- `test`: 84 pruebas aprobadas en 9.885 segundos.
- `git diff --check`: sin errores de espacios.

Se conservó la suite existente, que comprueba autenticación, CSRF, redirecciones,
logout POST, rutas privadas, usuarios inactivos, Admin, roles y permisos. No fue
necesario añadir pruebas Python para estos cambios de presentación.

## 8. Verificación visual y responsiva

Se ejecutó Chrome headless con un perfil temporal aislado. Se renderizaron las
plantillas reales y los archivos estáticos locales con un usuario ficticio sin
guardar; el proceso de renderizado bloqueó consultas SQL. Los mensajes de ensayo
se generaron únicamente para comprobar su presentación.

| Ancho real | Login | Dashboard | Menú |
| --- | --- | --- | --- |
| 1440 px | Centrado, campos legibles. | Cuatro columnas de tarjetas. | Lateral permanente. |
| 768 px | Centrado, sin recortes. | Dos columnas. | Apertura y cierre verificados. |
| 390 px | Ajuste al ancho disponible. | Una columna; nombre visible. | Apertura y cierre verificados. |
| 320 px | Marca y errores ajustados. | Una columna; controles accesibles. | Apertura y cierre verificados. |

El pase final incluyó 29 escenarios y 13 verificaciones de interacción. No se
detectaron desbordamientos horizontales, fallos de contraste de texto, controles
visibles inferiores a 44 × 44 px ni errores JavaScript. Se comprobaron teclado,
foco visible, Escape, retorno del foco al cerrar el menú, mostrar/ocultar contraseña,
nombres largos, errores de campos y credenciales, y botón normal, hover y presionado.

También se revisó la redistribución equivalente a zoom del 200 % y texto ampliado
al 200 % en 320 px. Durante la revisión se corrigió el crecimiento excesivo de
espacios y botones: los límites del espaciado móvil mantienen legibles el nombre
y las palabras de las tarjetas con texto ampliado.

Las capturas y métricas quedan localmente en `tmp/csa023-visual/`, excluido de Git.
El script auxiliar de revisión queda en `tmp/csa023-qa/visual_qa.py`, también excluido.
Se inspeccionaron visualmente las capturas de ambas pantallas y sus estados.
El navegador y el servidor temporal quedaron cerrados.

La única petición 404 del servidor de revisión fue la solicitud automática de
`/favicon.ico`; todavía no existe un favicon institucional. CSS, JavaScript e
iconos cargaron correctamente. La revisión de navegador comprobó presentación
e interacción; la autenticación y autorización se comprobaron con la suite Django.

## 9. Conservación de autenticación, permisos y datos

Las rutas `/`, `/login/`, `/dashboard/`, `/logout/` y `/admin/` se mantienen.
Login conserva CSRF, autenticación nativa y redirección segura. Logout conserva
POST con CSRF. El dashboard continúa exigiendo usuario autenticado y activo.
Las comprobaciones de permisos permanecen en el servidor y los ocho módulos
continúan deshabilitados.

Se compararon las huellas SHA-256 de 47 archivos protegidos antes y después,
incluidos backend, configuración, modelo, migraciones, permisos, `.env`,
dependencias, JavaScript e iconos. Todos permanecen idénticos.

SQLite conserva su huella, tamaño y fecha de modificación:

- Migraciones aplicadas: 19.
- Usuarios reales: 1; superusuario activo con acceso a Admin: 1.
- Grupos institucionales: 4, sin cambios.
- Integridad SQLite: `ok`; claves foráneas sin infracciones.

La comprobación de SQLite utilizó una conexión de solo lectura. La conservación
byte por byte incluye la cuenta, contraseña, grupos y permisos existentes. No se
solicitaron credenciales reales ni se guardaron usuarios de ensayo en esa base.

## 10. Estado de Git y pendientes

- Rama: `main`.
- Commits locales: 2; último commit `84d62b7`, correspondiente a CSA-02.1.
- Índice sin cambios preparados; sin remotos ni push.
- CSA-02.2 conserva sus cambios previos; CSA-02.3 queda disponible para revisión.
- `.env`, SQLite, `.venv`, `media/` y archivos temporales siguen excluidos.
- Plantillas, CSS, migraciones, `.env.example` y este reporte son versionables.
- La revisión de candidatos no encontró la clave secreta local ni claves privadas.

Git informa la conversión prevista de LF a CRLF según la configuración existente
de Windows. No se modificó esa configuración.

Pendientes: revisión del usuario, confirmación de la paleta con el manual oficial
y entrega del logotipo y favicon institucionales. Los módulos y las interfaces de
delegación mantienen el alcance pendiente descrito en CSA-02.2.

Para revisar localmente:

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Abrir `http://127.0.0.1:8000/login/`, utilizar la cuenta existente y comprobar el
dashboard, el menú móvil y Cerrar sesión. Detener el servidor con `Ctrl+C`.
La siguiente etapa queda pendiente de revisión.
