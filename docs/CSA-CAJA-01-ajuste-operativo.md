# CSA-CAJA-01 — Entrega y habilitación operativa de cajeros

Fecha: 18 de octubre de 2026, America/Guatemala.

La reserva de las nuevas entregas pasa de quince a cinco minutos por defecto.
Se conserva el mecanismo existente de habilitaciones auditadas y separadas para
inscripción y mensualidades. Solo se aclaran sus dos etiquetas; no se crean otra
caja, pantallas, permisos o servicios financieros.

## 1. Versionado de reportes

Se verificaron `main`, HEAD inicial `be1acaa` y exactamente dieciocho archivos
pendientes correspondientes a CSA-REP-01. Se revisaron diferencias, exclusiones,
candidatos versionables y secretos; `git diff --check` aprobó. Las seis pruebas
focalizadas de reportes aprobaron en 5.545 segundos.

Commit local autorizado:

```text
388139405402f1201cc8b7635a9a1097c549aa05
CSA-REP-01: reportes administrativos de inscripciones
```

Se comprobó que contiene únicamente esos dieciocho archivos y deja limpio el
árbol antes de iniciar este ajuste. No se incluyen base de datos, secretos,
fotografías, logotipo cargado, respaldos o evidencia de QA. No hubo push.

## 2. Duración, vencimiento y conservación

`_minutos_reserva` conserva su validación de entero entre 1 y 60 y cambia solamente
el valor alternativo de `getattr(settings, "CSA_CAJA_ENTREGA_MINUTOS", 5)`.
La consulta inicial no encontró ajuste Django explícito ni la variable homónima
en el entorno o en `.env`: el valor efectivo de nuevas entregas es cinco minutos.
No se modifica `.env` ni se incorpora un nuevo lector de variables de entorno.
Una personalización debe exponerse como ajuste Django, igual que antes.

Cada entrega conserva su `vence_en` calculado al crearla. El cambio no acorta
retroactivamente entregas anteriores. El aviso existente en estado de caja y detalle
presenta la hora local de vencimiento; la prueba comprueba un corte a las 10:00
con vencimiento visible a las 10:05.

La reserva sigue bloqueando nuevas operaciones hasta completar ambas confirmaciones,
cancelarse con motivo o caducar. Al alcanzar la hora exacta deja de estar vigente;
la siguiente operación de escritura materializa su transición auditada a CADUCADA.
No se añade una tarea en segundo plano ni se realizan escrituras durante GET.
Caducar no cambia al custodio, confirma recepción o crea entradas o salidas.

## 3. Procedimiento para Dirección

1. Entrar en Administración de usuarios y crear una cuenta con rol Secretaría.
2. Entregar sus credenciales temporales a la persona titular y abrir **Ver cuenta**.
3. Revisar **Puede cobrar inscripciones** y **Puede cobrar mensualidades**.
4. Confirmar y habilitar únicamente el tipo autorizado, ambos o ninguno.
5. Para cambios posteriores, volver al detalle y usar Guardar autorización o
   Revocar caja en la operación correspondiente, con confirmación.

La creación no concede permisos de caja. El cambio inicial de contraseña debe
completarse antes de operar. Cada decisión conserva autoridad, fecha y evidencia
inmutable; repetir la misma habilitación no duplica registros. Revocar un tipo
conserva el otro y su permiso compartido de consulta. Al retirar ambos se retiran
los permisos correspondientes, sin cambiar el grupo Secretaría.

Las autorizaciones de anulaciones siguen separadas: habilitar cobros no concede
aprobaciones, permisos administrativos globales, `is_staff` o `is_superuser`.
Dirección no obtiene cobro ni facultad automática de entregar o recibir.
Se mantienen POST, CSRF y validaciones del servicio contra la cuenta actual.

## 4. Custodia compartida y pruebas

Se verifican dos cuentas individuales distintas, habilitadas y activas, con
confirmaciones desde sus propias sesiones. La revocación impide nuevas operaciones
aunque el objeto anterior tuviera permisos en caché o la sesión siga abierta.
Una entrega no cambia fondos, movimientos, inscripción o jornada.

Un cajero distinto del custodio puede cobrar cuando está habilitado y no hay
reserva pendiente. La cancelación permite continuar conservando la custodia anterior.
Una cuenta habilitada únicamente para mensualidades puede intervenir en custodia,
sin recibir por ello permiso para cobrar inscripción. Se mantiene una sola Caja
General y la cadena histórica de responsables.

Se añadieron exactamente tres pruebas agrupadas, reutilizando preparaciones de
custodia y registro anteriores: duración predeterminada, configuración y caducidad;
creación y habilitación/revocación por POST de ambos tipos; rechazo tras revocación,
sesiones independientes y caja compartida. Las diecinueve focalizadas de operación,
custodia y administración de personal aprobaron en **19.167 segundos**.

- Suite integral: **338 pruebas aprobadas en 83.268 segundos**, conservando las
  335 anteriores y agregando tres; una sola ejecución integral al finalizar.
- `check`: ningún problema detectado.
- Comprobación de modelos: ningún cambio pendiente.
- Plan de migraciones: ninguna operación pendiente.

Se conservan las 36 migraciones; no se crean ni ejecutan migraciones sobre la base
principal. Los 335 métodos de pruebas anteriores se mantienen sin modificaciones.

## 5. Datos, Git y alcance

No se crearon usuarios reales, habilitaciones, controles, entregas, cobros o jornadas
en la SQLite principal. Los datos ficticios y pruebas de cobro se limitaron a la
base aislada. No se modifica la configuración del logotipo, expedientes, tarifas,
saldos o reglas financieras. No fue necesario respaldar para migraciones porque
no se realizan escrituras ni cambios de esquema en la base principal.

Los cambios de producción son una línea del servicio de custodia y las dos
etiquetas de la plantilla de detalle de personal. Se añaden las tres pruebas y
esta documentación, con instrucciones en README. El resto de implementación y
formularios de habilitación se reutiliza sin alteraciones.

Git queda en `main`, HEAD `3881394`. CSA-CAJA-01 permanece sin commit ni archivos
preparados; no se ejecuta push. Se conservan exclusiones de SQLite, `.env`, medios,
respaldos y evidencia privada en `tmp/csacaja01/`.

La auditoría final verificó la huella completa de SQLite y la igualdad por fila
y esquema de sus **49 tablas**, incluidas sesiones, permisos y secuencias.
Integridad `ok`, cero infracciones de claves foráneas. `.env` y logotipo oficial
conservan sus huellas. Los **344 archivos previos fuera del alcance** permanecen
intactos. Se revisaron 349 candidatos sin secretos o archivos privados;
`git diff --check` aprobó, con los avisos habituales de conversión LF/CRLF.
El índice queda vacío y el ajuste comprende únicamente cinco archivos.

Pendiente operativo: Dirección decide y habilita las cuentas reales mediante el
procedimiento existente. No se inicializa custodia ni se abre o cierra la jornada
real. CSA-07 sigue pospuesta. Se detiene el trabajo para revisión.
