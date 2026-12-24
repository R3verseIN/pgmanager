from __future__ import annotations

import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .. import config
from .backup import errors as backup_errors
from .backup import schedules, storage

_CERT_WARNING_DAYS = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_certificate_expiry(path: Path) -> datetime:
    result = subprocess.run(
        ["openssl", "x509", "-enddate", "-noout", "-in", str(path)],
        capture_output=True,
        text=True,
        timeout=5,
        check=True,
    )
    line = result.stdout.strip()
    prefix = "notAfter="
    if not line.startswith(prefix):
        raise RuntimeError(f"Unexpected openssl output: {line!r}")
    expiry = datetime.strptime(line[len(prefix) :], "%b %d %H:%M:%S %Y %Z")
    return expiry.replace(tzinfo=timezone.utc)


def _certificate_health(now: datetime) -> dict[str, object]:
    path = config.CERT_PATH
    if not path.is_file():
        return {
            "status": "missing",
            "expires_at": None,
            "days_remaining": None,
            "error": f"Certificate not found at {path}",
        }
    try:
        expires = _read_certificate_expiry(path)
    except Exception as cause:
        return {
            "status": "error",
            "expires_at": None,
            "days_remaining": None,
            "error": str(cause),
        }

    remaining_seconds = (expires - now).total_seconds()
    days = math.floor(remaining_seconds / 86400)
    if remaining_seconds <= 0:
        status = "expired"
    elif days <= _CERT_WARNING_DAYS:
        status = "warning"
    else:
        status = "ok"
    return {
        "status": status,
        "expires_at": _iso(expires),
        "days_remaining": days,
        "error": None,
    }


def _schedules_health() -> dict[str, object]:
    try:
        entries = schedules.get_schedules()
    except backup_errors.BackupError as cause:
        return {"total": 0, "failed": [], "error": str(cause)}
    failed = [
        {
            "database": database,
            "last_attempt_at": entry["last_attempt_at"],
            "last_error": entry["last_error"],
        }
        for database, entry in sorted(entries.items())
        if entry["last_status"] == "failed"
    ]
    return {"total": len(entries), "failed": failed, "error": None}


def _storage_health() -> tuple[dict[str, object], dict[str, object]]:
    if not config.BACKUP_ENABLED:
        return (
            {"status": "disabled", "bucket": "", "error": None},
            {
                "status": "disabled",
                "backup_count": None,
                "total_size_bytes": None,
                "latest_backup_at": None,
                "error": None,
            },
        )
    try:
        summary = storage.storage_health()
    except backup_errors.BackupError as cause:
        error = str(cause)
        return (
            {
                "status": "error",
                "bucket": config.S3_BUCKET,
                "error": error,
            },
            {
                "status": "error",
                "backup_count": None,
                "total_size_bytes": None,
                "latest_backup_at": None,
                "error": error,
            },
        )
    return (
        {"status": "ok", "bucket": config.S3_BUCKET, "error": None},
        {
            "status": "ok",
            "backup_count": summary["backup_count"],
            "total_size_bytes": summary["total_size_bytes"],
            "latest_backup_at": summary["latest_backup_at"],
            "error": None,
        },
    )


def get_system_health() -> dict[str, object]:
    now = _now()
    s3, backups = _storage_health()
    return {
        "checked_at": _iso(now),
        "s3": s3,
        "backups": backups,
        "schedules": _schedules_health(),
        "certificate": _certificate_health(now),
    }
