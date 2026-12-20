import time

import pytest

from backend import db, main, pgbouncer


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
    assert body["enable_cloudflared"] is False
    assert body["enable_network"] is True
    assert body["cloudflared_host"] is None


def test_auth_is_required(client):
    assert client.get("/api/databases").status_code == 401
    assert client.get("/api/auth/session").status_code == 401


def test_wrong_credentials_are_rejected(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid credentials"}
    assert main.SESSION_COOKIE not in response.cookies


def test_login_sets_httponly_cookie(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    cookie = response.cookies[main.SESSION_COOKIE]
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
    token = client.cookies.get(main.SESSION_COOKIE)
    assert token

    response = client.post("/api/auth/logout")
    assert response.status_code == 200
    assert response.json() == {"ok": True}

    assert client.get("/api/auth/session").status_code == 401

    replayed = client.get(
        "/api/auth/session", headers={"Cookie": f"{main.SESSION_COOKIE}={token}"}
    )
    assert replayed.status_code == 401


def test_expired_session_is_rejected(authed_client):
    token = authed_client.cookies.get(main.SESSION_COOKIE)
    assert token in main._sessions
    main._sessions[token] = time.monotonic() - 1

    assert authed_client.get("/api/auth/session").status_code == 401
    assert token not in main._sessions


def test_spa_is_served_without_auth(client):
    response = client.get("/")
    assert response.status_code == 200


def test_system_databases_are_hidden(authed_client, monkeypatch):
    monkeypatch.setattr(
        db,
        "run",
        lambda *args, **kwargs: [("appdb",), ("postgres",), ("pgmanager",)],
    )
    response = authed_client.get("/api/databases")
    assert response.status_code == 200
    assert response.json() == [{"name": "appdb"}]


def test_invalid_database_name(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    response = authed_client.post("/api/databases", json={"name": "bad name"})
    assert response.status_code == 400


def test_protected_database_is_rejected(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    response = authed_client.post("/api/databases", json={"name": "postgres"})
    assert response.status_code == 400


def test_create_database(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    monkeypatch.setattr(pgbouncer, "sync", lambda *args, **kwargs: None)

    response = authed_client.post("/api/databases", json={"name": "appdb"})
    assert response.status_code == 201
    assert response.json() == {"name": "appdb"}


def test_delete_database_removes_linked_accounts(authed_client, monkeypatch):
    calls: list[tuple] = []

    def fake_run(query, params=None, **kwargs):
        calls.append((query, params, kwargs))
        text = str(query)
        if "SELECT 1 FROM pg_database" in text:
            return [("1",)]
        if "managed_users WHERE database_name" in text:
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
