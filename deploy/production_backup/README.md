# Respaldo diario de CSA producción (propuesta; no instalado)

Fuente local: `deploy/production_backup/`. Instalación futura: script en
`/usr/local/libexec/csa-prod/backup_daily.py`, unidades en `/etc/systemd/system/`.
El servicio se ejecuta como `root` para que la aplicación `csa-prod` no pueda
modificar los respaldos. Lee la contraseña de PostgreSQL del `prod.env`
existente mediante `EnvironmentFile`; ninguna contraseña reside en el script.

Cada ejecución crea una carpeta completa en
`/var/backups/csa-prod/auto-daily-v1/` con `postgres.dump`, `media.tar.gz`,
`manifest.json` y `SHA256SUMS`. Los archivos permanecen privados de `root`.
Solo después de verificar ambos archivos, la carpeta se publica con un nombre
fechado en UTC. La rotación conserva las 14 copias completas más recientes
**dentro de `auto-daily-v1`**. No examina ni elimina los respaldos históricos
que estén fuera de ese directorio. Una ejecución fallida deja su carpeta
`.pending-*` para inspección manual; no cuenta como copia completa.

El temporizador se programa a las 02:30 de `America/Guatemala`. `Persistent=true`
recupera una ejecución perdida cuando el temporizador vuelve a estar activo.
El manifiesto y las sumas SHA-256 permiten integrar después una copia externa;
este paquete no contiene destino, credenciales ni proceso de transferencia.

## Instalación posterior, por el administrador `root`

Primero, transferir los cuatro archivos de esta carpeta por un canal aprobado
a `/home/csaadmin/csa-prod-backup-staging/` en el VPS. Revisar su contenido
antes de instalar. Luego, en una sesión **root**, ejecutar exactamente:

```bash
set -euo pipefail
src=/home/csaadmin/csa-prod-backup-staging
absent() { test ! -e "$1" && test ! -L "$1"; }
test -f "$src/backup_daily.py"
test -f "$src/csa-prod-backup.service"
test -f "$src/csa-prod-backup.timer"
test "$(stat -c '%a' /home/csa-prod/.config/csa/prod.env)" = '600'
case "$(stat -c '%U' /home/csa-prod/.config/csa/prod.env)" in
    root|csa-prod) ;;
    *) echo 'Propietario de prod.env inesperado'; exit 1 ;;
esac
test -d /home/csa-prod/media
absent /usr/local/libexec/csa-prod/backup_daily.py
absent /etc/systemd/system/csa-prod-backup.service
absent /etc/systemd/system/csa-prod-backup.timer

test ! -L /var/backups/csa-prod
if [ ! -e /var/backups/csa-prod ]; then
    install -d -o root -g root -m 0700 /var/backups/csa-prod
fi
test "$(stat -c '%a %U' /var/backups/csa-prod)" = '700 root'
absent /var/backups/csa-prod/auto-daily-v1
install -d -o root -g root -m 0700 /var/backups/csa-prod/auto-daily-v1

test ! -L /usr/local/libexec/csa-prod
if [ ! -e /usr/local/libexec/csa-prod ]; then
    install -d -o root -g root -m 0755 /usr/local/libexec/csa-prod
fi
test "$(stat -c '%a %U' /usr/local/libexec/csa-prod)" = '755 root'
install -o root -g root -m 0750 "$src/backup_daily.py" /usr/local/libexec/csa-prod/backup_daily.py
install -o root -g root -m 0644 "$src/csa-prod-backup.service" /etc/systemd/system/csa-prod-backup.service
install -o root -g root -m 0644 "$src/csa-prod-backup.timer" /etc/systemd/system/csa-prod-backup.timer

systemd-analyze verify /etc/systemd/system/csa-prod-backup.service /etc/systemd/system/csa-prod-backup.timer
systemd-analyze calendar '*-*-* 02:30:00 America/Guatemala'
systemctl daemon-reload
```

## Prueba manual posterior, todavía sin activar el temporizador

Estos comandos generan una primera copia real de producción. Ejecutarlos
únicamente cuando el administrador haya aprobado la instalación:

```bash
set -euo pipefail
systemctl start csa-prod-backup.service
test "$(systemctl show -p Result --value csa-prod-backup.service)" = success
journalctl -u csa-prod-backup.service -n 20 --no-pager

base=/var/backups/csa-prod/auto-daily-v1
latest=$(find "$base" -mindepth 1 -maxdepth 1 -type d -name '20*T*Z-*' -printf '%f\n' | sort | tail -1)
test -n "$latest"
test -s "$base/$latest/postgres.dump"
test -s "$base/$latest/media.tar.gz"
pg_restore --list "$base/$latest/postgres.dump" >/dev/null
gzip -t "$base/$latest/media.tar.gz"
tar -tzf "$base/$latest/media.tar.gz" >/dev/null
(cd "$base/$latest" && sha256sum --check SHA256SUMS)
```

Si la prueba aprueba y se autoriza la programación, activar únicamente el
temporizador:

```bash
systemctl enable --now csa-prod-backup.timer
systemctl list-timers --all csa-prod-backup.timer
```

`pg_restore --list` comprueba la lectura del índice del respaldo, pero no
sustituye un ensayo de restauración en una base desechable. PostgreSQL y
multimedia se copian secuencialmente: no forman una instantánea conjunta.
Conviene realizar periódicamente un ensayo aislado de restauración y añadir
posteriormente almacenamiento externo con credenciales propias.
