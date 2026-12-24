from __future__ import annotations

import psycopg2
import pytest
from psycopg2 import sql

from backend import db
from backend.services import tables


class FakeTimeout(psycopg2.Error):
    pgcode = "57014"


def _render(query: object) -> str:
    if isinstance(query, str):
        return query
    if isinstance(query, sql.Composed):
        return "".join(_render(part) for part in query._wrapped)
    if isinstance(query, sql.Identifier):
        return ".".join(
            '"' + part.replace('"', '""') + '"' for part in query._wrapped
        )
    if isinstance(query, sql.Literal):
        value = query._wrapped
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return str(value)
        return "'" + str(value).replace("'", "''") + "'"
    if isinstance(query, sql.SQL):
        return query.string
    return str(query)


class FakeCursor:
    def __init__(self, connection: "FakeConnection") -> None:
        self.connection = connection
        self._rows: list[tuple] = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def execute(self, query: object, params: object = None) -> None:
        text = _render(query)
        self.connection.calls.append((text, params))
        result = self.connection.handler(text, params)
        if isinstance(result, Exception):
            raise result
        self._rows = list(result)

    def fetchall(self) -> list[tuple]:
        return list(self._rows)

    def fetchone(self) -> tuple | None:
        return self._rows[0] if self._rows else None


class FakeConnection:
    def __init__(self, handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, object]] = []
        self.session_kwargs: dict[str, object] | None = None
        self.rolled_back = False
        self.closed = False

    def set_session(self, **kwargs: object) -> None:
        self.session_kwargs = kwargs

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_db(monkeypatch):
    def install(handler):
        connection = FakeConnection(handler)

        def connect(dbname: str) -> FakeConnection:
            connection.database = dbname  # type: ignore[attr-defined]
            return connection

        monkeypatch.setattr(tables.db, "connect", connect)
        return connection

    return install


@pytest.fixture
def authed_client(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    assert response.status_code == 200
    return client


def test_list_tables_groups_schemas_and_estimates(fake_db):
    def handler(query: str, params: object):
        if query.startswith("SET LOCAL"):
            return []
        if "FROM pg_class c" in query:
            return [
                ("app", "empty", "r", 0.0, 0),
                ("public", "events", "p", -1.0, 3),
                ("public", "users", "r", 123.0, 5),
            ]
        raise AssertionError(query)

    connection = fake_db(handler)

    result = tables.list_tables("appdb")

    assert result.model_dump() == {
        "schemas": [
            {
                "name": "app",
                "tables": [
                    {
                        "name": "empty",
                        "kind": "table",
                        "estimated_rows": 0,
                        "column_count": 0,
                    }
                ],
            },
            {
                "name": "public",
                "tables": [
                    {
                        "name": "events",
                        "kind": "partitioned table",
                        "estimated_rows": None,
                        "column_count": 3,
                    },
                    {
                        "name": "users",
                        "kind": "table",
                        "estimated_rows": 123,
                        "column_count": 5,
                    },
                ],
            },
        ]
    }
    assert connection.database == "appdb"  # type: ignore[attr-defined]
    assert connection.session_kwargs == {"readonly": True, "autocommit": False}
    assert connection.calls[0][0] == "SET LOCAL statement_timeout = '5000ms'"
    catalog_query = connection.calls[1][0]
    assert "c.relkind IN ('r', 'p')" in catalog_query
    assert "n.nspname !~ '^pg_'" in catalog_query
    assert "information_schema" in catalog_query
    assert connection.rolled_back is True
    assert connection.closed is True


def test_preview_truncates_cells_and_quotes_identifiers(fake_db):
    rows = [("1", "x" * 501, None)]
    rows.extend((str(index), "ok", "n") for index in range(2, 102))

    def handler(query: str, params: object):
        if query.startswith("SET LOCAL"):
            return []
        if "SELECT c.oid" in query:
            assert params == ('we"ird schema', "order")
            return [(42, "r", 250.0)]
        if "SELECT a.attname" in query:
            assert params == (42,)
            return [
                ("id", "integer"),
                ("body", "text"),
                ("note", "text"),
            ]
        if query.startswith("SELECT left("):
            return rows
        raise AssertionError(query)

    connection = fake_db(handler)

    result = tables.preview_table("appdb", 'we"ird schema', "order")

    data = result.model_dump(by_alias=True)
    assert data["schema"] == 'we"ird schema'
    assert data["table"] == "order"
    assert data["kind"] == "table"
    assert data["estimated_rows"] == 250
    assert data["columns"] == [
        {"name": "id", "type": "integer"},
        {"name": "body", "type": "text"},
        {"name": "note", "type": "text"},
    ]
    assert data["has_more"] is True
    assert data["truncated"] is True
    result_rows = data["rows"]
    assert isinstance(result_rows, list)
    assert len(result_rows) == 100
    assert result_rows[0][0] == "1"
    assert len(result_rows[0][1]) == 500
    assert result_rows[0][2] is None
    preview_query = connection.calls[-1][0]
    assert (
        preview_query
        == 'SELECT left("id"::text, 501), left("body"::text, 501), '
        'left("note"::text, 501) FROM "we""ird schema"."order" LIMIT 101'
    )
    assert connection.closed is True


def test_preview_reports_no_more_rows_without_truncation(fake_db):
    def handler(query: str, params: object):
        if query.startswith("SET LOCAL"):
            return []
        if "SELECT c.oid" in query:
            return [(7, "p", 10.0)]
        if "SELECT a.attname" in query:
            return [("id", "integer")]
        if query.startswith("SELECT left("):
            return [("1",), ("2",)]
        raise AssertionError(query)

    connection = fake_db(handler)

    result = tables.preview_table("appdb", "public", "events").model_dump(by_alias=True)

    assert result["kind"] == "partitioned table"
    assert result["rows"] == [["1"], ["2"]]
    assert result["has_more"] is False
    assert result["truncated"] is False


def test_preview_handles_zero_column_table(fake_db):
    def handler(query: str, params: object):
        if query.startswith("SET LOCAL"):
            return []
        if "SELECT c.oid" in query:
            return [(7, "r", -1.0)]
        if "SELECT a.attname" in query:
            return []
        if query.startswith("SELECT 1 FROM"):
            return [(1,)] * 101
        raise AssertionError(query)

    connection = fake_db(handler)

    result = tables.preview_table("appdb", "public", "empty").model_dump(by_alias=True)

    assert result["columns"] == []
    assert result["rows"] == []
    assert result["estimated_rows"] is None
    assert result["has_more"] is True
    assert connection.calls[-1][0] == 'SELECT 1 FROM "public"."empty" LIMIT 101'


def test_preview_unknown_table(fake_db):
    def handler(query: str, params: object):
        if query.startswith("SET LOCAL"):
            return []
        if "SELECT c.oid" in query:
            return []
        raise AssertionError(query)

    connection = fake_db(handler)

    with pytest.raises(tables.TableNotFoundError):
        tables.preview_table("appdb", "public", "missing")

    assert connection.closed is True


def test_preview_maps_statement_timeout(fake_db):
    def handler(query: str, params: object):
        if query.startswith("SET LOCAL"):
            return []
        if "SELECT c.oid" in query:
            return [(7, "r", 10.0)]
        if "SELECT a.attname" in query:
            return [("id", "integer")]
        if query.startswith("SELECT left("):
            return FakeTimeout("canceling statement due to statement timeout")
        raise AssertionError(query)

    connection = fake_db(handler)

    with pytest.raises(tables.TableTimeoutError):
        tables.preview_table("appdb", "public", "events")

    assert connection.closed is True


def test_tables_routes_require_auth(client):
    assert client.get("/api/databases/appdb/tables").status_code == 401
    assert (
        client.get(
            "/api/databases/appdb/table?schema=public&table=users"
        ).status_code
        == 401
    )


def test_table_routes_reject_protected_database(authed_client):
    assert authed_client.get("/api/databases/postgres/tables").status_code == 400
    assert (
        authed_client.get(
            "/api/databases/postgres/table?schema=public&table=users"
        ).status_code
        == 400
    )


def test_table_routes_missing_database(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [])
    assert authed_client.get("/api/databases/appdb/tables").status_code == 404
    assert (
        authed_client.get(
            "/api/databases/appdb/table?schema=public&table=users"
        ).status_code
        == 404
    )


def test_tables_route_returns_catalog(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [("1",)])
    payload = {
        "schemas": [
            {
                "name": "public",
                "tables": [
                    {
                        "name": "users",
                        "kind": "table",
                        "estimated_rows": 5,
                        "column_count": 2,
                    }
                ],
            }
        ]
    }
    monkeypatch.setattr(tables, "list_tables", lambda database: payload)

    response = authed_client.get("/api/databases/appdb/tables")

    assert response.status_code == 200
    assert response.json() == payload


@pytest.mark.parametrize(
    ("error", "status_code"),
    [
        (tables.TableNotFoundError("Table 'public.missing' was not found"), 404),
        (tables.TableTimeoutError("Table query timed out"), 504),
        (tables.TableError("Database query failed"), 500),
    ],
)
def test_preview_route_maps_table_errors(
    authed_client, monkeypatch, error, status_code
):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [("1",)])

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(tables, "preview_table", fail)

    response = authed_client.get(
        "/api/databases/appdb/table?schema=public&table=users"
    )

    assert response.status_code == status_code
    assert response.json() == {"detail": str(error)}
