from __future__ import annotations

import logging
import subprocess
import tempfile
import threading
from pathlib import Path

from .. import workspace
from ... import config
from .errors import BackupError

logger = logging.getLogger(__name__)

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
