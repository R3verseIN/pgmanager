from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from psycopg2 import sql

from . import accounts, config, db, jobs, pgbouncer, workspace

logger = logging.getLogger(__name__)

SCHEDULER_INTERVAL_SECONDS = 60
BACKUP_SUFFIX = ".sql.gz"
BACKUP_RESTRICT_KEY = "pgmanager"
_HASH_CHUNK_SIZE = 1024 * 1024
_BACKUP_FILENAME_RE = re.compile(
    r"^(?P<database>[A-Za-z_][A-Za-z0-9_-]*)-"
    r"(?P<timestamp>\d{8}T\d{12}Z)-"
    r"(?P<sha256>[0-9a-f]{64})\.sql\.gz$"
)


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True)
class BackupResult:
    key: str
    sha256: str
    deduplicated: bool


class BackupDisabledError(BackupError):
    pass


class BackupConfigError(BackupError):
    pass


class BackupNotFoundError(BackupError):
    pass


_config_lock = threading.Lock()
_scheduler_stop = threading.Event()
_scheduler_thread: threading.Thread | None = None

_resources_lock = threading.Lock()
_active_processes: set[subprocess.Popen] = set()
_active_bodies: set[object] = set()
_cancel_event = threading.Event()


def prepare_workspace() -> None:
    _workspace().prepare()


def _workspace() -> workspace.TempWorkspace:
    legacy_root = Path(tempfile.gettempdir())
    return workspace.TempWorkspace(config.BACKUP_TEMP_DIR, legacy_root)


def _check_cancelled() -> None:
    if _cancel_event.is_set():
        raise BackupError("Operation cancelled: server is shutting down")


def _register_process(proc: subprocess.Popen) -> None:
    with _resources_lock:
        if _cancel_event.is_set():
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise BackupError("Operation cancelled: server is shutting down")
        _active_processes.add(proc)


def _unregister_process(proc: subprocess.Popen) -> None:
    with _resources_lock:
        _active_processes.discard(proc)


def _register_body(body: object) -> None:
    with _resources_lock:
        if _cancel_event.is_set():
            close = getattr(body, "close", None)
            if callable(close):
                close()
            raise BackupError("Operation cancelled: server is shutting down")
        _active_bodies.add(body)


def _unregister_body(body: object) -> None:
    with _resources_lock:
        _active_bodies.discard(body)


def cancel_active_operations() -> None:
    _cancel_event.set()
    with _resources_lock:
        processes = list(_active_processes)
        bodies = list(_active_bodies)
    for proc in processes:
        if proc.poll() is None:
            proc.kill()
    for body in bodies:
        close = getattr(body, "close", None)
        if callable(close):
            try:
                close()
            except Exception as cause:
                logger.error("Closing S3 response stream during shutdown failed: %s", cause)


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
    if not config.NAME_RE.match(database or ""):
        raise BackupError(f"Invalid database name: {database!r}")
    if database in config.PROTECTED_DATABASES:
        raise BackupError(
            f"Database '{database}' is protected and cannot be backed up or restored"
        )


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


def _s3_client():
    require_enabled()
    kwargs: dict[str, object] = {}
    if config.S3_ENDPOINT_URL:
        # Custom endpoints need path-style addressing.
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


def _list_objects(client, prefix: str | None = None) -> list[dict]:
    kwargs: dict[str, object] = {"Bucket": config.S3_BUCKET}
    if prefix is not None:
        kwargs["Prefix"] = prefix
    paginator = client.get_paginator("list_objects_v2")
    contents: list[dict] = []
    for page in paginator.paginate(**kwargs):
        contents.extend(page.get("Contents", []))
    return contents


def _parse_backup_filename(filename: str) -> tuple[str, str] | None:
    match = _BACKUP_FILENAME_RE.fullmatch(filename)
    if match is None:
        return None
    return match.group("database"), match.group("sha256")


def _backup_key_parts(key: str) -> tuple[str, str] | None:
    database, separator, filename = key.partition("/")
    if not separator or not config.NAME_RE.match(database):
        return None
    parsed = _parse_backup_filename(filename)
    if parsed is None or parsed[0] != database:
        return None
    return parsed


def validate_backup_key(database: str, key: str) -> str:
    _validate_database_name(database)
    prefix = f"{database}/"
    if not isinstance(key, str) or not key.startswith(prefix):
        raise BackupError(f"Invalid backup key for database '{database}': {key!r}")
    filename = key[len(prefix) :]
    if "/" in filename or "\\" in filename:
        raise BackupError(f"Invalid backup key for database '{database}': {key!r}")
    parsed = _parse_backup_filename(filename)
    if parsed is None or parsed[0] != database:
        raise BackupError(f"Invalid backup key for database '{database}': {key!r}")
    return parsed[1]


def _dump_to_file(
    database: str,
    output_file,
    progress: jobs.ProgressSink,
) -> str:
    _check_cancelled()
    with tempfile.TemporaryFile() as stderr_file:
        try:
            proc = subprocess.Popen(
                [
                    "pg_dump",
                    *_pg_base_args(),
                    "--format=plain",
                    "--no-owner",
                    "--no-privileges",
                    f"--restrict-key={BACKUP_RESTRICT_KEY}",
                    f"--dbname={database}",
                ],
                stdout=subprocess.PIPE,
                stderr=stderr_file,
                env=_pg_env(),
            )
        except OSError as cause:
            raise BackupError(f"Cannot start pg_dump for '{database}': {cause}") from cause
        assert proc.stdout is not None
        try:
            _register_process(proc)
        except BaseException:
            proc.stdout.close()
            raise
        hasher = hashlib.sha256()
        size = 0
        try:
            with gzip.GzipFile(fileobj=output_file, mode="wb", mtime=0) as compressed:
                while True:
                    _check_cancelled()
                    chunk = proc.stdout.read(_HASH_CHUNK_SIZE)
                    if not chunk:
                        break
                    hasher.update(chunk)
                    size += len(chunk)
                    compressed.write(chunk)
                    progress.update(
                        "dumping", processed_bytes=size, total_bytes=None
                    )
            return_code = proc.wait()
        except BaseException:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise
        finally:
            proc.stdout.close()
            _unregister_process(proc)

        if return_code != 0:
            if _cancel_event.is_set():
                raise BackupError("Operation cancelled: server is shutting down")
            stderr_file.seek(0)
            detail = stderr_file.read().decode(errors="replace").strip()
            raise BackupError(
                f"pg_dump failed for '{database}' (exit {return_code}): "
                f"{_shorten(detail)}"
            )
        if size == 0:
            raise BackupError(f"pg_dump produced an empty dump for '{database}'")
        return hasher.hexdigest()


def _upload_backup(
    database: str,
    key: str,
    path: Path,
    progress: jobs.ProgressSink,
) -> None:
    client = _s3_client()
    try:
        file_size = path.stat().st_size
    except OSError as cause:
        raise BackupError(
            f"Cannot inspect backup file for '{database}': {cause}"
        ) from cause
    progress.update("uploading", processed_bytes=0, total_bytes=file_size)
    callback_lock = threading.Lock()
    transferred = 0

    def on_progress(bytes_amount: int) -> None:
        nonlocal transferred
        with callback_lock:
            transferred = min(file_size, transferred + int(bytes_amount))
            current = transferred
        progress.update(
            "uploading", processed_bytes=current, total_bytes=file_size
        )

    try:
        with path.open("rb") as fileobj:
            client.upload_fileobj(
                fileobj,
                config.S3_BUCKET,
                key,
                ExtraArgs={"ContentType": "application/gzip"},
                Callback=on_progress,
            )
    except Exception as cause:
        raise BackupError(
            f"S3 upload failed for backup of '{database}': {cause}"
        ) from cause
    progress.update("uploading", processed_bytes=file_size, total_bytes=file_size)


def _latest_backup(database: str) -> dict[str, object] | None:
    try:
        contents = _list_objects(_s3_client(), prefix=f"{database}/")
    except Exception as cause:
        raise BackupError(
            f"Listing backups for '{database}' in S3 failed: {cause}"
        ) from cause
    backups = _group_backups(contents).get(database, [])
    return backups[0] if backups else None


def _prune_old_backups(database: str, keep: int) -> None:
    client = _s3_client()
    contents = _list_objects(client, prefix=f"{database}/")
    keys = sorted(
        (
            obj["Key"]
            for obj in contents
            if _backup_key_parts(obj.get("Key", "")) is not None
        ),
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


def _run_sql_restore(
    database: str,
    path: Path,
    progress: jobs.ProgressSink,
) -> None:
    try:
        total_bytes = path.stat().st_size
    except OSError as cause:
        raise BackupError(
            f"Cannot inspect restore file for '{database}': {cause}"
        ) from cause
    with tempfile.TemporaryFile() as stderr_file:
        try:
            proc = subprocess.Popen(
                [
                    "psql",
                    *_pg_base_args(),
                    "--no-psqlrc",
                    "--quiet",
                    "--set=ON_ERROR_STOP=1",
                    f"--dbname={database}",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=stderr_file,
                env=_pg_env(),
            )
        except OSError as cause:
            raise BackupError(f"Cannot start psql for '{database}': {cause}") from cause
        assert proc.stdin is not None
        try:
            _register_process(proc)
        except BaseException:
            proc.stdin.close()
            raise
        sent = 0
        try:
            progress.update("restoring", processed_bytes=0, total_bytes=total_bytes)
            try:
                with path.open("rb") as sql_file:
                    while True:
                        _check_cancelled()
                        chunk = sql_file.read(_HASH_CHUNK_SIZE)
                        if not chunk:
                            break
                        try:
                            proc.stdin.write(chunk)
                            proc.stdin.flush()
                        except BrokenPipeError:
                            break
                        sent += len(chunk)
                        progress.update(
                            "restoring",
                            processed_bytes=sent,
                            total_bytes=total_bytes,
                        )
            finally:
                try:
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
            progress.update(
                "finalizing", processed_bytes=sent, total_bytes=total_bytes
            )
            return_code = proc.wait()
        except BaseException:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise
        finally:
            _unregister_process(proc)

        if _cancel_event.is_set():
            raise BackupError("Operation cancelled: server is shutting down")
        if return_code != 0:
            stderr_file.seek(0)
            detail = stderr_file.read().decode(errors="replace").strip()
            raise BackupError(
                f"psql restore failed for '{database}' (exit {return_code}); "
                "the database was recreated and may be empty or partially restored"
                + (f": {_shorten(detail)}" if detail else "")
            )
        if sent != total_bytes:
            raise BackupError(
                f"psql exited after consuming {sent} of {total_bytes} bytes for "
                f"'{database}'; the database may be empty or partially restored"
            )


def _record_backup_failure(database: str, error: BackupError) -> None:
    _record_attempt(database, succeeded=False, error=str(error), when=_now())
    logger.error("Backup failed for %s: %s", database, error)


def run_backup(database: str, progress: jobs.ProgressSink) -> BackupResult:
    require_enabled()
    _validate_database_name(database)
    with _config_lock:
        entry = _read_schedules_locked().get(database)
    if entry is None:
        raise BackupError(
            f"No backup schedule configured for database '{database}'"
        )
    started = _now()
    try:
        with _workspace().artifact("backup", BACKUP_SUFFIX) as (tmp_path, tmp_file):
            progress.update("dumping", processed_bytes=0, total_bytes=None)
            sha256 = _dump_to_file(database, tmp_file, progress)
            tmp_file.close()
            _check_cancelled()

            progress.update("comparing", processed_bytes=0, total_bytes=None)
            latest = _latest_backup(database)
            if latest is not None and latest["sha256"] == sha256:
                completed = _now()
                _record_attempt(
                    database, succeeded=True, error=None, when=completed
                )
                existing_key = str(latest["key"])
                logger.info(
                    "Backup for %s unchanged; skipped upload (matches s3://%s/%s)",
                    database,
                    config.S3_BUCKET,
                    existing_key,
                )
                return BackupResult(
                    key=existing_key, sha256=sha256, deduplicated=True
                )

            key = (
                f"{database}/{database}-"
                f"{started.strftime('%Y%m%dT%H%M%S%fZ')}-{sha256}{BACKUP_SUFFIX}"
            )
            _check_cancelled()
            try:
                file_size = tmp_path.stat().st_size
            except OSError as cause:
                raise BackupError(
                    f"Cannot inspect backup file for '{database}': {cause}"
                ) from cause
            progress.update("uploading", processed_bytes=0, total_bytes=file_size)
            _upload_backup(database, key, tmp_path, progress)
            _check_cancelled()

            progress.update("pruning", processed_bytes=0, total_bytes=None)
            try:
                _prune_old_backups(database, int(entry["keep"]))
            except Exception as cause:
                raise BackupError(
                    f"Backup uploaded to s3://{config.S3_BUCKET}/{key}, but removing "
                    f"old backups of '{database}' failed: {cause}"
                ) from cause

            completed = _now()
            _record_attempt(database, succeeded=True, error=None, when=completed)
            logger.info("Backup uploaded to s3://%s/%s", config.S3_BUCKET, key)
            return BackupResult(key=key, sha256=sha256, deduplicated=False)
    except BackupError as cause:
        _record_backup_failure(database, cause)
        raise
    except Exception as cause:
        error = BackupError(f"Backup failed for '{database}': {cause}")
        _record_backup_failure(database, error)
        raise error from cause


def _group_backups(contents: list[dict]) -> dict[str, list[dict[str, object]]]:
    groups: dict[str, list[dict[str, object]]] = {}
    for obj in contents:
        key = obj.get("Key", "")
        parts = _backup_key_parts(key)
        if parts is None:
            logger.warning("Ignoring unexpected object in backup bucket: %s", key)
            continue
        database, sha256 = parts
        filename = key.partition("/")[2]
        created = obj.get("LastModified")
        groups.setdefault(database, []).append(
            {
                "key": key,
                "filename": filename,
                "sha256": sha256,
                "size_bytes": int(obj.get("Size", 0)),
                "created_at": _iso(created) if isinstance(created, datetime) else str(created or ""),
            }
        )
    for backups in groups.values():
        backups.sort(key=lambda item: str(item["key"]), reverse=True)
    return groups


def list_backup_databases() -> list[dict[str, object]]:
    require_enabled()
    try:
        contents = _list_objects(_s3_client())
    except Exception as cause:
        raise BackupError(f"Listing backups in S3 failed: {cause}") from cause
    groups = _group_backups(contents)
    summaries: list[dict[str, object]] = []
    for database in sorted(groups):
        backups = groups[database]
        summaries.append(
            {
                "database": database,
                "backup_count": len(backups),
                "latest_backup_at": backups[0]["created_at"],
                "total_size_bytes": sum(int(item["size_bytes"]) for item in backups),
            }
        )
    return summaries


def list_database_backups(database: str) -> dict[str, object]:
    require_enabled()
    _validate_database_name(database)
    try:
        contents = _list_objects(_s3_client(), prefix=f"{database}/")
    except Exception as cause:
        raise BackupError(f"Listing backups in S3 failed: {cause}") from cause
    backups = _group_backups(contents).get(database, [])
    if not backups:
        raise BackupNotFoundError(f"No backups found for database '{database}'")
    return {"database": database, "backups": backups}


class _CountingReader:
    def __init__(
        self,
        raw,
        progress: jobs.ProgressSink,
        total_bytes: int | None,
    ) -> None:
        self._raw = raw
        self._progress = progress
        self._total_bytes = total_bytes
        self.count = 0

    def read(self, size: int = -1) -> bytes:
        chunk = self._raw.read(size)
        if chunk:
            self.count += len(chunk)
            self._progress.update(
                "downloading",
                processed_bytes=self.count,
                total_bytes=self._total_bytes,
            )
        return chunk


def _download_and_verify_backup(
    key: str,
    expected_sha256: str,
    output_file,
    progress: jobs.ProgressSink,
) -> None:
    client = _s3_client()
    try:
        response = client.get_object(Bucket=config.S3_BUCKET, Key=key)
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
    body = response.get("Body")
    if body is None:
        raise BackupError(f"Downloading backup {key} from S3 failed: empty response")
    content_length = response.get("ContentLength")
    if content_length is not None and not isinstance(content_length, int):
        raise BackupError(
            f"Downloading backup {key} from S3 failed: invalid ContentLength "
            f"{content_length!r}"
        )
    total_bytes = content_length if isinstance(content_length, int) else None
    _register_body(body)
    try:
        reader = _CountingReader(body, progress, total_bytes)
        hasher = hashlib.sha256()
        size = 0
        progress.update("downloading", processed_bytes=0, total_bytes=total_bytes)
        try:
            with gzip.GzipFile(fileobj=reader, mode="rb") as decompressed:
                while True:
                    _check_cancelled()
                    try:
                        chunk = decompressed.read(_HASH_CHUNK_SIZE)
                    except (OSError, EOFError, zlib.error) as cause:
                        if _cancel_event.is_set():
                            raise BackupError(
                                "Operation cancelled: server is shutting down"
                            ) from cause
                        raise BackupError(
                            f"Downloaded backup is not a valid gzip archive: {key}: "
                            f"{cause}"
                        ) from cause
                    except Exception as cause:
                        if _cancel_event.is_set():
                            raise BackupError(
                                "Operation cancelled: server is shutting down"
                            ) from cause
                        raise BackupError(
                            f"Reading backup {key} from S3 failed: {cause}"
                        ) from cause
                    if not chunk:
                        break
                    hasher.update(chunk)
                    size += len(chunk)
                    try:
                        output_file.write(chunk)
                    except OSError as cause:
                        raise BackupError(
                            f"Cannot write restore temp file: {cause}"
                        ) from cause
            try:
                output_file.flush()
            except OSError as cause:
                raise BackupError(
                    f"Cannot write restore temp file: {cause}"
                ) from cause
        finally:
            progress.update(
                "verifying",
                processed_bytes=reader.count,
                total_bytes=total_bytes,
            )
        if size == 0:
            raise BackupError(f"Downloaded backup is empty: {key}")
        actual_sha256 = hasher.hexdigest()
        if actual_sha256 != expected_sha256:
            raise BackupError(
                f"Backup integrity check failed for '{key}': expected sha256 "
                f"{expected_sha256}, got {actual_sha256}"
            )
    finally:
        _unregister_body(body)
        try:
            body.close()
        except Exception as cause:
            raise BackupError(
                f"Closing S3 response body for {key} failed: {cause}"
            ) from cause


def restore_backup(database: str, key: str, progress: jobs.ProgressSink) -> str:
    require_enabled()
    expected_sha256 = validate_backup_key(database, key)
    try:
        with _workspace().artifact("restore", ".sql") as (tmp_path, tmp_file):
            _download_and_verify_backup(
                key, expected_sha256, tmp_file, progress
            )
            try:
                tmp_file.close()
            except OSError as cause:
                raise BackupError(
                    f"Cannot close restore temp file: {cause}"
                ) from cause
            _check_cancelled()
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
                _run_sql_restore(database, tmp_path, progress)
                accounts.regrant_after_restore(database)
                try:
                    pgbouncer.sync()
                except Exception as cause:
                    raise BackupError(
                        f"Restore of {key} into '{database}' completed, but "
                        f"PgBouncer sync failed: {cause}"
                    ) from cause
            except BackupError:
                raise
            except Exception as cause:
                raise BackupError(
                    f"Restore of {key} into '{database}' failed: {cause}"
                ) from cause

            logger.info(
                "Restored s3://%s/%s into database %s",
                config.S3_BUCKET,
                key,
                database,
            )
            return key
    except BackupError as cause:
        logger.error("Restore failed: %s", cause)
        raise
    except Exception as cause:
        error = BackupError(
            f"Restore of {key} into '{database}' failed: {cause}"
        )
        logger.error("Restore failed: %s", error)
        raise error from cause


def start_backup(database: str) -> dict[str, object]:
    def execute(progress: jobs.ProgressSink) -> dict[str, object]:
        result = run_backup(database, progress)
        return {
            "key": result.key,
            "sha256": result.sha256,
            "deduplicated": result.deduplicated,
        }

    return jobs.manager.submit("backup", database, execute)


def start_restore(database: str, key: str) -> dict[str, object]:
    def execute(progress: jobs.ProgressSink) -> dict[str, object]:
        restored_key = restore_backup(database, key, progress)
        return {"key": restored_key}

    return jobs.manager.submit("restore", database, execute)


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
            start_backup(database)
        except jobs.JobConflictError:
            logger.info(
                "Scheduled backup skipped for %s: another operation is active",
                database,
            )
        except Exception as cause:
            error = (
                cause
                if isinstance(cause, BackupError)
                else BackupError(
                    f"Cannot start scheduled backup for '{database}': {cause}"
                )
            )
            logger.exception(
                "Scheduled backup could not be started for %s", database
            )
            try:
                _record_backup_failure(database, error)
            except Exception:
                logger.exception(
                    "Could not record scheduled backup start failure for %s",
                    database,
                )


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
