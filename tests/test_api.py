from backend import db, pgbouncer

AUTH = ("admin", "admin")


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_auth_is_required(client):
    assert client.get("/api/databases").status_code == 401


def test_wrong_credentials_are_rejected(client):
    response = client.get("/api/databases", auth=("admin", "wrong"))
    assert response.status_code == 401


def test_system_databases_are_hidden(client, monkeypatch):
    monkeypatch.setattr(
        db,
        "run",
        lambda *args, **kwargs: [("appdb",), ("postgres",), ("pgmanager",)],
    )
    response = client.get("/api/databases", auth=AUTH)
    assert response.status_code == 200
    assert response.json() == [{"name": "appdb"}]


def test_invalid_database_name(client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    response = client.post(
        "/api/databases", json={"name": "bad name"}, auth=AUTH
    )
    assert response.status_code == 400


def test_protected_database_is_rejected(client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    response = client.post(
        "/api/databases", json={"name": "postgres"}, auth=AUTH
    )
    assert response.status_code == 400


def test_create_database(client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    monkeypatch.setattr(pgbouncer, "sync", lambda: None)

    response = client.post(
        "/api/databases", json={"name": "appdb"}, auth=AUTH
    )
    assert response.status_code == 201
    assert response.json() == {"name": "appdb"}
