from __future__ import annotations

from datetime import datetime, timezone

from .errors import BackupConfigError

def _now() -> datetime:
    return datetime.now(timezone.utc)

def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

def _parse_iso(value: object, database: str, field: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise BackupConfigError(
            f"Backup schedule for '{database}' has invalid {field}: {value!r}"
        )
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as cause:
        raise BackupConfigError(
            f"Backup schedule for '{database}' has invalid {field}: {value!r}"
        ) from cause

def _shorten(text: str, limit: int = 4000) -> str:
    text = text.strip()
    return text if len(text) <= limit else "..." + text[-limit:]
