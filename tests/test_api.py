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
