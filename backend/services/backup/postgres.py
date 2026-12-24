from __future__ import annotations

import gzip
import os
import subprocess
import tempfile
from contextlib import nullcontext
from pathlib import Path

from ... import config
from .. import jobs
from . import crypto
from .errors import BackupError
from .runtime import (
    _cancel_event,
    _check_cancelled,
    _register_process,
    _unregister_process,
)
from .util import _shorten

BACKUP_RESTRICT_KEY = "pgmanager"
_HASH_CHUNK_SIZE = 1024 * 1024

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

def _dump_to_file(
    database: str,
    output_file,
    progress: jobs.ProgressSink,
    *,
    encrypted: bool,
    key: bytes | None,
) -> str:
    if encrypted and key is None:
        raise BackupError(
            "Cannot encrypt backup: BACKUP_ENCRYPTION_KEY is not set"
        )
    _check_cancelled()
    hasher = crypto.content_hasher(encrypted=encrypted, key=key)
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
        size = 0
        try:
            destination = (
                crypto.EncryptingWriter(output_file, key)
                if encrypted
                else nullcontext(output_file)
            )
            with destination as encrypted_output:
                with gzip.GzipFile(
                    fileobj=encrypted_output, mode="wb", mtime=0
                ) as compressed:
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
        except crypto.BackupCryptoError as cause:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise BackupError(
                f"Cannot encrypt backup for '{database}': {cause}"
            ) from cause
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
