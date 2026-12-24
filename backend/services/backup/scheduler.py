from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

from ... import config
from .. import jobs
from .errors import BackupError, BackupConfigError
from .operations import _record_backup_failure, start_backup
from .schedules import get_schedules
from .util import _now, _parse_iso

logger = logging.getLogger(__name__)

SCHEDULER_INTERVAL_SECONDS = 60

_scheduler_stop = threading.Event()

_scheduler_thread: threading.Thread | None = None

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
