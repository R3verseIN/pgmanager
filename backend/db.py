"""Direct, internal-only PostgreSQL access.

CREATE DATABASE / CREATE ROLE cannot run through PgBouncer, so the app talks to
the database container directly over the private Docker network. The database
port is never published to the host.
"""

from __future__ import annotations

from typing import Any, Sequence

import psycopg2
from psycopg2 import sql

from . import config


def connect(dbname: str | None = None):
    password = config.SECRET_PATH.read_text().strip()
    return psycopg2.connect(
        host=config.PGHOST,
        port=config.PGPORT,
        user=config.PGUSER,
        dbname=dbname or config.PGDATABASE,
        password=password,
    )


def run(
    query: str | sql.Composed,
    params: Sequence[Any] | None = None,
    *,
    dbname: str | None = None,
) -> list[tuple[Any, ...]]:
    conn = connect(dbname)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(query, params)
            if cur.description:
                return list(cur.fetchall())
            return []
    finally:
        conn.close()


def init_schema() -> None:
    """Track which database each managed login role may reach."""
    run(
        """
        CREATE TABLE IF NOT EXISTS managed_users (
            username TEXT PRIMARY KEY,
            database_name TEXT NOT NULL,
            account_type TEXT NOT NULL
        )
        """
    )
    run(
        "ALTER TABLE managed_users ADD COLUMN IF NOT EXISTS account_type TEXT"
    )
    run("UPDATE managed_users SET account_type = 'app' WHERE account_type IS NULL")
    run("ALTER TABLE managed_users ALTER COLUMN account_type SET NOT NULL")
