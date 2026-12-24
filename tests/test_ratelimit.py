from backend import db
from backend.services import ratelimit


def test_check_allows_up_to_limit():
    assert ratelimit.check("k", 3, 60, now=0.0) is True
    assert ratelimit.check("k", 3, 60, now=0.1) is True
    assert ratelimit.check("k", 3, 60, now=0.2) is True
    assert ratelimit.check("k", 3, 60, now=0.3) is False


def test_check_window_expiry():
    assert ratelimit.check("w", 1, 10, now=0.0) is True
    assert ratelimit.check("w", 1, 10, now=5.0) is False
    assert ratelimit.check("w", 1, 10, now=10.0) is True


def test_check_keys_are_independent():
    assert ratelimit.check("a", 1, 60, now=0.0) is True
    assert ratelimit.check("a", 1, 60, now=0.1) is False
    assert ratelimit.check("b", 1, 60, now=0.1) is True


def test_login_is_limited_per_peer(client):
    body = {"username": "admin", "password": "wrong"}
    for _ in range(ratelimit.LOGIN_LIMIT):
        assert client.post("/api/auth/login", json=body).status_code == 401
    response = client.post("/api/auth/login", json=body)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_api_is_limited_per_session(client, monkeypatch):
    assert (
        client.post(
            "/api/auth/login", json={"username": "admin", "password": "admin"}
        ).status_code
        == 200
    )
    monkeypatch.setattr(db, "run", lambda *a, **k: [])
    for _ in range(ratelimit.API_LIMIT):
        assert client.get("/api/databases").status_code == 200
    response = client.get("/api/databases")
    assert response.status_code == 429


def test_config_and_health_are_not_limited(client):
    for _ in range(ratelimit.LOGIN_LIMIT + 1):
        assert client.get("/api/config").status_code == 200
        assert client.get("/health").status_code == 200
