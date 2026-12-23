from __future__ import annotations

import gzip
import hashlib
import io
from datetime import datetime, timezone
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from backend import backup, config


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.uploaded: list[str] = []
        self.deleted: list[str] = []

    def upload_fileobj(self, fileobj, bucket, key, ExtraArgs=None):
        self.objects[key] = fileobj.read()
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
        return {"Body": io.BytesIO(self.objects[Key])}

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
    fake_s3 = FakeS3()
    monkeypatch.setattr(backup, "_s3_client", lambda: fake_s3)
    monkeypatch.setattr(
        backup,
        "_list_objects",
        lambda client, prefix=None: fake_s3.contents(prefix),
    )
    backup.save_schedule("appdb", 60, 2)
    return fake_s3


def _compressed_temp(tmp_path, name: str, content: bytes) -> str:
    path = tmp_path / f"{name}.sql.gz"
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
            compressed.write(content)
    return str(path)


def _dump_result(tmp_path, name: str, content: bytes):
    return _compressed_temp(tmp_path, name, content), hashlib.sha256(content).hexdigest()


def test_run_backup_uploads_new_dump(backup_env, tmp_path, monkeypatch):
    content = b"SELECT 1;\n"
    path, digest = _dump_result(tmp_path, "one", content)
    monkeypatch.setattr(backup, "_dump_to_temp", lambda database: (Path(path), digest))

    result = backup.run_backup("appdb")

    assert result.deduplicated is False
    assert result.sha256 == digest
    assert result.key.startswith("appdb/appdb-")
    assert result.key.endswith(f"-{digest}.sql.gz")
    assert backup_env.uploaded == [result.key]
    assert not Path(path).exists()
    entry = backup.get_schedules()["appdb"]
    assert entry["last_status"] == "success"
    assert entry["last_run_at"] is not None


def test_run_backup_skips_duplicate_upload(backup_env, tmp_path, monkeypatch):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()

    def dump(database):
        path, value = _dump_result(tmp_path, "each-run", content)
        assert value == digest
        return Path(path), value

    monkeypatch.setattr(backup, "_dump_to_temp", dump)

    first = backup.run_backup("appdb")
    second = backup.run_backup("appdb")

    assert first.deduplicated is False
    assert second.deduplicated is True
    assert second.key == first.key
    assert backup_env.uploaded == [first.key]
    assert backup_env.deleted == []
    entry = backup.get_schedules()["appdb"]
    assert entry["last_status"] == "success"
    assert entry["last_run_at"] is not None


def test_run_backup_uploads_changed_dump_and_prunes(backup_env, tmp_path, monkeypatch):
    backup.save_schedule("appdb", 60, 1)
    first_path, first_hash = _dump_result(tmp_path, "first", b"SELECT 1;\n")
    second_path, second_hash = _dump_result(tmp_path, "second", b"SELECT 2;\n")
    dumps = iter([(Path(first_path), first_hash), (Path(second_path), second_hash)])
    monkeypatch.setattr(backup, "_dump_to_temp", lambda database: next(dumps))

    first = backup.run_backup("appdb")
    second = backup.run_backup("appdb")

    assert second.deduplicated is False
    assert second.sha256 != first.sha256
    assert len(backup_env.uploaded) == 2
    assert backup_env.deleted == [first.key]
    assert set(backup_env.objects) == {second.key}


def test_run_backup_failure_does_not_upload(backup_env, monkeypatch):
    monkeypatch.setattr(
        backup,
        "_dump_to_temp",
        lambda database: (_ for _ in ()).throw(backup.BackupError("pg_dump failed")),
    )

    with pytest.raises(backup.BackupError, match="pg_dump failed"):
        backup.run_backup("appdb")

    assert backup_env.uploaded == []
    entry = backup.get_schedules()["appdb"]
    assert entry["last_status"] == "failed"
    assert "pg_dump failed" in entry["last_error"]


def test_dump_to_temp_hashes_plain_sql_and_cleans_up(monkeypatch):
    content = b"-- dump\nCREATE TABLE t (id int);\n"

    class FakeProcess:
        def __init__(self) -> None:
            self.stdout = io.BytesIO(content)

        def wait(self):
            return 0

    captured: list[list[str]] = []

    def fake_popen(command, **kwargs):
        captured.append(command)
        return FakeProcess()

    monkeypatch.setattr(backup, "_pg_env", lambda: {})
    monkeypatch.setattr(backup.subprocess, "Popen", fake_popen)

    path, digest = backup._dump_to_temp("appdb")
    try:
        assert digest == hashlib.sha256(content).hexdigest()
        with gzip.open(path, "rb") as stream:
            assert stream.read() == content
        assert "--format=plain" in captured[0]
        assert "--no-owner" in captured[0]
        assert "--no-privileges" in captured[0]
        assert f"--restrict-key={backup.BACKUP_RESTRICT_KEY}" in captured[0]
        assert "--dbname=appdb" in captured[0]
    finally:
        path.unlink(missing_ok=True)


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


def test_group_backups_ignores_legacy_objects():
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

    groups = backup._group_backups(contents)

    assert list(groups) == ["appdb"]
    assert groups["appdb"][0]["sha256"] == digest


def test_download_and_verify_backup_round_trip_and_mismatch(backup_env, monkeypatch):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", mtime=0) as stream:
        stream.write(content)
    backup_env.objects[key] = compressed.getvalue()

    path = backup._download_and_verify_backup(key, digest)
    try:
        assert path.read_bytes() == content
    finally:
        path.unlink(missing_ok=True)

    with pytest.raises(backup.BackupError, match="integrity check failed"):
        backup._download_and_verify_backup(key, "c" * 64)


def test_restore_refuses_hash_mismatch_before_touching_database(backup_env, monkeypatch):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    zip_buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=zip_buffer, mode="wb", mtime=0) as stream:
        stream.write(b"different")
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    backup_env.objects[key] = zip_buffer.getvalue()

    def unexpected_run(*args, **kwargs):
        raise AssertionError("database must not be modified on integrity failure")

    monkeypatch.setattr(backup.db, "run", unexpected_run)

    with pytest.raises(backup.BackupError, match="integrity check failed"):
        backup.restore_backup("appdb", key)
