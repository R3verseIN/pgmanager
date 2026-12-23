"""Read-only, bounded table previews for the web UI."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

import psycopg2
from psycopg2 import sql

from . import db

PREVIEW_ROWS = 100
MAX_CELL_CHARS = 500
STATEMENT_TIMEOUT_MS = 5000

_KINDS = {"r": "table", "p": "partitioned table"}


class TableError(RuntimeError):
    pass


class TableNotFoundError(TableError):
    pass


class TableTimeoutError(TableError):
    pass


def _is_timeout(cause: psycopg2.Error) -> bool:
    return getattr(cause, "pgcode", None) == "57014"


@contextmanager
def _read_cursor(database: str) -> Iterator[Any]:
    try:
        conn = db.connect(database)
    except psycopg2.Error as cause:
        raise TableError(f"Could not connect to database '{database}': {cause}") from cause
    try:
        try:
            conn.set_session(readonly=True, autocommit=False)
            with conn.cursor() as cur:
                cur.execute(
                    f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'"
                )
                yield cur
        except psycopg2.Error as cause:
            if _is_timeout(cause):
                raise TableTimeoutError("Table query timed out") from cause
            raise TableError(f"Database query failed: {cause}") from cause
        conn.rollback()
    finally:
        conn.close()


def _estimate(value: object) -> int | None:
    if value is None:
        return None
    try:
        estimate = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return estimate if estimate >= 0 else None


def list_tables(database: str) -> dict[str, object]:
    """List ordinary and partitioned tables in non-system schemas."""
    with _read_cursor(database) as cur:
        cur.execute(
            """
            SELECT n.nspname, c.relname, c.relkind, c.reltuples,
                   count(a.attnum)
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            LEFT JOIN pg_attribute a
              ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE c.relkind IN ('r', 'p')
              AND n.nspname <> 'information_schema'
              AND n.nspname !~ '^pg_'
            GROUP BY n.nspname, c.relname, c.relkind, c.reltuples
            ORDER BY n.nspname, c.relname
            """
        )
        rows = cur.fetchall()

    schemas: list[dict[str, object]] = []
    current: dict[str, object] | None = None
    current_name: str | None = None
    for schema_name, table_name, relkind, reltuples, column_count in rows:
        if current is None or schema_name != current_name:
            current = {"name": schema_name, "tables": []}
            current_name = schema_name
            schemas.append(current)
        tables = current["tables"]
        assert isinstance(tables, list)
        tables.append(
            {
                "name": table_name,
                "kind": _KINDS.get(relkind, "table"),
                "estimated_rows": _estimate(reltuples),
                "column_count": int(column_count),
            }
        )
    return {"schemas": schemas}


def preview_table(database: str, schema: str, table: str) -> dict[str, object]:
    """Return the first PREVIEW_ROWS rows of a table, read-only."""
    with _read_cursor(database) as cur:
        cur.execute(
            """
            SELECT c.oid, c.relkind, c.reltuples
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s
              AND c.relname = %s
              AND c.relkind IN ('r', 'p')
            """,
            (schema, table),
        )
        rel = cur.fetchone()
        if rel is None:
            raise TableNotFoundError(
                f"Table '{schema}.{table}' was not found"
            )
        relation_oid, relkind, reltuples = rel

        cur.execute(
            """
            SELECT a.attname, format_type(a.atttypid, a.atttypmod)
            FROM pg_attribute a
            WHERE a.attrelid = %s
              AND a.attnum > 0
              AND NOT a.attisdropped
            ORDER BY a.attnum
            """,
            (relation_oid,),
        )
        columns = list(cur.fetchall())

        truncated = False
        if not columns:
            cur.execute(
                sql.SQL("SELECT 1 FROM {}.{} LIMIT {}").format(
                    sql.Identifier(schema),
                    sql.Identifier(table),
                    sql.Literal(PREVIEW_ROWS + 1),
                )
            )
            has_more = len(cur.fetchall()) > PREVIEW_ROWS
            result_rows: list[list[str | None]] = []
        else:
            select_list = sql.SQL(", ").join(
                sql.SQL("left({}::text, {})").format(
                    sql.Identifier(column_name),
                    sql.Literal(MAX_CELL_CHARS + 1),
                )
                for column_name, _ in columns
            )
            cur.execute(
                sql.SQL("SELECT {} FROM {}.{} LIMIT {}").format(
                    select_list,
                    sql.Identifier(schema),
                    sql.Identifier(table),
                    sql.Literal(PREVIEW_ROWS + 1),
                )
            )
            raw_rows = list(cur.fetchall())
            has_more = len(raw_rows) > PREVIEW_ROWS
            result_rows = []
            for raw_row in raw_rows[:PREVIEW_ROWS]:
                row: list[str | None] = []
                for value in raw_row:
                    if value is None:
                        row.append(None)
                        continue
                    text = str(value)
                    if len(text) > MAX_CELL_CHARS:
                        truncated = True
                        text = text[:MAX_CELL_CHARS]
                    row.append(text)
                result_rows.append(row)

    return {
        "schema": schema,
        "table": table,
        "kind": _KINDS.get(relkind, "table"),
        "estimated_rows": _estimate(reltuples),
        "columns": [
            {"name": column_name, "type": type_name}
            for column_name, type_name in columns
        ],
        "rows": result_rows,
        "has_more": has_more,
        "truncated": truncated,
    }
