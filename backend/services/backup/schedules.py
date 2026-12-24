from __future__ import annotations

import json
import os
import threading
from datetime import datetime

from ... import config
from .errors import (
    BackupConfigError,
    BackupDisabledError,
    BackupValidationError,
)
from .util import _iso, _parse_iso, _shorten

_config_lock = threading.Lock()

def require_enabled() -> None:
    if not config.BACKUP_ENABLED:
        raise BackupDisabledError(
            "Backups are disabled: S3 is not configured in .env"
        )

def _validate_database_name(database: str) -> None:
    if not config.NAME_RE.match(database or ""):
        raise BackupValidationError(f"Invalid database name: {database!r}")
    if database in config.PROTECTED_DATABASES:
        raise BackupValidationError(
            f"Database '{database}' is protected and cannot be backed up or restored"
        )

def _require_encryption_key() -> bytes:
    key = config.BACKUP_ENCRYPTION_KEY
    if key is None:
        raise BackupValidationError(
            "Encrypted backup operation requires BACKUP_ENCRYPTION_KEY, "
            "which is not set"
        )
    return key

def _validate_entry(database: str, raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise BackupConfigError(f"Backup schedule for '{database}' is not an object")
    entry: dict[str, object] = {}
    for field in ("interval_minutes", "keep"):
        value = raw.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise BackupConfigError(
                f"Backup schedule for '{database}' has invalid {field}: {value!r}"
            )
        entry[field] = value
    if "encrypt" not in raw or not isinstance(raw["encrypt"], bool):
        raise BackupConfigError(
            f"Backup schedule for '{database}' has invalid encrypt: "
            f"{raw.get('encrypt')!r}"
        )
    entry["encrypt"] = raw["encrypt"]
    for field in ("last_run_at", "last_attempt_at"):
        parsed = _parse_iso(raw.get(field), database, field)
        entry[field] = _iso(parsed) if parsed is not None else None
    for field in ("last_status", "last_error"):
        value = raw.get(field)
        if value is not None and not isinstance(value, str):
            raise BackupConfigError(
                f"Backup schedule for '{database}' has invalid {field}: {value!r}"
            )
        entry[field] = value
    return entry

def _read_schedules_locked() -> dict[str, dict[str, object]]:
    path = config.BACKUP_SCHEDULES_PATH
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as cause:
        raise BackupConfigError(
            f"Cannot read backup schedule config at {path}: {cause}"
        ) from cause
    if not isinstance(raw, dict):
        raise BackupConfigError(f"Backup schedule config at {path} is not a JSON object")
    return {name: _validate_entry(name, entry) for name, entry in raw.items()}

def _save_schedules_locked(schedules: dict[str, dict[str, object]]) -> None:
    path = config.BACKUP_SCHEDULES_PATH
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(schedules, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, path)
    except OSError as cause:
        raise BackupConfigError(
            f"Cannot write backup schedule config at {path}: {cause}"
        ) from cause

def get_schedules() -> dict[str, dict[str, object]]:
    with _config_lock:
        return _read_schedules_locked()

def save_schedule(
    database: str, interval_minutes: int, keep: int, encrypt: bool
) -> dict[str, object]:
    _validate_database_name(database)
    for field, value in (("interval_minutes", interval_minutes), ("keep", keep)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise BackupValidationError(f"Invalid {field}: {value!r}")
    if not isinstance(encrypt, bool):
        raise BackupValidationError(f"Invalid encrypt: {encrypt!r}")
    if encrypt and config.BACKUP_ENCRYPTION_KEY is None:
        raise BackupValidationError(
            "Cannot enable backup encryption: BACKUP_ENCRYPTION_KEY is not set"
        )
    with _config_lock:
        schedules = _read_schedules_locked()
        previous = schedules.get(database, {})
        entry: dict[str, object] = {
            "interval_minutes": interval_minutes,
            "keep": keep,
            "encrypt": encrypt,
            "last_run_at": previous.get("last_run_at"),
            "last_attempt_at": previous.get("last_attempt_at"),
            "last_status": previous.get("last_status"),
            "last_error": previous.get("last_error"),
        }
        schedules[database] = entry
        _save_schedules_locked(schedules)
        return dict(entry)

def delete_schedule(database: str) -> bool:
    _validate_database_name(database)
    with _config_lock:
        schedules = _read_schedules_locked()
        if database not in schedules:
            return False
        del schedules[database]
        _save_schedules_locked(schedules)
        return True

def _record_attempt(
    database: str, *, succeeded: bool, error: str | None, when: datetime
) -> None:
    with _config_lock:
        schedules = _read_schedules_locked()
        entry = schedules.get(database)
        if entry is None:
            return
        entry["last_attempt_at"] = _iso(when)
        entry["last_status"] = "success" if succeeded else "failed"
        entry["last_error"] = None if succeeded else _shorten(error or "Unknown error")
        if succeeded:
            entry["last_run_at"] = _iso(when)
        _save_schedules_locked(schedules)
