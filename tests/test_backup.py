from __future__ import annotations

import gzip
import hashlib
import io
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from backend import backup, config, jobs, workspace


class RecordingProgress:
    def __init__(self) -> None:
        self.updates: list[tuple[str, int, int | None]] = []
        self._lock = threading.Lock()

    def update(
        self,
        phase: str,
        *,
        processed_bytes: int = 0,
        total_bytes: int | None = None,
    ) -> None:
        with self._lock:
            self.updates.append((phase, processed_bytes, total_bytes))

    def phases(self) -> list[str]:
        return [item[0] for item in self.updates]


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.uploaded: list[str] = []
        self.deleted: list[str] = []

    def upload_fileobj(self, fileobj, bucket, key, ExtraArgs=None, Callback=None):
        data = fileobj.read()
        if Callback is not None and data:
            Callback(len(data))
        self.objects[key] = data
        self.uploaded.append(key)

    def delete_objects(self, *, Bucket, Delete):
        for item in Delete["Objects"]:
            self.objects.pop(item["Key"], None)
            self.deleted.append(item["Key"])
        return {"Errors": []}

    def get_object(self, *, Bucket, Key):
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "missing"}},
                "GetObject",
            )
        data = self.objects[Key]
        body = io.BytesIO(data)
        return {
            "Body": body,
            "ContentLength": len(data),
        }

    def contents(self, prefix: str | None = None) -> list[dict]:
        items = []
        for key, data in sorted(self.objects.items()):
            if prefix is not None and not key.startswith(prefix):
                continue
            items.append(
                {
                    "Key": key,
                    "Size": len(data),
                    "LastModified": datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc),
                }
            )
        return items


@pytest.fixture
def backup_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(config, "S3_BUCKET", "test-bucket")
    monkeypatch.setattr(config, "BACKUP_SCHEDULES_PATH", tmp_path / "schedules.json")
    monkeypatch.setattr(config, "BACKUP_TEMP_DIR", tmp_path / "work")
    fake_s3 = FakeS3()
    monkeypatch.setattr(backup, "_s3_client", lambda: fake_s3)
    monkeypatch.setattr(
        backup,
        "_list_objects",
        lambda client, prefix=None: fake_s3.contents(prefix),
    )
    backup.save_schedule("appdb", 60, 2)
    return fake_s3


def _write_gzip(content: bytes) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as stream:
        stream.write(content)
    return buffer.getvalue()


def _fake_dump(content: bytes, progress: RecordingProgress | None = None):
    digest = hashlib.sha256(content).hexdigest()

    def dump(database, output_file, current_progress):
        assert database == "appdb"
        output_file.write(_write_gzip(content))
        if progress is not None:
            progress.update("dumping", processed_bytes=len(content), total_bytes=None)
        current_progress.update("dumping", processed_bytes=len(content), total_bytes=None)
        return digest

    return dump, digest


def test_run_backup_uploads_new_dump(backup_env, monkeypatch):
    progress = RecordingProgress()
    dump, digest = _fake_dump(b"SELECT 1;\n", progress)
    monkeypatch.setattr(backup, "_dump_to_file", dump)

    result = backup.run_backup("appdb", progress)

    assert result.deduplicated is False
    assert result.sha256 == digest
    assert result.key.startswith("appdb/appdb-")
    assert result.key.endswith(f"-{digest}.sql.gz")
    assert backup_env.uploaded == [result.key]
    assert not list((config.BACKUP_TEMP_DIR).iterdir())
    entry = backup.get_schedules()["appdb"]
    assert entry["last_status"] == "success"
    assert entry["last_run_at"] is not None
    assert {"dumping", "comparing", "uploading", "pruning"} <= set(progress.phases())


def test_run_backup_skips_duplicate_upload(backup_env, monkeypatch):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    dump, _ = _fake_dump(content)
    monkeypatch.setattr(backup, "_dump_to_file", dump)

    first = backup.run_backup("appdb", RecordingProgress())
    second = backup.run_backup("appdb", RecordingProgress())

    assert first.deduplicated is False
    assert second.deduplicated is True
    assert second.key == first.key
    assert backup_env.uploaded == [first.key]
    assert backup_env.deleted == []
    assert not list((config.BACKUP_TEMP_DIR).iterdir())
    entry = backup.get_schedules()["appdb"]
    assert entry["last_status"] == "success"


def test_run_backup_uploads_changed_dump_and_prunes(backup_env, monkeypatch):
    backup.save_schedule("appdb", 60, 1)
    first_dump, first_hash = _fake_dump(b"SELECT 1;\n")
    second_dump, second_hash = _fake_dump(b"SELECT 2;\n")
    dumps = iter([first_dump, second_dump])
    monkeypatch.setattr(backup, "_dump_to_file", lambda *args: next(dumps)(*args))

    first = backup.run_backup("appdb", RecordingProgress())
    second = backup.run_backup("appdb", RecordingProgress())

    assert second.deduplicated is False
    assert second.sha256 != first.sha256
    assert len(backup_env.uploaded) == 2
    assert backup_env.deleted == [first.key]
    assert set(backup_env.objects) == {second.key}


def test_run_backup_failure_does_not_upload(backup_env, monkeypatch):
    def failing_dump(database, output_file, progress):
        raise backup.BackupError("pg_dump failed")

    monkeypatch.setattr(backup, "_dump_to_file", failing_dump)

    with pytest.raises(backup.BackupError, match="pg_dump failed"):
        backup.run_backup("appdb", RecordingProgress())

    assert backup_env.uploaded == []
    assert not list((config.BACKUP_TEMP_DIR).iterdir())
    entry = backup.get_schedules()["appdb"]
    assert entry["last_status"] == "failed"
    assert "pg_dump failed" in entry["last_error"]


def test_dump_to_file_hashes_plain_sql(tmp_path, monkeypatch):
    content = b"-- dump\nCREATE TABLE t (id int);\n"

    class FakeProcess:
        def __init__(self) -> None:
            self.stdout = io.BytesIO(content)
            self.returncode = None

        def wait(self):
            return 0

        def poll(self):
            return self.returncode

    captured: list[list[str]] = []

    def fake_popen(command, **kwargs):
        captured.append(command)
        return FakeProcess()

    monkeypatch.setattr(backup, "_pg_env", lambda: {})
    monkeypatch.setattr(backup.subprocess, "Popen", fake_popen)
    progress = RecordingProgress()
    output = tmp_path / "out.sql.gz"
    with output.open("wb") as handle:
        digest = backup._dump_to_file("appdb", handle, progress)

    assert digest == hashlib.sha256(content).hexdigest()
    with gzip.open(output, "rb") as stream:
        assert stream.read() == content
    assert "--format=plain" in captured[0]
    assert "--no-owner" in captured[0]
    assert "--no-privileges" in captured[0]
    assert f"--restrict-key={backup.BACKUP_RESTRICT_KEY}" in captured[0]
    assert "--dbname=appdb" in captured[0]
    assert ("dumping", len(content), None) in progress.updates


def test_validate_backup_key_accepts_new_format_and_rejects_others():
    digest = "a" * 64
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    assert backup.validate_backup_key("appdb", key) == digest

    invalid = [
        "appdb/appdb-20261220T183900Z.dump",
        f"other/appdb-20261220T183900123456Z-{digest}.sql.gz",
        f"appdb/appdb-20261220T183900123456Z-{'A' * 64}.sql.gz",
        f"appdb/../appdb-20261220T183900123456Z-{digest}.sql.gz",
        f"postgres/postgres-20261220T183900123456Z-{digest}.sql.gz",
    ]
    for value in invalid:
        with pytest.raises(backup.BackupError):
            backup.validate_backup_key("appdb", value)


def test_group_backups_ignores_legacy_objects(caplog):
    digest = "b" * 64
    contents = [
        {
            "Key": f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz",
            "Size": 10,
            "LastModified": datetime(2026, 12, 20, 18, 39, tzinfo=timezone.utc),
        },
        {"Key": "appdb/appdb-20261220T183900Z.dump", "Size": 10},
        {"Key": "appdb/notes.txt", "Size": 10},
    ]

    with caplog.at_level("WARNING"):
        groups = backup._group_backups(contents)

    assert list(groups) == ["appdb"]
    assert groups["appdb"][0]["sha256"] == digest
    assert "Ignoring unexpected object" in caplog.text


def test_download_and_verify_backup_round_trip_and_mismatch(backup_env):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    backup_env.objects[key] = _write_gzip(content)
    output = io.BytesIO()
    progress = RecordingProgress()

    backup._download_and_verify_backup(key, digest, output, progress)

    assert output.getvalue() == content
    assert "downloading" in progress.phases()
    assert "verifying" in progress.phases()

    with pytest.raises(backup.BackupError, match="integrity check failed"):
        backup._download_and_verify_backup(key, "c" * 64, io.BytesIO(), progress)


def test_restore_refuses_hash_mismatch_before_touching_database(backup_env, monkeypatch):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    backup_env.objects[key] = _write_gzip(b"different")

    def unexpected_run(*args, **kwargs):
        raise AssertionError("database must not be modified on integrity failure")

    monkeypatch.setattr(backup.db, "run", unexpected_run)

    with pytest.raises(backup.BackupError, match="integrity check failed"):
        backup.restore_backup("appdb", key, RecordingProgress())
    assert not list((config.BACKUP_TEMP_DIR).iterdir())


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
