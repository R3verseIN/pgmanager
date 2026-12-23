from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator

LEGACY_TEMP_PREFIXES = ("pgmanager-backup-", "pgmanager-restore-")


class WorkspaceError(RuntimeError):
    pass


class TempWorkspace:
    def __init__(self, root: Path, legacy_root: Path | None = None) -> None:
        self._root = root
        self._legacy_root = legacy_root

    def prepare(self) -> None:
        try:
            self._root.mkdir(parents=True, exist_ok=True)
        except OSError as cause:
            raise WorkspaceError(
                f"Cannot create temporary workspace at {self._root}: {cause}"
            ) from cause
        try:
            entries = list(self._root.iterdir())
        except OSError as cause:
            raise WorkspaceError(
                f"Cannot read temporary workspace at {self._root}: {cause}"
            ) from cause
        for entry in entries:
            self._remove_stale(entry)

        if self._legacy_root is not None and self._legacy_root != self._root:
            for prefix in LEGACY_TEMP_PREFIXES:
                try:
                    matches = list(self._legacy_root.glob(f"{prefix}*"))
                except OSError as cause:
                    raise WorkspaceError(
                        f"Cannot scan {self._legacy_root} for stale temporary files: "
                        f"{cause}"
                    ) from cause
                for entry in matches:
                    self._remove_stale(entry)

    def _remove_stale(self, path: Path) -> None:
        if path.is_dir() and not path.is_symlink():
            raise WorkspaceError(
                f"Unexpected directory in temporary workspace: {path}"
            )
        try:
            path.unlink()
        except OSError as cause:
            raise WorkspaceError(
                f"Cannot remove stale temporary file {path}: {cause}"
            ) from cause

    def _ensure_root(self) -> None:
        try:
            self._root.mkdir(parents=True, exist_ok=True)
        except OSError as cause:
            raise WorkspaceError(
                f"Cannot create temporary workspace at {self._root}: {cause}"
            ) from cause

    @contextmanager
    def artifact(self, prefix: str, suffix: str) -> Iterator[tuple[Path, BinaryIO]]:
        self._ensure_root()
        path = self._root / f"{prefix}-{uuid.uuid4().hex}{suffix}"
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as cause:
            raise WorkspaceError(
                f"Cannot create temporary file in {self._root}: {cause}"
            ) from cause
        handle = os.fdopen(fd, "wb")
        body_error: BaseException | None = None
        try:
            yield path, handle
        except BaseException as cause:
            body_error = cause
        finally:
            cleanup_error: WorkspaceError | None = None
            try:
                handle.close()
            except OSError as cause:
                cleanup_error = WorkspaceError(
                    f"Cannot close temporary file {path}: {cause}"
                )
            try:
                path.unlink()
            except OSError as cause:
                if cleanup_error is None:
                    cleanup_error = WorkspaceError(
                        f"Cannot remove temporary file {path}: {cause}"
                    )
                else:
                    cleanup_error = WorkspaceError(
                        f"{cleanup_error}; cannot remove temporary file {path}: {cause}"
                    )
            if cleanup_error is not None:
                if body_error is not None:
                    raise WorkspaceError(
                        f"{body_error}; cleanup failed: {cleanup_error}"
                    ) from body_error
                raise cleanup_error
        if body_error is not None:
            raise body_error
