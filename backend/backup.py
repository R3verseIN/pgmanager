"""S3 backups, schedules, and restores.

Backup schedules live in the pgconfig volume (see config.CONFIG_DIR), one
JSON file shared by future features. Backup objects themselves live only in
S3 under keys ``<database>/<database>-<timestamp>.dump``; restoring and
listing never look at local files or at which databases currently exist, so
a backup can be restored after its database was deleted.

No failure here is silent: operations raise BackupError, scheduled failures
are logged and recorded on the schedule entry, and nothing falls back to
local storage or invented settings.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from psycopg2 import sql

from . import config, db

logger = logging.getLogger(__name__)

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
SCHEDULER_INTERVAL_SECONDS = 60


class BackupError(RuntimeError):
    """A backup, restore, or schedule operation failed."""


class BackupDisabledError(BackupError):
    """Backups are disabled because S3 is not configured."""


class BackupConflictError(BackupError):
    """A backup or restore is already running for this database."""


class BackupConfigError(BackupError):
    """The schedule config in the pgconfig volume cannot be used."""


class BackupNotFoundError(BackupError):
    """The requested backup object does not exist in S3."""


_config_lock = threading.Lock()
_locks_guard = threading.Lock()
_operation_locks: dict[str, threading.Lock] = {}
_scheduler_stop = threading.Event()
_scheduler_thread: threading.Thread | None = None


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


def require_enabled() -> None:
    if not config.BACKUP_ENABLED:
        raise BackupDisabledError(
            "Backups are disabled: S3 is not configured in .env"
        )


def _validate_database_name(database: str) -> None:
    if not NAME_RE.match(database or ""):
        raise BackupError(f"Invalid database name: {database!r}")
    if database in config.PROTECTED_DATABASES:
        raise BackupError(f"Database '{database}' is protected and cannot be backed up or restored")


# ---------------------------------------------------------------------------
# Schedule config (pgconfig volume)
# ---------------------------------------------------------------------------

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


def save_schedule(database: str, interval_minutes: int, keep: int) -> dict[str, object]:
    _validate_database_name(database)
    for field, value in (("interval_minutes", interval_minutes), ("keep", keep)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise BackupError(f"Invalid {field}: {value!r}")
    with _config_lock:
        schedules = _read_schedules_locked()
        previous = schedules.get(database, {})
        entry: dict[str, object] = {
            "interval_minutes": interval_minutes,
            "keep": keep,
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


# ---------------------------------------------------------------------------
# S3 and pg_dump / pg_restore plumbing
# ---------------------------------------------------------------------------

def _s3_client():
    require_enabled()
    kwargs: dict[str, object] = {}
    if config.S3_ENDPOINT_URL:
        # S3-compatible stores (MinIO, R2, ...) are reached by path style;
        # plain AWS S3 keeps boto3's virtual-host style.
        kwargs["config"] = Config(s3={"addressing_style": "path"})
    return boto3.client(
        "s3",
        endpoint_url=config.S3_ENDPOINT_URL or None,
        region_name=config.S3_REGION,
        aws_access_key_id=config.S3_ACCESS_KEY_ID,
        aws_secret_access_key=config.S3_SECRET_ACCESS_KEY,
        **kwargs,
    )


def _pg_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PGPASSWORD"] = config.SECRET_PATH.read_text().strip()
    return env


def _pg_base_args() -> list[str]:
    return [
        "--host",
        config.PGHOST,
        "--port",
        str(config.PGPORT),
        "--username",
        config.PGUSER,
    ]


def _operation_lock(database: str) -> threading.Lock:
    with _locks_guard:
        return _operation_locks.setdefault(database, threading.Lock())


def _list_objects(client, prefix: str | None = None) -> list[dict]:
    kwargs: dict[str, object] = {"Bucket": config.S3_BUCKET}
    if prefix is not None:
        kwargs["Prefix"] = prefix
    paginator = client.get_paginator("list_objects_v2")
    contents: list[dict] = []
    for page in paginator.paginate(**kwargs):
        contents.extend(page.get("Contents", []))
    return contents


def _upload_dump(database: str, key: str) -> None:
    client = _s3_client()
    with tempfile.TemporaryFile() as stderr_file:
        try:
            proc = subprocess.Popen(
                ["pg_dump", *_pg_base_args(), "-Fc", f"--dbname={database}"],
                stdout=subprocess.PIPE,
                stderr=stderr_file,
                env=_pg_env(),
            )
        except OSError as cause:
            raise BackupError(f"Cannot start pg_dump for '{database}': {cause}") from cause
        assert proc.stdout is not None
        try:
            client.upload_fileobj(proc.stdout, config.S3_BUCKET, key)
        except Exception as cause:
            proc.kill()
            proc.wait()
            stderr_file.seek(0)
            detail = stderr_file.read().decode(errors="replace").strip()
            message = f"S3 upload failed for backup of '{database}': {cause}"
            if detail:
                message += f"; pg_dump said: {_shorten(detail)}"
            raise BackupError(message) from cause
        return_code = proc.wait()
        if return_code != 0:
            stderr_file.seek(0)
            detail = stderr_file.read().decode(errors="replace").strip()
            raise BackupError(
                f"pg_dump failed for '{database}' (exit {return_code}): {_shorten(detail)}"
            )


def _prune_old_backups(database: str, keep: int) -> None:
    client = _s3_client()
    contents = _list_objects(client, prefix=f"{database}/")
    keys = sorted(
        (obj["Key"] for obj in contents if obj["Key"].endswith(".dump")),
        reverse=True,
    )
    stale = keys[keep:]
    for start in range(0, len(stale), 1000):
        batch = stale[start : start + 1000]
        response = client.delete_objects(
            Bucket=config.S3_BUCKET,
            Delete={
                "Objects": [{"Key": key} for key in batch],
                "Quiet": True,
            },
        )
        errors = response.get("Errors", [])
        if errors:
            first = errors[0]
            raise BackupError(
                f"Deleting old backup {first.get('Key')} failed: "
                f"{first.get('Code')}: {first.get('Message')}"
            )


def _run_pg_restore(database: str, path: Path) -> None:
    with tempfile.TemporaryFile() as stderr_file:
        proc = subprocess.run(
            [
                "pg_restore",
                *_pg_base_args(),
                "--no-owner",
                "--no-privileges",
                "--exit-on-error",
                f"--dbname={database}",
                str(path),
            ],
            stdout=subprocess.PIPE,
            stderr=stderr_file,
            env=_pg_env(),
        )
        if proc.returncode != 0:
            stderr_file.seek(0)
            detail = stderr_file.read().decode(errors="replace").strip()
            raise BackupError(
                f"pg_restore failed for '{database}' (exit {proc.returncode}); "
                "the database was recreated and may be empty or partially restored"
                + (f": {_shorten(detail)}" if detail else "")
            )


def _regrant_managed_users(database: str) -> None:
    users = db.run(
        "SELECT username FROM managed_users WHERE database_name = %s", (database,)
    )
    for (username,) in users:
        role = sql.Identifier(username)
        db.run(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(database), role
            )
        )
        db.run(
            sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(role),
            dbname=database,
        )
        db.run(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}"
            ).format(role),
            dbname=database,
        )
        db.run(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
            ).format(role),
            dbname=database,
        )
        # Restored objects are owned by the superuser (--no-owner), so managed
        # users also need sequence privileges or identity/serial inserts fail.
        db.run(
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                role
            ),
            dbname=database,
        )
        db.run(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                "GRANT USAGE, SELECT ON SEQUENCES TO {}"
            ).format(role),
            dbname=database,
        )


# ---------------------------------------------------------------------------
# Public operations
# ---------------------------------------------------------------------------

def run_backup(database: str) -> str:
    require_enabled()
    _validate_database_name(database)
    lock = _operation_lock(database)
    if not lock.acquire(blocking=False):
        raise BackupConflictError(
            f"A backup or restore is already running for database '{database}'"
        )
    try:
        with _config_lock:
            entry = _read_schedules_locked().get(database)
        if entry is None:
            raise BackupError(
                f"No backup schedule configured for database '{database}'"
            )
        started = _now()
        key = (
            f"{database}/{database}-"
            f"{started.strftime('%Y%m%dT%H%M%S%fZ')}.dump"
        )
        try:
            _upload_dump(database, key)
        except BackupError as cause:
            _record_attempt(database, succeeded=False, error=str(cause), when=_now())
            logger.error("Backup failed for %s: %s", database, cause)
            raise
        except Exception as cause:
            error = BackupError(f"Backup failed for '{database}': {cause}")
            _record_attempt(database, succeeded=False, error=str(error), when=_now())
            logger.error("Backup failed for %s: %s", database, error)
            raise error from cause

        completed = _now()
        try:
            _prune_old_backups(database, int(entry["keep"]))
        except Exception as cause:
            message = (
                f"Backup uploaded to s3://{config.S3_BUCKET}/{key}, but removing "
                f"old backups of '{database}' failed: {cause}"
            )
            _record_attempt(database, succeeded=False, error=message, when=completed)
            logger.error(message)
            raise BackupError(message) from cause

        _record_attempt(database, succeeded=True, error=None, when=completed)
        logger.info("Backup uploaded to s3://%s/%s", config.S3_BUCKET, key)
        return key
    finally:
        lock.release()


def list_backups() -> list[dict[str, object]]:
    """Group every backup in S3 by database, straight from the bucket."""
    require_enabled()
    try:
        contents = _list_objects(_s3_client())
    except Exception as cause:
        raise BackupError(f"Listing backups in S3 failed: {cause}") from cause
    groups: dict[str, list[dict[str, object]]] = {}
    for obj in contents:
        key = obj.get("Key", "")
        database, separator, filename = key.partition("/")
        if not separator or not NAME_RE.match(database) or not key.endswith(".dump"):
            continue
        created = obj.get("LastModified")
        groups.setdefault(database, []).append(
            {
                "key": key,
                "filename": filename.rsplit("/", 1)[-1],
                "size_bytes": int(obj.get("Size", 0)),
                "created_at": _iso(created) if isinstance(created, datetime) else str(created or ""),
            }
        )
    return [
        {
            "database": database,
            "backups": sorted(
                groups[database], key=lambda item: item["key"], reverse=True
            ),
        }
        for database in sorted(groups)
    ]


def restore_backup(database: str, key: str) -> str:
    require_enabled()
    _validate_database_name(database)
    if (
        not key.startswith(f"{database}/")
        or not key.endswith(".dump")
        or ".." in Path(key).parts
        or Path(key).name in ("", ".dump")
    ):
        raise BackupError(f"Invalid backup key for database '{database}': {key!r}")
    lock = _operation_lock(database)
    if not lock.acquire(blocking=False):
        raise BackupConflictError(
            f"A backup or restore is already running for database '{database}'"
        )
    tmp_path: Path | None = None
    try:
        # Download before touching the target database, so an S3 failure
        # leaves any existing database untouched.
        client = _s3_client()
        try:
            tmp = tempfile.NamedTemporaryFile(
                prefix="pgmanager-restore-", suffix=".dump", delete=False
            )
        except OSError as cause:
            raise BackupError(f"Cannot create restore temp file: {cause}") from cause
        tmp_path = Path(tmp.name)
        try:
            with tmp:
                client.download_fileobj(config.S3_BUCKET, key, tmp)
        except ClientError as cause:
            code = cause.response.get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404"):
                raise BackupNotFoundError(f"Backup not found in S3: {key}") from cause
            raise BackupError(
                f"Downloading backup {key} from S3 failed: {cause}"
            ) from cause
        except Exception as cause:
            raise BackupError(
                f"Downloading backup {key} from S3 failed: {cause}"
            ) from cause
        if tmp_path.stat().st_size == 0:
            raise BackupError(f"Downloaded backup is empty: {key}")

        try:
            exists = db.run(
                "SELECT 1 FROM pg_database WHERE datname = %s AND datistemplate = false",
                (database,),
            )
            if exists:
                db.run(
                    """
                    SELECT pg_terminate_backend(pid) FROM pg_stat_activity
                    WHERE datname = %s AND pid <> pg_backend_pid()
                    """,
                    (database,),
                )
                db.run(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))
            db.run(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            _run_pg_restore(database, tmp_path)
            _regrant_managed_users(database)
        except BackupError:
            raise
        except Exception as cause:
            raise BackupError(
                f"Restore of {key} into '{database}' failed: {cause}"
            ) from cause

        logger.info("Restored s3://%s/%s into database %s", config.S3_BUCKET, key, database)
        return key
    except BackupError as cause:
        logger.error("Restore failed: %s", cause)
        raise
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        lock.release()


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

def _is_due(database: str, entry: dict[str, object], now: datetime) -> bool:
    basis_raw = entry.get("last_attempt_at") or entry.get("last_run_at")
    if basis_raw is None:
        return True
    basis = _parse_iso(basis_raw, database, "last_attempt_at")
    if basis is None:
        return True
    return now >= basis + timedelta(minutes=int(entry["interval_minutes"]))


def _run_due_backups() -> None:
    try:
        schedules = get_schedules()
    except BackupConfigError as cause:
        logger.error("Backup scheduler cannot read schedules: %s", cause)
        return
    now = _now()
    for database in sorted(schedules):
        if not _is_due(database, schedules[database], now):
            continue
        logger.info("Scheduled backup starting for %s", database)
        try:
            run_backup(database)
        except Exception:
            logger.exception("Scheduled backup failed for %s", database)


def _scheduler_loop() -> None:
    while not _scheduler_stop.wait(SCHEDULER_INTERVAL_SECONDS):
        try:
            _run_due_backups()
        except Exception:
            logger.exception("Backup scheduler loop failed")


def start_scheduler() -> threading.Thread | None:
    global _scheduler_thread
    if not config.BACKUP_ENABLED:
        logger.info("Backups disabled (S3 not configured); backup scheduler not started")
        return None
    if _scheduler_thread is not None and _scheduler_thread.is_alive():
        return _scheduler_thread
    _scheduler_stop.clear()
    _scheduler_thread = threading.Thread(
        target=_scheduler_loop, name="pgmanager-backup-scheduler", daemon=True
    )
    _scheduler_thread.start()
    logger.info("Backup scheduler started")
    return _scheduler_thread


def stop_scheduler() -> None:
    global _scheduler_thread
    _scheduler_stop.set()
    if _scheduler_thread is not None and _scheduler_thread.is_alive():
        _scheduler_thread.join(timeout=5)
    _scheduler_thread = None
