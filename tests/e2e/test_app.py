import os
import time
import uuid
from urllib.parse import urlencode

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
            {"username": username, "password": password, "database": database, "account_type": "app"},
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
                    sslmode="require",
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


def test_new_user_can_create_tables(api: APIClient):
    database = unique("db")
    username = unique("usr")
    password = "secret123"

    assert api.post("/api/databases", {"name": database}).status_code == 201
    try:
        response = api.post(
            "/api/users",
            {"username": username, "password": password, "database": database, "account_type": "app"},
        )
        assert response.status_code == 201, response.text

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
                    sslmode="require",
                )
                with connection.cursor() as cursor:
                    cursor.execute("CREATE TABLE migration_probe (id serial PRIMARY KEY)")
                    cursor.execute("INSERT INTO migration_probe DEFAULT VALUES")
                    cursor.execute("SELECT count(*) FROM migration_probe")
                    assert cursor.fetchone() == (1,)
                connection.close()
                break
            except psycopg2.Error as exc:
                last_error = exc
                time.sleep(1)
        else:
            pytest.fail(f"Created user cannot create tables: {last_error}")
    finally:
        assert api.delete(f"/api/users/{username}").status_code == 200
        assert api.delete(f"/api/databases/{database}").status_code == 200


def test_full_accounts_share_ownership_and_promote_on_delete(api: APIClient):
    database = unique("db")
    owner = unique("owner")
    member = unique("member")
    password = "secret123"

    def connect_as(username: str):
        deadline = time.monotonic() + 20
        last_error: BaseException | None = None
        while time.monotonic() < deadline:
            try:
                return psycopg2.connect(
                    host="pgbouncer",
                    port=6432,
                    dbname=database,
                    user=username,
                    password=password,
                    connect_timeout=3,
                    sslmode="require",
                )
            except psycopg2.Error as exc:
                last_error = exc
                time.sleep(1)
        pytest.fail(f"PgBouncer never accepted {username}: {last_error}")

    assert api.post("/api/databases", {"name": database}).status_code == 201
    try:
        for username in (owner, member):
            response = api.post(
                "/api/users",
                {
                    "username": username,
                    "password": password,
                    "database": database,
                    "account_type": "full",
                },
            )
            assert response.status_code == 201, response.text

        users = {item["username"]: item for item in api.get("/api/users").json()}
        assert users[owner]["is_owner"] is True
        assert users[member]["is_owner"] is False

        connection = connect_as(owner)
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE owner_probe (id integer)")
        connection.commit()
        connection.close()

        connection = connect_as(member)
        with connection.cursor() as cursor:
            cursor.execute("ALTER TABLE owner_probe ADD COLUMN note text")
            cursor.execute("INSERT INTO owner_probe (id) VALUES (1)")
            cursor.execute("SELECT count(*) FROM owner_probe")
            assert cursor.fetchone() == (1,)
            cursor.execute("DROP TABLE owner_probe")
        connection.commit()
        connection.close()

        assert api.delete(f"/api/users/{owner}").status_code == 200
        users = {item["username"]: item for item in api.get("/api/users").json()}
        assert users[member]["is_owner"] is True

        connection = connect_as(member)
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE promoted_probe (id integer)")
            cursor.execute("DROP TABLE promoted_probe")
        connection.commit()
        connection.close()
    finally:
        for username in (owner, member):
            api.delete(f"/api/users/{username}")
        api.delete(f"/api/databases/{database}")


def test_table_preview_lists_tables_and_reads_rows(api: APIClient):
    database = unique("db")
    username = unique("usr")
    password = "secret123"

    assert api.post("/api/databases", {"name": database}).status_code == 201
    try:
        response = api.post(
            "/api/users",
            {"username": username, "password": password, "database": database, "account_type": "app"},
        )
        assert response.status_code == 201, response.text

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
                    sslmode="require",
                )
                with connection.cursor() as cursor:
                    cursor.execute(
                        'CREATE TABLE "weird table" '
                        "(id integer PRIMARY KEY, note text)"
                    )
                    cursor.execute(
                        'INSERT INTO "weird table" VALUES (1, NULL), (2, %s)',
                        ("x" * 600,),
                    )
                    cursor.execute(
                        'CREATE VIEW note_view AS SELECT id FROM "weird table"'
                    )
                connection.commit()
                connection.close()
                break
            except psycopg2.Error as exc:
                last_error = exc
                time.sleep(1)
        else:
            pytest.fail(f"Could not prepare preview table: {last_error}")

        catalog = api.get(f"/api/databases/{database}/tables")
        assert catalog.status_code == 200, catalog.text
        public_tables = {
            table["name"]: table
            for schema in catalog.json()["schemas"]
            if schema["name"] == "public"
            for table in schema["tables"]
        }
        assert "weird table" in public_tables
        assert public_tables["weird table"]["column_count"] == 2
        assert "note_view" not in public_tables

        query = urlencode({"schema": "public", "table": "weird table"})
        preview = api.get(f"/api/databases/{database}/table?{query}")
        assert preview.status_code == 200, preview.text
        body = preview.json()
        assert body["columns"] == [
            {"name": "id", "type": "integer"},
            {"name": "note", "type": "text"},
        ]
        assert body["rows"] == [["1", None], ["2", "x" * 500]]
        assert body["has_more"] is False
        assert body["truncated"] is True
    finally:
        assert api.delete(f"/api/users/{username}").status_code == 200
        assert api.delete(f"/api/databases/{database}").status_code == 200


def test_https_routes_through_haproxy(anonymous):
    response = anonymous.get("https://haproxy:8081/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_reset_password_requires_new_credentials(api: APIClient):
    database = unique("db")
    username = unique("usr")
    old_password = "old-secret123"
    new_password = "new-secret456"

    assert api.post("/api/databases", {"name": database}).status_code == 201
    try:
        response = api.post(
            "/api/users",
            {"username": username, "password": old_password, "database": database, "account_type": "app"},
        )
        assert response.status_code == 201, response.text

        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                connection = psycopg2.connect(
                    host="haproxy",
                    port=8081,
                    dbname=database,
                    user=username,
                    password=old_password,
                    connect_timeout=3,
                    sslmode="require",
                )
                connection.close()
                break
            except psycopg2.Error:
                time.sleep(1)
        else:
            pytest.fail("PgBouncer never accepted the initial password")

        assert api.patch(
            f"/api/users/{username}/password", {"password": new_password}
        ).status_code == 200

        deadline = time.monotonic() + 20
        accepted = False
        while time.monotonic() < deadline:
            try:
                connection = psycopg2.connect(
                    host="haproxy",
                    port=8081,
                    dbname=database,
                    user=username,
                    password=new_password,
                    connect_timeout=3,
                    sslmode="require",
                )
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    assert cursor.fetchone() == (1,)
                connection.close()
                accepted = True
                break
            except psycopg2.Error:
                time.sleep(1)
        assert accepted, "PgBouncer never accepted the new password"

        with pytest.raises(psycopg2.Error):
            connection = psycopg2.connect(
                host="haproxy",
                port=8081,
                dbname=database,
                user=username,
                password=old_password,
                connect_timeout=3,
            )
            connection.close()
    finally:
        assert api.delete(f"/api/users/{username}").status_code == 200
        assert api.delete(f"/api/databases/{database}").status_code == 200


def test_delete_database_removes_linked_accounts(api: APIClient):
    database = unique("db")
    username = unique("usr")

    assert api.post("/api/databases", {"name": database}).status_code == 201
    assert api.post(
        "/api/users",
        {"username": username, "password": "secret123", "database": database, "account_type": "app"},
    ).status_code == 201

    assert api.delete(f"/api/databases/{database}").status_code == 200

    users = api.get("/api/users").json()
    assert username not in [item["username"] for item in users]
    assert database not in [item["name"] for item in api.get("/api/databases").json()]


def test_user_connects_through_haproxy(api: APIClient):
    database = unique("db")
    username = unique("usr")
    password = "secret123"

    assert api.post("/api/databases", {"name": database}).status_code == 201
    try:
        response = api.post(
            "/api/users",
            {"username": username, "password": password, "database": database, "account_type": "app"},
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
                    sslmode="require",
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
