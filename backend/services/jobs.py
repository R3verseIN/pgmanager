from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol

from .. import config

logger = logging.getLogger(__name__)

JOB_RETENTION_SECONDS = 60 * 60
JOB_SHUTDOWN_TIMEOUT_SECONDS = 5.0


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )


class JobError(RuntimeError):
    pass


class JobConflictError(JobError):
    pass


class JobNotFoundError(JobError):
    pass


class JobUnavailableError(JobError):
    pass


@dataclass
class Job:
    id: str
    kind: str
    database: str
    status: str
    phase: str
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    processed_bytes: int = 0
    total_bytes: int | None = None
    error: str | None = None
    result: dict[str, object] | None = None
    _finished_at_monotonic: float | None = None

    def snapshot(self) -> dict[str, object]:
        return {
            "id": self.id,
            "kind": self.kind,
            "database": self.database,
            "status": self.status,
            "phase": self.phase,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "processed_bytes": self.processed_bytes,
            "total_bytes": self.total_bytes,
            "error": self.error,
            "result": self.result,
        }


class ProgressSink(Protocol):
    def update(
        self,
        phase: str,
        *,
        processed_bytes: int = 0,
        total_bytes: int | None = None,
    ) -> None: ...


class ProgressReporter:
    def __init__(self, manager: "JobManager", job_id: str) -> None:
        self._manager = manager
        self._job_id = job_id

    def update(
        self,
        phase: str,
        *,
        processed_bytes: int = 0,
        total_bytes: int | None = None,
    ) -> None:
        self._manager._update_progress(
            self._job_id,
            phase,
            processed_bytes=processed_bytes,
            total_bytes=total_bytes,
        )


class JobManager:
    def __init__(self, max_workers: int) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        self._max_workers = max_workers
        self._slots = threading.Semaphore(max_workers)
        self._condition = threading.Condition(threading.Lock())
        self._jobs: dict[str, Job] = {}
        self._active_by_database: dict[str, str] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._shutting_down = False

    def submit(
        self,
        kind: str,
        database: str,
        runner: Callable[[ProgressReporter], dict[str, object]],
    ) -> dict[str, object]:
        with self._condition:
            if self._shutting_down:
                raise JobUnavailableError(
                    "Server is shutting down; cannot start a new operation"
                )
            self._prune_finished_locked()
            if database in self._active_by_database:
                raise JobConflictError(
                    f"A backup or restore is already active for database '{database}'"
                )
            job_id = uuid.uuid4().hex
            job = Job(
                id=job_id,
                kind=kind,
                database=database,
                status="queued",
                phase="queued",
                created_at=_now_iso(),
            )
            self._jobs[job_id] = job
            self._active_by_database[database] = job_id
            thread = threading.Thread(
                target=self._run,
                args=(job_id, runner),
                name=f"pgmanager-{kind}-{job_id[:8]}",
                daemon=True,
            )
            self._threads[job_id] = thread
            try:
                thread.start()
            except Exception as cause:
                del self._threads[job_id]
                job.status = "failed"
                job.phase = "failed"
                job.error = f"Cannot start background job: {cause}"
                job.finished_at = _now_iso()
                job._finished_at_monotonic = time.monotonic()
                if self._active_by_database.get(database) == job_id:
                    del self._active_by_database[database]
                self._condition.notify_all()
                raise JobUnavailableError(job.error) from cause
            return job.snapshot()

    def _run(
        self,
        job_id: str,
        runner: Callable[[ProgressReporter], dict[str, object]],
    ) -> None:
        acquired = False
        try:
            while True:
                if self._slots.acquire(timeout=0.2):
                    acquired = True
                    break
                with self._condition:
                    if self._shutting_down:
                        return
                    job = self._jobs.get(job_id)
                    if job is None or job.status != "queued":
                        return
            with self._condition:
                job = self._jobs.get(job_id)
                if job is None or job.status != "queued":
                    return
                if self._shutting_down:
                    self._fail_locked(
                        job,
                        "Server is shutting down before the operation started",
                    )
                    return
                job.status = "running"
                job.phase = "starting"
                job.started_at = _now_iso()
            progress = ProgressReporter(self, job_id)
            try:
                result = runner(progress)
                if not isinstance(result, dict):
                    raise TypeError(
                        f"Job runner returned {type(result).__name__}, expected dict"
                    )
            except Exception as cause:
                logger.exception("Job %s failed", job_id)
                error = str(cause).strip() or type(cause).__name__
                with self._condition:
                    job = self._jobs.get(job_id)
                    if job is not None:
                        if job.status == "running":
                            self._fail_locked(job, error)
                        else:
                            logger.error(
                                "Job %s failed after it was marked %s: %s",
                                job_id,
                                job.status,
                                error,
                            )
                    self._condition.notify_all()
            else:
                with self._condition:
                    job = self._jobs.get(job_id)
                    if job is not None:
                        if job.status == "running":
                            job.status = "succeeded"
                            job.phase = "done"
                            job.result = result
                            job.finished_at = _now_iso()
                            job._finished_at_monotonic = time.monotonic()
                            self._release_database_locked(job)
                        else:
                            logger.error(
                                "Job %s finished after it was marked %s; result discarded",
                                job_id,
                                job.status,
                            )
                    self._condition.notify_all()
        finally:
            if acquired:
                self._slots.release()
            with self._condition:
                self._threads.pop(job_id, None)
                self._condition.notify_all()

    def _fail_locked(self, job: Job, error: str) -> None:
        job.status = "failed"
        job.phase = "failed" if job.started_at is None else job.phase
        job.error = error
        job.finished_at = _now_iso()
        job._finished_at_monotonic = time.monotonic()
        self._release_database_locked(job)

    def _release_database_locked(self, job: Job) -> None:
        if self._active_by_database.get(job.database) == job.id:
            del self._active_by_database[job.database]

    def _update_progress(
        self,
        job_id: str,
        phase: str,
        *,
        processed_bytes: int,
        total_bytes: int | None,
    ) -> None:
        with self._condition:
            job = self._jobs.get(job_id)
            if job is None or job.status != "running":
                return
            job.phase = phase
            job.processed_bytes = max(0, processed_bytes)
            job.total_bytes = total_bytes

    def _prune_finished_locked(self) -> None:
        now = time.monotonic()
        stale_ids = [
            job_id
            for job_id, job in self._jobs.items()
            if job.status in ("succeeded", "failed")
            and job._finished_at_monotonic is not None
            and now - job._finished_at_monotonic >= JOB_RETENTION_SECONDS
        ]
        for job_id in stale_ids:
            del self._jobs[job_id]

    def get(self, job_id: str) -> dict[str, object]:
        with self._condition:
            self._prune_finished_locked()
            job = self._jobs.get(job_id)
            if job is None:
                raise JobNotFoundError(f"Job not found: '{job_id}'")
            return job.snapshot()

    def list_jobs(
        self,
        *,
        database: str | None = None,
        active_only: bool = False,
    ) -> list[dict[str, object]]:
        with self._condition:
            self._prune_finished_locked()
            jobs = [
                job
                for job in self._jobs.values()
                if (database is None or job.database == database)
                and (
                    not active_only
                    or job.status in ("queued", "running")
                )
            ]
            jobs.sort(key=lambda job: (job.created_at, job.id), reverse=True)
            return [job.snapshot() for job in jobs]

    def active_for_database(self, database: str) -> dict[str, object] | None:
        with self._condition:
            self._prune_finished_locked()
            job_id = self._active_by_database.get(database)
            if job_id is None:
                return None
            job = self._jobs.get(job_id)
            return job.snapshot() if job is not None else None

    def shutdown(self, timeout: float = JOB_SHUTDOWN_TIMEOUT_SECONDS) -> None:
        with self._condition:
            self._shutting_down = True
            for job in self._jobs.values():
                if job.status == "queued":
                    self._fail_locked(
                        job,
                        "Server is shutting down before the operation started",
                    )
                elif job.status == "running":
                    self._fail_locked(
                        job,
                        "Server is shutting down during the operation",
                    )
            self._condition.notify_all()
            threads = list(self._threads.values())
        deadline = time.monotonic() + timeout
        for thread in threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            thread.join(timeout=remaining)
        still_running = [thread for thread in threads if thread.is_alive()]
        if still_running:
            logger.error(
                "%d background job thread(s) did not finish within %.1fs shutdown timeout",
                len(still_running),
                timeout,
            )




manager = JobManager(max_workers=config.BACKUP_WORKERS)
