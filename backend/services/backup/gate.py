from __future__ import annotations

import time

from psycopg2 import sql

from ... import db
from .. import pgbouncer
from .errors import BackupConflictError, BackupError


def database_exists(database: str) -> bool:
    return bool(
        db.run(
            "SELECT 1 FROM pg_database WHERE datname = %s AND datistemplate = false",
            (database,),
        )
    )


def ensure_target_available(database: str) -> None:
    if database_exists(database):
        raise BackupConflictError(f"Database '{database}' already exists")


def _terminate_connections(database: str, timeout_seconds: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while True:
        rows = db.run(
            "SELECT pid FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (database,),
        )
        if not rows:
            return
        db.run(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (database,),
        )
        if time.monotonic() >= deadline:
            raise BackupError(f"Could not terminate all connections to '{database}'")
        time.sleep(0.05)


def block_database(database: str, *, exists: bool) -> None:
    pgbouncer.disable_database(database)
    pgbouncer.kill_database(database)
    if not exists:
        return
    db.run(
        sql.SQL("ALTER DATABASE {} CONNECTION LIMIT 0").format(
            sql.Identifier(database)
        )
    )
    _terminate_connections(database)


def create_database_locked(database: str) -> None:
    db.run(
        sql.SQL("CREATE DATABASE {} CONNECTION LIMIT 0").format(
            sql.Identifier(database)
        )
    )


def unlock_database(database: str) -> None:
    if not database_exists(database):
        return
    db.run(
        sql.SQL("ALTER DATABASE {} CONNECTION LIMIT -1").format(
            sql.Identifier(database)
        )
    )


def drop_database(database: str) -> None:
    if not database_exists(database):
        return
    db.run(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))


def enable_database(database: str) -> None:
    pgbouncer.enable_database(database)


def resume_database(database: str) -> None:
    pgbouncer.resume_database(database)
