from __future__ import annotations

import gzip
import hashlib
import io
import json
import threading
from datetime import datetime, timezone

import pytest
from botocore.exceptions import ClientError

from backend import config, db
from backend.services.backup import crypto
from backend.services.backup import errors as backup_errors
from backend.services.backup import operations, postgres, restore, schedules, storage

TEST_KEY = bytes.fromhex("11" * 32)
OTHER_KEY = bytes.fromhex("22" * 32)


class RecordingProgress:
    def __init__(self) -> None:
        self.updates: list[tuple[str, int, int | None]] = []
        self._lock = threading.Lock()

    def update(self, phase: str, *, processed_bytes: int = 0, total_bytes: int | None = None) -> None:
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
                {"Error": {"Code": "NoSuchKey", "Message": "missing"}}, "GetObject"
            )
        data = self.objects[Key]
        return {"Body": io.BytesIO(data), "ContentLength": len(data)}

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
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", None)
    fake_s3 = FakeS3()
    monkeypatch.setattr(storage, "_s3_client", lambda: fake_s3)
    monkeypatch.setattr(
        storage, "_list_objects", lambda client, prefix=None: fake_s3.contents(prefix)
    )
    schedules.save_schedule("appdb", 60, 2, False)
    return fake_s3


def _write_gzip(content: bytes) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as stream:
        stream.write(content)
    return buffer.getvalue()


def _write_encrypted_gzip(content: bytes, key: bytes) -> bytes:
    buffer = io.BytesIO()
    with crypto.EncryptingWriter(buffer, key) as writer:
        with gzip.GzipFile(fileobj=writer, mode="wb", mtime=0) as stream:
            stream.write(content)
    return buffer.getvalue()


def _content_id(content: bytes, *, encrypted: bool, key: bytes | None) -> str:
    hasher = crypto.content_hasher(encrypted=encrypted, key=key)
    hasher.update(content)
    return hasher.hexdigest()


def _fake_dump(content: bytes, progress: RecordingProgress | None = None):
    def dump(database, output_file, current_progress, *, encrypted, key):
        assert database == "appdb"
        if encrypted:
            output_file.write(_write_encrypted_gzip(content, key))
        else:
            output_file.write(_write_gzip(content))
        if progress is not None:
            progress.update("dumping", processed_bytes=len(content), total_bytes=None)
        current_progress.update("dumping", processed_bytes=len(content), total_bytes=None)
        return _content_id(content, encrypted=encrypted, key=key)

    return dump


def test_run_backup_uploads_new_dump(backup_env, monkeypatch):
    progress = RecordingProgress()
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    monkeypatch.setattr(operations, "_dump_to_file", _fake_dump(content, progress))

    result = operations.run_backup("appdb", progress)

    assert result.deduplicated is False
    assert result.content_id == digest
    assert result.key.startswith("appdb/appdb-")
    assert result.key.endswith(f"-{digest}.sql.gz")
    assert backup_env.uploaded == [result.key]
    assert not list(config.BACKUP_TEMP_DIR.iterdir())
    entry = schedules.get_schedules()["appdb"]
    assert entry["last_status"] == "success"
    assert entry["encrypt"] is False
    assert {"dumping", "comparing", "uploading", "pruning"} <= set(progress.phases())


def test_run_backup_skips_duplicate_upload(backup_env, monkeypatch):
    content = b"SELECT 1;\n"
    monkeypatch.setattr(operations, "_dump_to_file", _fake_dump(content))

    first = operations.run_backup("appdb", RecordingProgress())
    second = operations.run_backup("appdb", RecordingProgress())

    assert first.deduplicated is False
    assert second.deduplicated is True
    assert second.key == first.key
    assert backup_env.uploaded == [first.key]
    assert backup_env.deleted == []


def test_run_backup_uploads_changed_dump_and_prunes(backup_env, monkeypatch):
    schedules.save_schedule("appdb", 60, 1, False)
    dumps = iter([_fake_dump(b"SELECT 1;\n"), _fake_dump(b"SELECT 2;\n")])
    monkeypatch.setattr(operations, "_dump_to_file", lambda *args, **kwargs: next(dumps)(*args, **kwargs))

    first = operations.run_backup("appdb", RecordingProgress())
    second = operations.run_backup("appdb", RecordingProgress())

    assert second.deduplicated is False
    assert second.content_id != first.content_id
    assert len(backup_env.uploaded) == 2
    assert backup_env.deleted == [first.key]
    assert set(backup_env.objects) == {second.key}


def test_run_backup_failure_does_not_upload(backup_env, monkeypatch):
    def failing_dump(database, output_file, progress, *, encrypted, key):
        raise backup_errors.BackupError("pg_dump failed")

    monkeypatch.setattr(operations, "_dump_to_file", failing_dump)

    with pytest.raises(backup_errors.BackupError, match="pg_dump failed"):
        operations.run_backup("appdb", RecordingProgress())

    assert backup_env.uploaded == []
    assert not list(config.BACKUP_TEMP_DIR.iterdir())
    entry = schedules.get_schedules()["appdb"]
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
    monkeypatch.setattr(postgres, "_pg_env", lambda: {})
    monkeypatch.setattr(postgres.subprocess, "Popen", lambda command, **kwargs: captured.append(command) or FakeProcess())
    progress = RecordingProgress()
    output = tmp_path / "out.sql.gz"
    with output.open("wb") as handle:
        digest = postgres._dump_to_file(
            "appdb", handle, progress, encrypted=False, key=None
        )

    assert digest == hashlib.sha256(content).hexdigest()
    with gzip.open(output, "rb") as stream:
        assert stream.read() == content
    assert "--format=plain" in captured[0]
    assert "--no-owner" in captured[0]
    assert "--no-privileges" in captured[0]
    assert f"--restrict-key={postgres.BACKUP_RESTRICT_KEY}" in captured[0]
    assert "--dbname=appdb" in captured[0]
    assert ("dumping", len(content), None) in progress.updates


def test_dump_to_file_encrypts_stream_and_hashes_plain_sql(monkeypatch):
    content = b"-- dump\nSELECT 1;\n" * 200

    class FakeProcess:
        def __init__(self) -> None:
            self.stdout = io.BytesIO(content)
            self.returncode = None

        def wait(self):
            return 0

        def poll(self):
            return self.returncode

    monkeypatch.setattr(postgres, "_pg_env", lambda: {})
    monkeypatch.setattr(postgres.subprocess, "Popen", lambda *args, **kwargs: FakeProcess())
    output = io.BytesIO()
    content_id = postgres._dump_to_file(
        "appdb", output, RecordingProgress(), encrypted=True, key=TEST_KEY
    )

    assert content_id == _content_id(content, encrypted=True, key=TEST_KEY)
    reader = crypto.DecryptingReader(io.BytesIO(output.getvalue()), TEST_KEY)
    with gzip.GzipFile(fileobj=reader, mode="rb") as stream:
        assert stream.read() == content


def test_encrypted_backup_uploads_encrypted_object(backup_env, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", TEST_KEY)
    schedules.save_schedule("appdb", 60, 2, True)
    content = b"SELECT secret;\n"
    monkeypatch.setattr(operations, "_dump_to_file", _fake_dump(content))

    result = operations.run_backup("appdb", RecordingProgress())

    digest = _content_id(content, encrypted=True, key=TEST_KEY)
    assert result.content_id == digest
    assert result.key.endswith(f"-{digest}.sql.gz.enc")
    payload = backup_env.objects[result.key]
    assert not payload.startswith(b"\x1f\x8b")
    assert b"SELECT secret" not in payload
    reader = crypto.DecryptingReader(io.BytesIO(payload), TEST_KEY)
    with gzip.GzipFile(fileobj=reader, mode="rb") as stream:
        assert stream.read() == content


def test_missing_key_fails_encrypted_backup_without_plaintext_upload(backup_env, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", TEST_KEY)
    schedules.save_schedule("appdb", 60, 2, True)
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", None)
    monkeypatch.setattr(
        operations,
        "_dump_to_file",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not dump")),
    )

    with pytest.raises(backup_errors.BackupError, match="BACKUP_ENCRYPTION_KEY"):
        operations.run_backup("appdb", RecordingProgress())

    assert backup_env.uploaded == []
    entry = schedules.get_schedules()["appdb"]
    assert entry["last_status"] == "failed"
    assert "BACKUP_ENCRYPTION_KEY" in entry["last_error"]


def test_enabling_encryption_without_key_is_rejected(backup_env):
    with pytest.raises(backup_errors.BackupValidationError, match="BACKUP_ENCRYPTION_KEY"):
        schedules.save_schedule("otherdb", 60, 2, True)
    assert "otherdb" not in schedules.get_schedules()


def test_schedule_config_requires_explicit_encrypt(backup_env):
    config.BACKUP_SCHEDULES_PATH.write_text(
        json.dumps(
            {
                "appdb": {
                    "interval_minutes": 60,
                    "keep": 2,
                    "last_run_at": None,
                    "last_attempt_at": None,
                    "last_status": None,
                    "last_error": None,
                }
            }
        )
    )
    with pytest.raises(backup_errors.BackupConfigError, match="invalid encrypt"):
        schedules.get_schedules()


def test_switching_encryption_mode_never_deduplicates(backup_env, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", TEST_KEY)
    content = b"SELECT 1;\n"
    monkeypatch.setattr(operations, "_dump_to_file", _fake_dump(content))

    plain = operations.run_backup("appdb", RecordingProgress())
    schedules.save_schedule("appdb", 60, 2, True)
    encrypted = operations.run_backup("appdb", RecordingProgress())
    deduplicated = operations.run_backup("appdb", RecordingProgress())

    assert plain.key.endswith(".sql.gz")
    assert encrypted.key.endswith(".sql.gz.enc")
    assert encrypted.deduplicated is False
    assert deduplicated.deduplicated is True
    assert deduplicated.key == encrypted.key
    assert len(backup_env.uploaded) == 2


def test_validate_backup_key_accepts_both_formats_and_rejects_others():
    digest = "a" * 64
    plain_key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    encrypted_key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz.enc"
    assert storage.validate_backup_key("appdb", plain_key) == backup_errors.BackupKey("appdb", digest, False)
    assert storage.validate_backup_key("appdb", encrypted_key) == backup_errors.BackupKey("appdb", digest, True)

    invalid = [
        "appdb/appdb-20261220T183900Z.dump",
        f"other/appdb-20261220T183900123456Z-{digest}.sql.gz",
        f"appdb/appdb-20261220T183900123456Z-{'A' * 64}.sql.gz",
        f"appdb/../appdb-20261220T183900123456Z-{digest}.sql.gz",
        f"postgres/postgres-20261220T183900123456Z-{digest}.sql.gz",
    ]
    for value in invalid:
        with pytest.raises(backup_errors.BackupValidationError):
            storage.validate_backup_key("appdb", value)


def test_group_backups_reports_content_id_and_encrypted_flag(caplog):
    digest = "b" * 64
    contents = [
        {"Key": f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz.enc", "Size": 10, "LastModified": datetime(2026, 12, 20, 18, 39, tzinfo=timezone.utc)},
        {"Key": "appdb/appdb-20261220T183900Z.dump", "Size": 10},
        {"Key": "appdb/notes.txt", "Size": 10},
    ]
    with caplog.at_level("WARNING"):
        groups = storage._group_backups(contents)
    assert list(groups) == ["appdb"]
    assert groups["appdb"][0]["content_id"] == digest
    assert groups["appdb"][0]["encrypted"] is True
    assert "Ignoring unexpected object" in caplog.text


def test_download_and_verify_round_trip_and_mismatch(backup_env):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    backup_env.objects[key] = _write_gzip(content)
    output = io.BytesIO()

    restore._download_and_verify_backup(
        key,
        backup_errors.BackupKey("appdb", digest, False),
        None,
        output,
        RecordingProgress(),
    )

    assert output.getvalue() == content
    with pytest.raises(backup_errors.BackupError, match="integrity check failed"):
        restore._download_and_verify_backup(
            key,
            backup_errors.BackupKey("appdb", "c" * 64, False),
            None,
            io.BytesIO(),
            RecordingProgress(),
        )


def test_download_and_verify_decrypts_and_rejects_wrong_key(backup_env):
    content = b"SELECT secret;\n"
    digest = _content_id(content, encrypted=True, key=TEST_KEY)
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz.enc"
    backup_env.objects[key] = _write_encrypted_gzip(content, TEST_KEY)
    output = io.BytesIO()

    restore._download_and_verify_backup(
        key,
        backup_errors.BackupKey("appdb", digest, True),
        TEST_KEY,
        output,
        RecordingProgress(),
    )
    assert output.getvalue() == content

    with pytest.raises(backup_errors.BackupError, match="wrong BACKUP_ENCRYPTION_KEY"):
        restore._download_and_verify_backup(
            key,
            backup_errors.BackupKey("appdb", digest, True),
            OTHER_KEY,
            io.BytesIO(),
            RecordingProgress(),
        )


def test_restore_refuses_integrity_failure_before_touching_database(backup_env, monkeypatch):
    content = b"SELECT 1;\n"
    digest = hashlib.sha256(content).hexdigest()
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz"
    backup_env.objects[key] = _write_gzip(b"different")
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("db touched")))

    with pytest.raises(backup_errors.BackupError, match="integrity check failed"):
        restore.restore_backup("appdb", key, RecordingProgress())
    assert not list(config.BACKUP_TEMP_DIR.iterdir())


def test_restore_missing_key_fails_before_download(backup_env, monkeypatch):
    digest = _content_id(b"x", encrypted=True, key=TEST_KEY)
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz.enc"
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("db touched")))
    with pytest.raises(backup_errors.BackupValidationError, match="BACKUP_ENCRYPTION_KEY"):
        restore.restore_backup("appdb", key, RecordingProgress())


def test_restore_rejects_wrong_key_before_touching_database(backup_env, monkeypatch):
    content = b"SELECT secret;\n"
    digest = _content_id(content, encrypted=True, key=TEST_KEY)
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz.enc"
    backup_env.objects[key] = _write_encrypted_gzip(content, TEST_KEY)
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", OTHER_KEY)
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("db touched")))

    with pytest.raises(backup_errors.BackupError, match="wrong BACKUP_ENCRYPTION_KEY"):
        restore.restore_backup("appdb", key, RecordingProgress())
    assert not list(config.BACKUP_TEMP_DIR.iterdir())


def test_restore_decrypts_encrypted_backup_successfully(backup_env, monkeypatch):
    content = b"SELECT secret;\n"
    digest = _content_id(content, encrypted=True, key=TEST_KEY)
    key = f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz.enc"
    backup_env.objects[key] = _write_encrypted_gzip(content, TEST_KEY)
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", TEST_KEY)
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    captured: list[bytes] = []
    monkeypatch.setattr(restore, "_run_sql_restore", lambda database, path, progress: captured.append(path.read_bytes()))
    monkeypatch.setattr(
        restore.accounts, "restore_access", lambda database, previous_owner: None
    )
    monkeypatch.setattr(restore.pgbouncer, "sync", lambda: None)
    monkeypatch.setattr(restore.pgbouncer, "disable_database", lambda database: None)
    monkeypatch.setattr(restore.pgbouncer, "kill_database", lambda database: None)
    monkeypatch.setattr(restore.pgbouncer, "resume_database", lambda database: None)
    monkeypatch.setattr(restore.pgbouncer, "enable_database", lambda database: None)

    result = restore.restore_backup("appdb", key, RecordingProgress())

    assert result == key
    assert captured == [content]
    assert not list(config.BACKUP_TEMP_DIR.iterdir())
