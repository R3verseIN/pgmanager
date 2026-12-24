from __future__ import annotations

from pathlib import Path

import pytest
from psycopg2 import sql

from backend.services.backup import errors as backup_errors
from backend.services.backup import restore
from backend.services.backup.restore import _restore_into


def _render(query: object) -> str:
    if isinstance(query, str):
        return query
    if isinstance(query, sql.Composed):
        return "".join(_render(part) for part in query._wrapped)
    if isinstance(query, sql.Identifier):
        return ".".join('"' + part.replace('"', '""') + '"' for part in query._wrapped)
    if isinstance(query, sql.SQL):
        return query.string
    return str(query)


class FakeDatabase:
    def __init__(self, databases: list[str], sessions: dict[str, list[int]] | None = None):
        self.databases = {
            name: {"connlimit": -1} for name in databases
        }
        self.sessions = {name: list(ids) for name, ids in (sessions or {}).items()}
        self.calls: list[tuple] = []

    def run(self, query, params=None, **kwargs):
        text = _render(query)
        self.calls.append(("sql", text, params))
        if "SELECT 1 FROM pg_database WHERE datname = %s" in text:
            return [("1",)] if params[0] in self.databases else []
        if "SELECT pid FROM pg_stat_activity" in text:
            return [(pid,) for pid in self.sessions.get(params[0], [])]
        if "SELECT pg_terminate_backend(pid)" in text:
            self.sessions[params[0]] = []
            return []
        if text.startswith("CREATE DATABASE "):
            name = text.split('"')[1]
            limit = 0 if "CONNECTION LIMIT 0" in text else -1
            self.databases[name] = {"connlimit": limit}
            return []
        if text.startswith("ALTER DATABASE "):
            name = text.split('"')[1]
            if "CONNECTION LIMIT 0" in text:
                self.databases[name]["connlimit"] = 0
            elif "CONNECTION LIMIT -1" in text:
                self.databases[name]["connlimit"] = -1
            return []
        if text.startswith("DROP DATABASE "):
            name = text.split('"')[1]
            self.databases.pop(name, None)
            return []
        raise AssertionError(f"Unexpected SQL: {text}")


class RecordingProgress:
    def update(self, *args, **kwargs) -> None:
        pass


@pytest.fixture
def restore_env(tmp_path, monkeypatch):
    fake = FakeDatabase(["appdb"], sessions={"appdb": [101, 102]})
    events: list[tuple] = []
    captured: list[tuple[str, bytes]] = []

    monkeypatch.setattr(restore.db, "run", fake.run)
    monkeypatch.setattr(
        restore.pgbouncer,
        "disable_database",
        lambda database: events.append(("disable", database)),
    )
    monkeypatch.setattr(
        restore.pgbouncer,
        "kill_database",
        lambda database: events.append(("kill", database)),
    )
    monkeypatch.setattr(
        restore.pgbouncer,
        "resume_database",
        lambda database: events.append(("resume", database)),
    )
    monkeypatch.setattr(
        restore.pgbouncer,
        "enable_database",
        lambda database: events.append(("enable", database)),
    )
    monkeypatch.setattr(
        restore.pgbouncer,
        "sync",
        lambda: events.append(("sync",)),
    )
    monkeypatch.setattr(
        restore.accounts,
        "database_owner",
        lambda database: "pgmanager",
    )
    monkeypatch.setattr(
        restore.accounts,
        "restore_access",
        lambda database, previous_owner: events.append(("regrant", database)),
    )
    monkeypatch.setattr(
        restore,
        "_run_sql_restore",
        lambda database, path, progress: captured.append(
            (database, path.read_bytes())
        ),
    )
    artifact = tmp_path / "restore.sql"
    artifact.write_bytes(b"SELECT 1;\n")
    return fake, events, captured, artifact


def _insert_sql(fake: FakeDatabase) -> list[str]:
    return [call[1] for call in fake.calls if call[0] == "sql"]


def test_restore_as_new_clone_creates_target_and_leaves_source_untouched(restore_env):
    fake, events, captured, artifact = restore_env

    _restore_into(
        "appdb",
        "clone",
        "appdb/backup",
        artifact,
        RecordingProgress(),
        replace_existing=False,
    )

    assert "appdb" in fake.databases
    assert fake.sessions["appdb"] == [101, 102]
    assert fake.databases["appdb"]["connlimit"] == -1
    assert fake.databases["clone"] == {"connlimit": -1}
    assert captured == [("clone", b"SELECT 1;\n")]
    assert events == [
        ("disable", "clone"),
        ("kill", "clone"),
        ("resume", "clone"),
        ("enable", "clone"),
    ]
    sql_calls = _insert_sql(fake)
    assert any("CREATE DATABASE" in text and "CONNECTION LIMIT 0" in text for text in sql_calls)
    assert not any("DROP DATABASE" in text for text in sql_calls)
    assert not any("pg_terminate_backend" in text for text in sql_calls)
    assert not any(event[0] in ("regrant", "sync") for event in events)


def test_restore_as_new_failure_drops_partial_target(restore_env, monkeypatch):
    fake, events, _, artifact = restore_env
    monkeypatch.setattr(
        restore,
        "_run_sql_restore",
        lambda database, path, progress: (_ for _ in ()).throw(
            backup_errors.BackupError("psql failed")
        ),
    )

    with pytest.raises(backup_errors.BackupError, match="psql failed"):
        _restore_into(
            "appdb",
            "clone",
            "appdb/backup",
            artifact,
            RecordingProgress(),
            replace_existing=False,
        )

    assert "appdb" in fake.databases
    assert "clone" not in fake.databases
    assert ("enable", "clone") in events
    assert not any(event[0] in ("regrant", "sync") for event in events)


def test_overwrite_restore_blocks_kills_and_releases_target(restore_env):
    fake, events, captured, artifact = restore_env

    _restore_into(
        "appdb",
        "appdb",
        "appdb/backup",
        artifact,
        RecordingProgress(),
        replace_existing=True,
    )

    assert fake.sessions["appdb"] == []
    assert fake.databases["appdb"] == {"connlimit": -1}
    assert captured == [("appdb", b"SELECT 1;\n")]
    sql_calls = _insert_sql(fake)
    assert sum("pg_terminate_backend" in text for text in sql_calls) == 1
    assert sum("CONNECTION LIMIT 0" in text for text in sql_calls) == 2
    assert sum("CONNECTION LIMIT -1" in text for text in sql_calls) == 1
    assert any("DROP DATABASE" in text for text in sql_calls)
    assert any("CREATE DATABASE" in text and "CONNECTION LIMIT 0" in text for text in sql_calls)
    assert events == [
        ("disable", "appdb"),
        ("kill", "appdb"),
        ("regrant", "appdb"),
        ("sync",),
        ("resume", "appdb"),
        ("enable", "appdb"),
    ]


def test_overwrite_failure_releases_connections_and_reports_error(restore_env, monkeypatch):
    fake, events, _, artifact = restore_env
    monkeypatch.setattr(
        restore,
        "_run_sql_restore",
        lambda database, path, progress: (_ for _ in ()).throw(
            backup_errors.BackupError("psql failed")
        ),
    )

    with pytest.raises(backup_errors.BackupError, match="psql failed"):
        _restore_into(
            "appdb",
            "appdb",
            "appdb/backup",
            artifact,
            RecordingProgress(),
            replace_existing=True,
        )

    assert fake.databases["appdb"] == {"connlimit": -1}
    assert ("enable", "appdb") in events
    assert not any(event[0] == "regrant" for event in events)


def test_clone_preflight_rejects_same_name_and_existing_target(monkeypatch):
    with pytest.raises(backup_errors.BackupValidationError, match="must be different"):
        restore._prepare_clone("appdb", "key", "appdb")

    key = "appdb/appdb-20261220T183900123456Z-" + "a" * 64 + ".sql.gz"
    monkeypatch.setattr(
        restore,
        "_prepare_restore",
        lambda database, backup_key: (
            backup_errors.BackupKey(database, "a" * 64, False),
            None,
        ),
    )
    monkeypatch.setattr(restore.gate, "database_exists", lambda database: True)
    with pytest.raises(backup_errors.BackupConflictError, match="already exists"):
        restore._prepare_clone("appdb", key, "clone")
