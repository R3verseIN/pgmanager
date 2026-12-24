from __future__ import annotations

import pytest

from backend import db
from backend.services import tables
from backend.main import app
from backend.models import TablePreview


def test_openapi_has_typed_refs_and_unique_operation_ids():
    schema = app.openapi()
    operation_ids: list[str] = []
    for methods in schema["paths"].values():
        for operation in methods.values():
            operation_ids.append(operation["operationId"])
            assert operation.get("tags"), operation["operationId"]

    assert len(operation_ids) == len(set(operation_ids))

    for path, operation_id, model in (
        ("/api/databases/{name}/tables", "listDatabaseTables", "DatabaseTables"),
        ("/api/databases/{name}/table", "previewDatabaseTable", "TablePreview"),
        ("/api/config", "getConfig", "AppConfig"),
    ):
        operation = schema["paths"][path]["get"]
        assert operation["operationId"] == operation_id
        response_schema = operation["responses"]["200"]["content"][
            "application/json"
        ]["schema"]
        assert response_schema == {"$ref": f"#/components/schemas/{model}"}
        error_schema = operation["responses"]["404"]["content"][
            "application/json"
        ]["schema"]
        assert error_schema == {"$ref": "#/components/schemas/ErrorResponse"}

    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            success = next(
                response
                for code, response in operation["responses"].items()
                if code.startswith("2")
            )
            schema_value = success.get("content", {}).get(
                "application/json", {}
            ).get("schema")
            assert schema_value != {"type": "object", "additionalProperties": True}, (
                f"{method.upper()} {path} has an untyped response"
            )


def test_openapi_is_not_publicly_served(client):
    assert client.get("/openapi.json").status_code == 404


def test_table_preview_serializes_schema_alias():
    preview = TablePreview(
        schema_name="public",
        table="users",
        kind="table",
        estimated_rows=None,
        columns=[],
        rows=[],
        has_more=False,
        truncated=False,
    )
    assert preview.model_dump(by_alias=True)["schema"] == "public"


def test_table_preview_api_uses_schema_key(authed_client, monkeypatch):
    monkeypatch.setattr(db, "run", lambda *args, **kwargs: [("1",)])
    preview = TablePreview(
        schema_name="public",
        table="users",
        kind="table",
        estimated_rows=2,
        columns=[{"name": "id", "type": "integer"}],
        rows=[["1"], [None]],
        has_more=False,
        truncated=False,
    )
    monkeypatch.setattr(
        tables, "preview_table", lambda database, schema, table: preview
    )

    response = authed_client.get(
        "/api/databases/appdb/table?schema=public&table=users"
    )

    assert response.status_code == 200
    assert response.json()["schema"] == "public"
    assert "schema_name" not in response.json()


@pytest.fixture
def authed_client(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    assert response.status_code == 200
    return client
