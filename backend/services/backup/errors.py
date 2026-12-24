from __future__ import annotations

from dataclasses import dataclass


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True)
class BackupResult:
    key: str
    content_id: str
    deduplicated: bool


@dataclass(frozen=True)
class BackupKey:
    database: str
    content_id: str
    encrypted: bool


class BackupDisabledError(BackupError):
    pass


class BackupConfigError(BackupError):
    pass


class BackupValidationError(BackupError):
    pass


class BackupConflictError(BackupError):
    pass


class BackupNotFoundError(BackupError):
    pass
