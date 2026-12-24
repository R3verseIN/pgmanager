from __future__ import annotations

import gzip
import logging
import zlib

from botocore.exceptions import ClientError
from psycopg2 import sql

from ... import config, db
from .. import accounts, jobs, pgbouncer
from . import crypto, gate, storage
from .errors import (
    BackupConflictError,
    BackupError,
    BackupKey,
    BackupNotFoundError,
    BackupValidationError,
)
from .postgres import _HASH_CHUNK_SIZE, _run_sql_restore
from .runtime import (
    _cancel_event,
    _check_cancelled,
    _register_body,
    _unregister_body,
    _workspace,
)
from .schedules import _require_encryption_key, require_enabled

logger = logging.getLogger(__name__)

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
    info: BackupKey,
    encryption_key: bytes | None,
    output_file,
    progress: jobs.ProgressSink,
) -> None:
    if info.encrypted and encryption_key is None:
        raise BackupError(
            "Cannot decrypt backup: BACKUP_ENCRYPTION_KEY is not set"
        )
    client = storage._s3_client()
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
        hasher = crypto.content_hasher(
            encrypted=info.encrypted, key=encryption_key
        )
        size = 0
        progress.update("downloading", processed_bytes=0, total_bytes=total_bytes)
        try:
            if info.encrypted:
                assert encryption_key is not None
                source = crypto.DecryptingReader(reader, encryption_key)
            else:
                source = reader
            with gzip.GzipFile(fileobj=source, mode="rb") as decompressed:
                while True:
                    _check_cancelled()
                    try:
                        chunk = decompressed.read(_HASH_CHUNK_SIZE)
                    except crypto.BackupCryptoError as cause:
                        raise BackupError(
                            f"Cannot restore encrypted backup '{key}': {cause}"
                        ) from cause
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
        except crypto.BackupCryptoError as cause:
            raise BackupError(
                f"Cannot restore encrypted backup '{key}': {cause}"
            ) from cause
        finally:
            progress.update(
                "verifying",
                processed_bytes=reader.count,
                total_bytes=total_bytes,
            )
        if size == 0:
            raise BackupError(f"Downloaded backup is empty: {key}")
        actual_content_id = hasher.hexdigest()
        if actual_content_id != info.content_id:
            raise BackupError(
                f"Backup integrity check failed for '{key}': expected content ID "
                f"{info.content_id}, got {actual_content_id}"
            )
    finally:
        _unregister_body(body)
        try:
            body.close()
        except Exception as cause:
            raise BackupError(
                f"Closing S3 response body for {key} failed: {cause}"
            ) from cause

def _prepare_restore(database: str, key: str) -> tuple[BackupKey, bytes | None]:
    info = storage.validate_backup_key(database, key)
    encryption_key = _require_encryption_key() if info.encrypted else None
    return info, encryption_key

def _release_target(target_database: str) -> list[str]:
    errors: list[str] = []
    for action in (
        gate.unlock_database,
        gate.resume_database,
        gate.enable_database,
    ):
        try:
            action(target_database)
        except Exception as cause:
            errors.append(str(cause))
    return errors


def _cleanup_failed_restore(
    target_database: str, *, replace_existing: bool, created: bool
) -> list[str]:
    errors: list[str] = []
    if not replace_existing and created:
        try:
            gate.drop_database(target_database)
        except Exception as cause:
            errors.append(str(cause))
    elif replace_existing:
        try:
            gate.unlock_database(target_database)
        except Exception as cause:
            errors.append(str(cause))
    for action in (gate.resume_database, gate.enable_database):
        try:
            action(target_database)
        except Exception as cause:
            errors.append(str(cause))
    return errors


def _restore_into(
    source_database: str,
    target_database: str,
    key: str,
    tmp_path,
    progress: jobs.ProgressSink,
    *,
    replace_existing: bool,
) -> None:
    target_exists = gate.database_exists(target_database)
    if replace_existing:
        if target_exists:
            logger.info(
                "Replacing database %s for restore of %s",
                target_database,
                source_database,
            )
    elif target_exists:
        raise BackupConflictError(f"Database '{target_database}' already exists")

    previous_owner = (
        accounts.database_owner(target_database)
        if replace_existing and target_exists
        else None
    )
    created = False
    try:
        gate.block_database(target_database, exists=target_exists)
        if replace_existing and target_exists:
            db.run(
                sql.SQL("DROP DATABASE {}").format(
                    sql.Identifier(target_database)
                )
            )
        gate.create_database_locked(target_database)
        created = True
        _run_sql_restore(target_database, tmp_path, progress)
        if replace_existing:
            accounts.restore_access(target_database, previous_owner)
            try:
                pgbouncer.sync()
            except Exception as cause:
                raise BackupError(
                    f"Restore of {key} into '{target_database}' completed, but "
                    f"PgBouncer sync failed: {cause}"
                ) from cause
    except Exception as cause:
        error = (
            cause
            if isinstance(cause, BackupError)
            else BackupError(
                f"Restore of {key} into '{target_database}' failed: {cause}"
            )
        )
        cleanup_errors = _cleanup_failed_restore(
            target_database,
            replace_existing=replace_existing,
            created=created,
        )
        if cleanup_errors:
            raise BackupError(
                f"{error}; cleanup failed: {'; '.join(cleanup_errors)}"
            ) from cause
        raise error from cause

    release_errors = _release_target(target_database)
    if release_errors:
        raise BackupError(
            f"Restore of {key} into '{target_database}' completed, but "
            f"re-enabling connections failed: {'; '.join(release_errors)}"
        )


def _restore_prepared(
    source_database: str,
    target_database: str,
    key: str,
    info: BackupKey,
    encryption_key: bytes | None,
    progress: jobs.ProgressSink,
    *,
    replace_existing: bool,
) -> str:
    try:
        with _workspace().artifact("restore", ".sql") as (tmp_path, tmp_file):
            _download_and_verify_backup(
                key, info, encryption_key, tmp_file, progress
            )
            try:
                tmp_file.close()
            except OSError as cause:
                raise BackupError(
                    f"Cannot close restore temp file: {cause}"
                ) from cause
            _check_cancelled()
            _restore_into(
                source_database,
                target_database,
                key,
                tmp_path,
                progress,
                replace_existing=replace_existing,
            )

            logger.info(
                "Restored s3://%s/%s into database %s",
                config.S3_BUCKET,
                key,
                target_database,
            )
            return key
    except BackupError as cause:
        logger.error("Restore failed: %s", cause)
        raise
    except Exception as cause:
        error = BackupError(
            f"Restore of {key} into '{target_database}' failed: {cause}"
        )
        logger.error("Restore failed: %s", error)
        raise error from cause


def restore_backup(database: str, key: str, progress: jobs.ProgressSink) -> str:
    require_enabled()
    info, encryption_key = _prepare_restore(database, key)
    return _restore_prepared(
        database,
        database,
        key,
        info,
        encryption_key,
        progress,
        replace_existing=True,
    )


def start_restore(database: str, key: str) -> dict[str, object]:
    require_enabled()
    info, encryption_key = _prepare_restore(database, key)

    def execute(progress: jobs.ProgressSink) -> dict[str, object]:
        restored_key = _restore_prepared(
            database,
            database,
            key,
            info,
            encryption_key,
            progress,
            replace_existing=True,
        )
        return {"key": restored_key, "target_database": database}

    return jobs.manager.submit("restore", database, execute)


def _prepare_clone(
    source_database: str, key: str, target_database: str
) -> tuple[BackupKey, bytes | None]:
    if target_database == source_database:
        raise BackupValidationError(
            "Target database must be different from the source database"
        )
    info, encryption_key = _prepare_restore(source_database, key)
    gate.ensure_target_available(target_database)
    return info, encryption_key


def restore_backup_as_new(
    source_database: str,
    key: str,
    target_database: str,
    progress: jobs.ProgressSink,
) -> str:
    require_enabled()
    info, encryption_key = _prepare_clone(
        source_database, key, target_database
    )
    return _restore_prepared(
        source_database,
        target_database,
        key,
        info,
        encryption_key,
        progress,
        replace_existing=False,
    )


def start_restore_as_new(
    source_database: str, key: str, target_database: str
) -> dict[str, object]:
    require_enabled()
    info, encryption_key = _prepare_clone(
        source_database, key, target_database
    )

    def execute(progress: jobs.ProgressSink) -> dict[str, object]:
        restored_key = _restore_prepared(
            source_database,
            target_database,
            key,
            info,
            encryption_key,
            progress,
            replace_existing=False,
        )
        return {"key": restored_key, "target_database": target_database}

    return jobs.manager.submit("restore", source_database, execute)
