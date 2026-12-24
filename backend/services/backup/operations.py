from __future__ import annotations

import logging

from ... import config
from .. import jobs
from .errors import BackupError, BackupResult
from .postgres import _dump_to_file
from .runtime import _check_cancelled, _workspace
from .schedules import (
    _config_lock,
    _read_schedules_locked,
    _record_attempt,
    _require_encryption_key,
    _validate_database_name,
    require_enabled,
)
from .storage import (
    BACKUP_SUFFIX,
    ENCRYPTED_BACKUP_SUFFIX,
    _latest_backup,
    _prune_old_backups,
    _upload_backup,
)
from .util import _now

logger = logging.getLogger(__name__)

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
        encrypted = bool(entry["encrypt"])
        key = _require_encryption_key() if encrypted else None
        suffix = ENCRYPTED_BACKUP_SUFFIX if encrypted else BACKUP_SUFFIX
        with _workspace().artifact("backup", suffix) as (tmp_path, tmp_file):
            progress.update("dumping", processed_bytes=0, total_bytes=None)
            content_id = _dump_to_file(
                database,
                tmp_file,
                progress,
                encrypted=encrypted,
                key=key,
            )
            tmp_file.close()
            _check_cancelled()

            progress.update("comparing", processed_bytes=0, total_bytes=None)
            latest = _latest_backup(database)
            if (
                latest is not None
                and latest["content_id"] == content_id
                and latest["encrypted"] == encrypted
            ):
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
                    key=existing_key,
                    content_id=content_id,
                    deduplicated=True,
                )

            key = (
                f"{database}/{database}-"
                f"{started.strftime('%Y%m%dT%H%M%S%fZ')}-{content_id}{suffix}"
            )
            _check_cancelled()
            try:
                file_size = tmp_path.stat().st_size
            except OSError as cause:
                raise BackupError(
                    f"Cannot inspect backup file for '{database}': {cause}"
                ) from cause
            progress.update("uploading", processed_bytes=0, total_bytes=file_size)
            _upload_backup(
                database, key, tmp_path, progress, encrypted=encrypted
            )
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
            return BackupResult(
                key=key, content_id=content_id, deduplicated=False
            )
    except BackupError as cause:
        _record_backup_failure(database, cause)
        raise
    except Exception as cause:
        error = BackupError(f"Backup failed for '{database}': {cause}")
        _record_backup_failure(database, error)
        raise error from cause

def start_backup(database: str) -> dict[str, object]:
    def execute(progress: jobs.ProgressSink) -> dict[str, object]:
        result = run_backup(database, progress)
        return {
            "key": result.key,
            "content_id": result.content_id,
            "deduplicated": result.deduplicated,
        }

    return jobs.manager.submit("backup", database, execute)
