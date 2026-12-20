import os
import time
import uuid

import psycopg2
import pytest

from conftest import APIClient


def unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def test_health_is_public(anonymous):
    response = anonymous.get(os.environ["PGMANAGER_URL"].rstrip("/") + "/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_auth_is_required(anonymous):
    response = anonymous.get(os.environ["PGMANAGER_URL"].rstrip("/") + "/api/databases")
    assert response.status_code == 401


def test_create_and_delete_database(api: APIClient):
    name = unique("db")
    assert api.post("/api/databases", {"name": name}).status_code == 201
    assert name in [item["name"] for item in api.get("/api/databases").json()]

    assert api.delete(f"/api/databases/{name}").status_code == 200
    assert name not in [item["name"] for item in api.get("/api/databases").json()]


def test_duplicate_database_is_conflict(api: APIClient):
    name = unique("db")
    assert api.post("/api/databases", {"name": name}).status_code == 201
    try:
        assert api.post("/api/databases", {"name": name}).status_code == 409
    finally:
        assert api.delete(f"/api/databases/{name}").status_code == 200


def test_system_database_is_protected(api: APIClient):
    assert api.delete("/api/databases/postgres").status_code == 400


def test_user_connects_through_pgbouncer(api: APIClient):
    database = unique("db")
    username = unique("usr")
    password = "secret123"

    assert api.post("/api/databases", {"name": database}).status_code == 201
    try:
        response = api.post(
            "/api/users",
            {"username": username, "password": password, "database": database},
        )
        assert response.status_code == 201, response.text
        assert username in [item["username"] for item in api.get("/api/users").json()]

        deadline = time.monotonic() + 20
        last_error: BaseException | None = None
        while time.monotonic() < deadline:
            try:
                connection = psycopg2.connect(
                    host="pgbouncer",
                    port=6432,
                    dbname=database,
                    user=username,
                    password=password,
                    connect_timeout=3,
                )
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    assert cursor.fetchone() == (1,)
                connection.close()
                break
            except psycopg2.Error as exc:
                last_error = exc
                time.sleep(1)
        else:
            pytest.fail(f"PgBouncer never accepted the new user: {last_error}")
    finally:
        assert api.delete(f"/api/users/{username}").status_code == 200
        assert api.delete(f"/api/databases/{database}").status_code == 200


def test_http_routes_through_haproxy(anonymous):
    response = anonymous.get("http://haproxy:8081/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_user_connects_through_haproxy(api: APIClient):
    database = unique("db")
    username = unique("usr")
    password = "secret123"

    assert api.post("/api/databases", {"name": database}).status_code == 201
    try:
        response = api.post(
            "/api/users",
            {"username": username, "password": password, "database": database},
        )
        assert response.status_code == 201, response.text

        deadline = time.monotonic() + 20
        last_error: BaseException | None = None
        while time.monotonic() < deadline:
            try:
                connection = psycopg2.connect(
                    host="haproxy",
                    port=8081,
                    dbname=database,
                    user=username,
                    password=password,
                    connect_timeout=3,
                )
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    assert cursor.fetchone() == (1,)
                connection.close()
                break
            except psycopg2.Error as exc:
                last_error = exc
                time.sleep(1)
        else:
            pytest.fail(f"HAProxy never routed Postgres traffic: {last_error}")
    finally:
        assert api.delete(f"/api/users/{username}").status_code == 200
        assert api.delete(f"/api/databases/{database}").status_code == 200
