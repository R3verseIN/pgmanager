from __future__ import annotations

import gzip
import logging
import zlib

from botocore.exceptions import ClientError
from psycopg2 import sql

from ... import config, db
from .. import accounts, jobs, pgbouncer
from . import crypto, storage
from .errors import BackupError, BackupKey, BackupNotFoundError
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

def _restore_prepared(
    database: str,
    key: str,
    info: BackupKey,
    encryption_key: bytes | None,
    progress: jobs.ProgressSink,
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

def restore_backup(database: str, key: str, progress: jobs.ProgressSink) -> str:
    require_enabled()
    info, encryption_key = _prepare_restore(database, key)
    return _restore_prepared(
        database, key, info, encryption_key, progress
    )

def start_restore(database: str, key: str) -> dict[str, object]:
    require_enabled()
    info, encryption_key = _prepare_restore(database, key)

    def execute(progress: jobs.ProgressSink) -> dict[str, object]:
        restored_key = _restore_prepared(
            database, key, info, encryption_key, progress
        )
        return {"key": restored_key}

    return jobs.manager.submit("restore", database, execute)
