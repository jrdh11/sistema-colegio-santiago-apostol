#!/usr/bin/env python3
"""Respaldo diario de csa_prod y multimedia; instalación reservada a root."""

import fcntl
import hashlib
import json
import os
import pwd
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


BACKUP_ROOT = Path("/var/backups/csa-prod")
MANAGED_ROOT = BACKUP_ROOT / "auto-daily-v1"
MEDIA_ROOT = Path("/home/csa-prod/media")
KEEP_COPIES = 14
BACKUP_NAME = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{8}")
MARKER = ".csa-prod-backup-v1"


def report(status, stage):
    # No incluir excepciones, rutas privadas, variables de entorno ni contraseñas.
    print(f"csa-prod-backup status={status} stage={stage}", flush=True)


def require_private_root(path):
    metadata = path.lstat()
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != 0
        or stat.S_IMODE(metadata.st_mode) != 0o700
        or path.resolve() != path
    ):
        raise ValueError("directorio de respaldo no privado")


def verify_environment():
    expected = {
        "CSA_DB_NAME": "csa_prod",
        "CSA_DB_USER": "csa_app",
        "CSA_DB_HOST": "127.0.0.1",
        "CSA_DB_PORT": "5432",
        "CSA_PRIVATE_MEDIA_ROOT": str(MEDIA_ROOT),
    }
    if os.geteuid() != 0 or any(os.environ.get(key) != value for key, value in expected.items()):
        raise ValueError("identidad o configuración inesperada")
    if not os.environ.get("CSA_DB_PASSWORD"):
        raise ValueError("credencial de producción ausente")
    require_private_root(BACKUP_ROOT)
    require_private_root(MANAGED_ROOT)
    media = MEDIA_ROOT.lstat()
    if (
        not stat.S_ISDIR(media.st_mode)
        or media.st_uid != pwd.getpwnam("csa-prod").pw_uid
        or stat.S_IMODE(media.st_mode) & 0o077
        or MEDIA_ROOT.resolve() != MEDIA_ROOT
    ):
        raise ValueError("multimedia privada no disponible")


def run_checked(command, *, env=None):
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def prune_completed():
    completed = []
    for entry in os.scandir(MANAGED_ROOT):
        if not BACKUP_NAME.fullmatch(entry.name) or not entry.is_dir(follow_symlinks=False):
            continue
        marker = Path(entry.path) / MARKER
        if marker.is_file() and not marker.is_symlink() and marker.read_text(encoding="ascii") == "v1\n":
            completed.append(Path(entry.path))
    completed.sort(key=lambda path: path.name)
    for path in completed[:-KEEP_COPIES]:
        shutil.rmtree(path)


def main():
    stage = "configuration"
    try:
        verify_environment()
        lock_fd = os.open(MANAGED_ROOT / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            report("skipped", "already-running")
            return 75

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        pending = Path(tempfile.mkdtemp(prefix=f".pending-{timestamp}-", dir=MANAGED_ROOT))
        database = pending / "postgres.dump"
        media = pending / "media.tar.gz"

        stage = "database"
        pg_env = {key: os.environ[key] for key in ("PATH", "LANG") if key in os.environ}
        pg_env.update({
            "PGPASSWORD": os.environ["CSA_DB_PASSWORD"],
            "PGPASSFILE": "/dev/null",
            "PGCONNECT_TIMEOUT": "15",
            "PGOPTIONS": "-c default_transaction_read_only=on",
        })
        run_checked([
            "/usr/bin/pg_dump", "-Fc", "--no-password", "-h", "127.0.0.1", "-p", "5432",
            "-U", "csa_app", "-f", str(database), "csa_prod",
        ], env=pg_env)
        if database.stat().st_size == 0:
            raise ValueError("respaldo de base vacío")
        run_checked(["/usr/bin/pg_restore", "--list", str(database)])

        stage = "media"
        run_checked(["/usr/bin/tar", "-czf", str(media), "-C", "/home/csa-prod", "media"])
        if media.stat().st_size == 0:
            raise ValueError("respaldo multimedia vacío")
        run_checked(["/usr/bin/gzip", "-t", str(media)])
        run_checked(["/usr/bin/tar", "-tzf", str(media)])

        stage = "manifest"
        manifest = {
            "format": "csa-prod-backup-v1",
            "created_utc": timestamp,
            "database": "csa_prod",
            "files": {database.name: checksum(database), media.name: checksum(media)},
        }
        (pending / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (pending / "SHA256SUMS").write_text(
            "".join(f"{details['sha256']}  {name}\n" for name, details in manifest["files"].items()),
            encoding="ascii",
        )
        (pending / MARKER).write_text("v1\n", encoding="ascii")
        final = MANAGED_ROOT / f"{timestamp}-{secrets.token_hex(4)}"
        if final.exists():
            raise ValueError("nombre de respaldo repetido")
        pending.rename(final)

        stage = "retention"
        prune_completed()
        report("ok", "complete")
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        # Una copia incompleta queda separada con prefijo .pending para revisión manual.
        report("error", stage)
        return 1


if __name__ == "__main__":
    sys.exit(main())
