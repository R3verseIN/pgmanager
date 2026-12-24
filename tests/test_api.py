import threading
import time
from datetime import datetime, timezone

import pytest

from backend import auth, config, db
from backend.services import accounts, jobs, pgbouncer
from backend.services.backup import errors as backup_errors
from backend.services.backup import operations, restore, schedules, storage


@pytest.fixture
def authed_client(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    assert response.status_code == 200
    return client


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_config_exposes_enabled_paths(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    body = response.json()
    assert body["enable_lan"] is True
    assert body["enable_internal"] is False
    assert body["enable_cloudflared"] is False
    assert body["enable_network"] is True
    assert body["cloudflared_host"] == ""


def test_auth_is_required(client):
    assert client.get("/api/databases").status_code == 401
    assert client.get("/api/auth/session").status_code == 401


def test_wrong_credentials_are_rejected(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid credentials"}
    assert auth.SESSION_COOKIE not in response.cookies


def test_empty_credentials_are_rejected_by_backend(client):
    response = client.post(
        "/api/auth/login", json={"username": "", "password": ""}
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "Username and password are required"}


def test_login_sets_httponly_cookie(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    cookie = response.cookies[auth.SESSION_COOKIE]
    assert cookie
    set_cookie = response.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "SameSite=strict" in set_cookie

    session = client.get("/api/auth/session")
    assert session.status_code == 200
    assert session.json() == {"ok": True}


def test_logout_invalidates_session(client):
    client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    token = client.cookies.get(auth.SESSION_COOKIE)
    assert token

    response = client.post("/api/auth/logout")
    assert response.status_code == 200
    assert response.json() == {"ok": True}

    assert client.get("/api/auth/session").status_code == 401

    replayed = client.get(
        "/api/auth/session", headers={"Cookie": f"{auth.SESSION_COOKIE}={token}"}
    )
    assert replayed.status_code == 401


def test_expired_session_is_rejected(authed_client):
    token = authed_client.cookies.get(auth.SESSION_COOKIE)
    assert token in auth._sessions
    auth._sessions[token] = time.monotonic() - 1

    assert authed_client.get("/api/auth/session").status_code == 401
    assert token not in auth._sessions


def test_spa_is_served_without_auth(client):
    response = client.get("/")
    assert response.status_code == 200


def test_system_databases_are_hidden(authed_client, monkeypatch):
    monkeypatch.setattr(
        db,
        "run",
        lambda *args, **kwargs: [
            ("appdb", 4096, 2),
            ("postgres", 8192, 0),
            ("pgmanager", 16384, 3),
        ],
    )
    response = authed_client.get("/api/databases")
    assert response.status_code == 200
    assert response.json() == [
        {"name": "appdb", "size_bytes": 4096, "connections": 2}
    ]


def test_invalid_database_name(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    response = authed_client.post("/api/databases", json={"name": "bad name"})
    assert response.status_code == 400


def test_protected_database_is_rejected(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    response = authed_client.post("/api/databases", json={"name": "postgres"})
    assert response.status_code == 400


def test_create_database(authed_client, monkeypatch):
    def fake_run(query, params=None, **kwargs):
        text = str(query)
        if "SELECT 1 FROM pg_database" in text:
            return []
        if "pg_database_size" in text:
            return [("appdb", 8192, 0)]
        return []

    monkeypatch.setattr(db, "run", fake_run)
    monkeypatch.setattr(pgbouncer, "sync", lambda *args, **kwargs: None)

    response = authed_client.post("/api/databases", json={"name": "appdb"})
    assert response.status_code == 201
    assert response.json() == {
        "name": "appdb",
        "size_bytes": 8192,
        "connections": 0,
    }


def test_delete_database_removes_linked_accounts(authed_client, monkeypatch):
    calls: list[tuple] = []

    def fake_run(query, params=None, **kwargs):
        calls.append((query, params, kwargs))
        text = str(query)
        if "SELECT 1 FROM pg_database" in text:
            return [("1",)]
        if "managed_users" in text and "u.database_name" in text:
            return [("appuser",)]
        return []

    monkeypatch.setattr(db, "run", fake_run)
    monkeypatch.setattr(pgbouncer, "sync", lambda *args, **kwargs: None)

    response = authed_client.delete("/api/databases/appdb")
    assert response.status_code == 200
    assert response.json() == {"ok": True}

    texts = [str(c[0]) for c in calls]
    assert any("DROP DATABASE" in t for t in texts)
    assert any("DROP ROLE IF EXISTS" in t for t in texts)
    assert any(
        "DELETE FROM managed_users" in t and params == ("appdb",)
        for t, params, _ in calls
    )


def test_reset_password_requires_auth(client):
    response = client.patch(
        "/api/users/alice/password", json={"password": "new-secret"}
    )
    assert response.status_code == 401


def test_reset_password_rejects_empty_password(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [("1",)])
    response = authed_client.patch(
        "/api/users/alice/password", json={"password": ""}
    )
    assert response.status_code == 400


def test_reset_password_unknown_user(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    response = authed_client.patch(
        "/api/users/alice/password", json={"password": "new-secret"}
    )
    assert response.status_code == 404


def test_reset_password_success(authed_client, monkeypatch):
    calls: list[tuple] = []

    def fake_run(query, params=None, **kwargs):
        calls.append((str(query), params))
        if "managed_users WHERE username" in str(query):
            return [("1",)]
        return []

    monkeypatch.setattr(db, "run", fake_run)

    response = authed_client.patch(
        "/api/users/alice/password", json={"password": "new-secret"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert any("ALTER ROLE" in t and "new-secret" in t for t, _ in calls)


_APP_HASH_A = "a" * 64
_APP_HASH_B = "b" * 64
_OTHER_HASH = "c" * 64


def _fake_s3_backups() -> list[dict]:
    return [
        {
            "Key": f"appdb/appdb-20261220T183900000000Z-{_APP_HASH_A}.sql.gz",
            "Size": 100,
            "LastModified": datetime(2026, 12, 20, 18, 39, tzinfo=timezone.utc),
        },
        {
            "Key": f"appdb/appdb-20261219T183900000000Z-{_APP_HASH_B}.sql.gz",
            "Size": 50,
            "LastModified": datetime(2026, 12, 19, 18, 39, tzinfo=timezone.utc),
        },
        {
            "Key": f"other/other-20261220T170000000000Z-{_OTHER_HASH}.sql.gz",
            "Size": 30,
            "LastModified": datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc),
        },
        {
            "Key": "appdb/notes.txt",
            "Size": 5,
            "LastModified": datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc),
        },
    ]


def test_backup_databases_returns_summaries(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(storage, "_s3_client", lambda: object())
    monkeypatch.setattr(
        storage,
        "_list_objects",
        lambda client, prefix=None: _fake_s3_backups(),
    )

    response = authed_client.get("/api/backups")

    assert response.status_code == 200
    assert response.json() == [
        {
            "database": "appdb",
            "backup_count": 2,
            "latest_backup_at": "2026-12-20T18:39:00Z",
            "total_size_bytes": 150,
        },
        {
            "database": "other",
            "backup_count": 1,
            "latest_backup_at": "2026-12-20T17:00:00Z",
            "total_size_bytes": 30,
        },
    ]


def test_database_backups_uses_database_prefix(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(storage, "_s3_client", lambda: object())
    prefixes: list[str | None] = []

    def fake_list(client, prefix=None):
        prefixes.append(prefix)
        return _fake_s3_backups()

    monkeypatch.setattr(storage, "_list_objects", fake_list)

    response = authed_client.get("/api/backups/appdb")

    assert response.status_code == 200
    assert prefixes == ["appdb/"]
    body = response.json()
    assert body["database"] == "appdb"
    assert [item["filename"] for item in body["backups"]] == [
        f"appdb-20261220T183900000000Z-{_APP_HASH_A}.sql.gz",
        f"appdb-20261219T183900000000Z-{_APP_HASH_B}.sql.gz",
    ]
    assert [item["content_id"] for item in body["backups"]] == [
        _APP_HASH_A,
        _APP_HASH_B,
    ]


def test_database_backups_not_found(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(storage, "_s3_client", lambda: object())
    monkeypatch.setattr(
        storage,
        "_list_objects",
        lambda client, prefix=None: _fake_s3_backups(),
    )

    response = authed_client.get("/api/backups/missing")

    assert response.status_code == 404
    assert "missing" in response.json()["detail"]


def test_database_backups_rejects_protected_database(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)

    response = authed_client.get("/api/backups/postgres")

    assert response.status_code == 400


def test_backups_disabled(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", False)

    response = authed_client.get("/api/backups")

    assert response.status_code == 503


def test_backup_config_reports_encryption_availability(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", bytes.fromhex("11" * 32))
    monkeypatch.setattr(schedules, "get_schedules", lambda: {})

    response = authed_client.get("/api/backups/config")

    assert response.status_code == 200
    assert response.json() == {
        "enabled": True,
        "encryption_available": True,
        "schedules": {},
    }


def test_restore_encrypted_backup_without_key_returns_400(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(config, "BACKUP_ENCRYPTION_KEY", None)
    key = f"appdb/appdb-20261220T183900123456Z-{'a' * 64}.sql.gz.enc"

    response = authed_client.post(
        "/api/backups/restore",
        json={"database": "appdb", "key": key},
    )

    assert response.status_code == 400
    assert "BACKUP_ENCRYPTION_KEY" in response.json()["detail"]


def test_backup_schedule_validation_returns_readable_detail(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)

    response = authed_client.put(
        "/api/backups/schedules/appdb",
        json={"interval_minutes": 0, "keep": 1, "encrypt": False},
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Backup interval must be a whole number of at least 1 minute"
    }

    response = authed_client.put(
        "/api/backups/schedules/appdb",
        json={"interval_minutes": 5, "keep": 0, "encrypt": False},
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Backups to keep must be a whole number of at least 1"
    }


def _wait_job(client, job_id: str, timeout: float = 2.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/backups/jobs/{job_id}")
        assert response.status_code == 200
        body = response.json()
        if body["status"] in ("succeeded", "failed"):
            return body
        time.sleep(0.01)
    pytest.fail(f"Job {job_id} did not finish")


def test_run_backup_returns_job_with_deduplicated_result(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(jobs, "manager", jobs.JobManager(max_workers=1))
    monkeypatch.setattr(
        schedules, "get_schedules", lambda: {"appdb": {"keep": 2, "encrypt": False}}
    )
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [("1",)])
    digest = "a" * 64
    monkeypatch.setattr(
        operations,
        "run_backup",
        lambda database, progress: backup_errors.BackupResult(
            key=f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz",
            content_id=digest,
            deduplicated=True,
        ),
    )

    response = authed_client.post("/api/backups/schedules/appdb/run")

    assert response.status_code == 202
    created = response.json()
    assert created["kind"] == "backup"
    assert created["database"] == "appdb"
    finished = _wait_job(authed_client, created["id"])
    assert finished["status"] == "succeeded"
    assert finished["result"] == {
        "key": f"appdb/appdb-20261220T183900123456Z-{digest}.sql.gz",
        "content_id": digest,
        "deduplicated": True,
        "target_database": None,
    }
    active = authed_client.get(
        "/api/backups/jobs", params={"database": "appdb", "active": "true"}
    )
    assert active.status_code == 200
    assert active.json() == []


def test_run_backup_conflict_returns_409(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(jobs, "manager", jobs.JobManager(max_workers=1))
    monkeypatch.setattr(
        schedules, "get_schedules", lambda: {"appdb": {"keep": 2, "encrypt": False}}
    )
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [("1",)])
    gate = threading.Event()
    monkeypatch.setattr(
        operations,
        "run_backup",
        lambda database, progress: gate.wait(timeout=5) and backup_errors.BackupResult(
            key="appdb/appdb-20261220T183900123456Z-" + "a" * 64 + ".sql.gz",
            content_id="a" * 64,
            deduplicated=False,
        ),
    )
    accepted = authed_client.post("/api/backups/schedules/appdb/run")
    assert accepted.status_code == 202
    try:
        conflict = authed_client.post("/api/backups/schedules/appdb/run")
        assert conflict.status_code == 409
        assert "already active" in conflict.json()["detail"]
    finally:
        gate.set()
        _wait_job(authed_client, accepted.json()["id"])


def test_restore_returns_job_result(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(jobs, "manager", jobs.JobManager(max_workers=1))
    key = f"appdb/appdb-20261220T183900123456Z-{'a' * 64}.sql.gz"
    monkeypatch.setattr(
        restore,
        "_restore_prepared",
        lambda *args, **kwargs: args[2],
    )

    response = authed_client.post(
        "/api/backups/restore",
        json={"database": "appdb", "key": key},
    )

    assert response.status_code == 202
    finished = _wait_job(authed_client, response.json()["id"])
    assert finished["status"] == "succeeded"
    assert finished["result"] == {
        "key": key,
        "content_id": None,
        "deduplicated": None,
        "target_database": "appdb",
    }


def test_job_not_found_returns_404(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(jobs, "manager", jobs.JobManager(max_workers=1))

    response = authed_client.get("/api/backups/jobs/missing")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"]


def test_restore_rejects_legacy_backup_key(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)

    response = authed_client.post(
        "/api/backups/restore",
        json={
            "database": "appdb",
            "key": "appdb/appdb-20261220T183900Z.dump",
        },
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    "database", ["postgres", "template0", "template1", "pgmanager"]
)
def test_create_user_rejects_protected_database(authed_client, monkeypatch, database):
    calls: list[tuple] = []
    monkeypatch.setattr(
        db, "run", lambda *args, **kwargs: calls.append((args, kwargs)) or []
    )

    response = authed_client.post(
        "/api/users",
        json={
            "username": "alice",
            "password": "secret",
            "database": database,
            "account_type": "app",
        },
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Database is protected"}
    assert calls == []


def test_list_users_reports_owner(authed_client, monkeypatch):
    def fake_run(query, params=None, **kwargs):
        assert "pg_database" in str(query)
        return [
            ("alice", "appdb", "full", True),
            ("bob", "appdb", "full", False),
            ("carol", "appdb", "app", False),
        ]

    monkeypatch.setattr(db, "run", fake_run)

    response = authed_client.get("/api/users")

    assert response.status_code == 200
    assert response.json() == [
        {"username": "alice", "database": "appdb", "account_type": "full", "is_owner": True},
        {"username": "bob", "database": "appdb", "account_type": "full", "is_owner": False},
        {"username": "carol", "database": "appdb", "account_type": "app", "is_owner": False},
    ]


def test_create_user_allows_second_full_account(authed_client, monkeypatch):
    calls: list[str] = []
    synced: list[str] = []

    def fake_run(query, params=None, **kwargs):
        text = str(query)
        calls.append(text)
        if "SELECT 1 FROM pg_database" in text:
            return [("1",)]
        if "SELECT 1 FROM pg_roles" in text:
            return []
        return []

    monkeypatch.setattr(db, "run", fake_run)
    monkeypatch.setattr(accounts, "sync_database", lambda database: synced.append(database))
    monkeypatch.setattr(accounts, "database_owner", lambda database: "alice")
    monkeypatch.setattr(pgbouncer, "sync", lambda: None)

    response = authed_client.post(
        "/api/users",
        json={
            "username": "bob",
            "password": "secret",
            "database": "appdb",
            "account_type": "full",
        },
    )

    assert response.status_code == 201
    assert response.json()["is_owner"] is False
    assert synced == ["appdb"]
    assert any("INSERT INTO managed_users" in text for text in calls)


def test_make_full_access_allows_existing_owner(authed_client, monkeypatch):
    calls: list[str] = []
    synced: list[str] = []

    def fake_run(query, params=None, **kwargs):
        text = str(query)
        calls.append(text)
        if "SELECT database_name, account_type FROM managed_users" in text:
            return [("appdb", "app")]
        return []

    monkeypatch.setattr(db, "run", fake_run)
    monkeypatch.setattr(accounts, "sync_database", lambda database: synced.append(database))
    monkeypatch.setattr(accounts, "database_owner", lambda database: "alice")

    response = authed_client.patch(
        "/api/users/bob/access", json={"account_type": "full"}
    )

    assert response.status_code == 200
    assert response.json()["is_owner"] is False
    assert synced == ["appdb"]
    assert any(
        "UPDATE managed_users SET account_type = 'full'" in text
        for text in calls
    )


def test_make_full_access_rejects_protected_database(authed_client, monkeypatch):
    calls: list[tuple] = []

    def fake_run(query, params=None, **kwargs):
        calls.append((str(query), params, kwargs))
        if "SELECT database_name, account_type FROM managed_users" in str(query):
            return [("pgmanager", "app")]
        return []

    monkeypatch.setattr(db, "run", fake_run)

    response = authed_client.patch(
        "/api/users/alice/access", json={"account_type": "full"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Database is protected"}
    assert not any("ALTER DATABASE" in t or "UPDATE managed_users" in t for t, _, _ in calls)


def test_restore_as_new_returns_job_with_target(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(jobs, "manager", jobs.JobManager(max_workers=1))
    key = f"appdb/appdb-20261220T183900123456Z-{'a' * 64}.sql.gz"
    monkeypatch.setattr(
        restore.gate,
        "ensure_target_available",
        lambda target: None,
    )
    monkeypatch.setattr(restore, "_restore_prepared", lambda *args, **kwargs: key)

    response = authed_client.post(
        "/api/backups/restore-new",
        json={
            "source_database": "appdb",
            "key": key,
            "target_database": "clone",
        },
    )

    assert response.status_code == 202
    finished = _wait_job(authed_client, response.json()["id"])
    assert finished["status"] == "succeeded"
    assert finished["result"] == {
        "key": key,
        "content_id": None,
        "deduplicated": None,
        "target_database": "clone",
    }


def test_restore_as_new_existing_target_returns_409(authed_client, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    key = f"appdb/appdb-20261220T183900123456Z-{'a' * 64}.sql.gz"
    monkeypatch.setattr(restore.gate, "database_exists", lambda database: True)

    response = authed_client.post(
        "/api/backups/restore-new",
        json={
            "source_database": "appdb",
            "key": key,
            "target_database": "clone",
        },
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Database 'clone' already exists"}
