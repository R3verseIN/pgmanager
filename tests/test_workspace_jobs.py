from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from backend.services import jobs, workspace


def test_workspace_prepare_cleans_stale_and_rejects_unexpected(tmp_path):
    root = tmp_path / "work"
    legacy = tmp_path / "legacy"
    root.mkdir()
    legacy.mkdir()
    (root / "stale.sql.gz").write_bytes(b"old")
    (legacy / "pgmanager-backup-old.sql.gz").write_bytes(b"old")
    (legacy / "pgmanager-restore-old.sql").write_bytes(b"old")
    (legacy / "unrelated.txt").write_text("keep")

    temp_workspace = workspace.TempWorkspace(root, legacy_root=legacy)
    temp_workspace.prepare()

    assert list(root.iterdir()) == []
    assert sorted(path.name for path in legacy.iterdir()) == ["unrelated.txt"]

    (root / "unexpected-dir").mkdir()
    with pytest.raises(workspace.WorkspaceError):
        temp_workspace.prepare()


def test_workspace_artifact_removes_file_on_success_and_error(tmp_path):
    temp_workspace = workspace.TempWorkspace(tmp_path / "work")
    with temp_workspace.artifact("backup", ".sql.gz") as (path, handle):
        handle.write(b"x")
    assert not path.exists()

    path_holder: list[Path] = []
    with pytest.raises(RuntimeError, match="boom"):
        with temp_workspace.artifact("restore", ".sql") as (path, _handle):
            path_holder.append(path)
            raise RuntimeError("boom")
    assert not path_holder[0].exists()


def test_job_manager_lifecycle_progress_and_conflict():
    manager = jobs.JobManager(max_workers=1)
    started = threading.Event()
    release = threading.Event()

    def runner(progress):
        progress.update("uploading", processed_bytes=5, total_bytes=10)
        started.set()
        release.wait(timeout=5)
        return {"ok": True}

    first = manager.submit("backup", "appdb", runner)
    assert started.wait(timeout=2)
    with pytest.raises(jobs.JobConflictError):
        manager.submit("restore", "appdb", lambda progress: {})

    running = manager.get(first["id"])
    assert running["status"] == "running"
    assert running["phase"] == "uploading"
    assert running["processed_bytes"] == 5
    assert running["total_bytes"] == 10
    assert len(manager.list_jobs(database="appdb", active_only=True)) == 1

    release.set()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        snapshot = manager.get(str(first["id"]))
        if snapshot["status"] == "succeeded":
            break
        time.sleep(0.01)
    assert snapshot["status"] == "succeeded"
    assert snapshot["phase"] == "done"
    assert snapshot["result"] == {"ok": True}
    assert manager.list_jobs(database="appdb", active_only=True) == []


def test_job_manager_failure_and_shutdown_are_explicit():
    manager = jobs.JobManager(max_workers=1)

    def failing(progress):
        raise RuntimeError("disk full")

    job = manager.submit("backup", "appdb", failing)
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        snapshot = manager.get(str(job["id"]))
        if snapshot["status"] == "failed":
            break
        time.sleep(0.01)
    assert snapshot["status"] == "failed"
    assert snapshot["error"] == "disk full"

    gate = threading.Event()
    manager2 = jobs.JobManager(max_workers=1)
    first = manager2.submit("backup", "db1", lambda progress: gate.wait(timeout=5) and {})
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and manager2.get(str(first["id"]))["status"] != "running":
        time.sleep(0.01)
    second = manager2.submit("backup", "db2", lambda progress: {})
    manager2.shutdown(timeout=0.05)
    assert manager2.get(str(second["id"]))["status"] == "failed"
    assert "shutting down" in str(manager2.get(str(second["id"]))["error"]).lower()
    gate.set()
    with pytest.raises(jobs.JobUnavailableError):
        manager2.submit("backup", "db3", lambda progress: {})
