from __future__ import annotations

import logging
import re
import threading
from datetime import datetime
from pathlib import Path

import boto3
from botocore.config import Config

from ... import config
from .. import jobs
from .errors import (
    BackupError,
    BackupKey,
    BackupNotFoundError,
    BackupValidationError,
)
from .schedules import _validate_database_name, require_enabled
from .util import _iso

logger = logging.getLogger(__name__)

BACKUP_SUFFIX = ".sql.gz"

ENCRYPTED_BACKUP_SUFFIX = ".sql.gz.enc"

_BACKUP_FILENAME_RE = re.compile(
    r"^(?P<database>[A-Za-z_][A-Za-z0-9_-]*)-"
    r"(?P<timestamp>\d{8}T\d{12}Z)-"
    r"(?P<content_id>[0-9a-f]{64})"
    r"(?P<suffix>\.sql\.gz(?:\.enc)?)$"
)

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

def _list_objects(client, prefix: str | None = None) -> list[dict]:
    kwargs: dict[str, object] = {"Bucket": config.S3_BUCKET}
    if prefix is not None:
        kwargs["Prefix"] = prefix
    paginator = client.get_paginator("list_objects_v2")
    contents: list[dict] = []
    for page in paginator.paginate(**kwargs):
        contents.extend(page.get("Contents", []))
    return contents

def _parse_backup_filename(filename: str) -> tuple[str, str, bool] | None:
    match = _BACKUP_FILENAME_RE.fullmatch(filename)
    if match is None:
        return None
    return (
        match.group("database"),
        match.group("content_id"),
        match.group("suffix") == ENCRYPTED_BACKUP_SUFFIX,
    )

def _backup_key_parts(key: str) -> tuple[str, str, bool] | None:
    database, separator, filename = key.partition("/")
    if not separator or not config.NAME_RE.match(database):
        return None
    parsed = _parse_backup_filename(filename)
    if parsed is None or parsed[0] != database:
        return None
    return parsed

def validate_backup_key(database: str, key: str) -> BackupKey:
    _validate_database_name(database)
    prefix = f"{database}/"
    if not isinstance(key, str) or not key.startswith(prefix):
        raise BackupValidationError(
            f"Invalid backup key for database '{database}': {key!r}"
        )
    filename = key[len(prefix) :]
    if "/" in filename or "\\" in filename:
        raise BackupValidationError(
            f"Invalid backup key for database '{database}': {key!r}"
        )
    parsed = _parse_backup_filename(filename)
    if parsed is None or parsed[0] != database:
        raise BackupValidationError(
            f"Invalid backup key for database '{database}': {key!r}"
        )
    return BackupKey(
        database=database,
        content_id=parsed[1],
        encrypted=parsed[2],
    )

def _upload_backup(
    database: str,
    key: str,
    path: Path,
    progress: jobs.ProgressSink,
    *,
    encrypted: bool,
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
                ExtraArgs={
                    "ContentType": (
                        "application/octet-stream"
                        if encrypted
                        else "application/gzip"
                    )
                },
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

def _group_backups(contents: list[dict]) -> dict[str, list[dict[str, object]]]:
    groups: dict[str, list[dict[str, object]]] = {}
    for obj in contents:
        key = obj.get("Key", "")
        parts = _backup_key_parts(key)
        if parts is None:
            logger.warning("Ignoring unexpected object in backup bucket: %s", key)
            continue
        database, content_id, encrypted = parts
        filename = key.partition("/")[2]
        created = obj.get("LastModified")
        groups.setdefault(database, []).append(
            {
                "key": key,
                "filename": filename,
                "content_id": content_id,
                "encrypted": encrypted,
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
