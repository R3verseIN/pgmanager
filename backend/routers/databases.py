from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from psycopg2 import sql

from .. import config, db
from ..auth import require_session
from ..models import CreateDatabaseRequest, Database, OkResponse
from ..services import pgbouncer
from .common import check_name

router = APIRouter(prefix="/api/databases", tags=["databases"])


@router.get("", operation_id="listDatabases")
def list_databases(
    _: str = Depends(require_session),
) -> list[Database]:
    rows = db.run(
        "SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname"
    )
    return [
        Database(name=name)
        for (name,) in rows
        if name not in config.PROTECTED_DATABASES
    ]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    operation_id="createDatabase",
)
def create_database(
    req: CreateDatabaseRequest,
    _: str = Depends(require_session),
) -> Database:
    name = check_name(req.name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database name is reserved")
    if db.run("SELECT 1 FROM pg_database WHERE datname = %s", (name,)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Database already exists")

    db.run(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    pgbouncer.sync()
    return Database(name=name)


@router.delete("/{name}", operation_id="deleteDatabase")
def delete_database(
    name: str,
    _: str = Depends(require_session),
) -> OkResponse:
    name = check_name(name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database is protected")
    if not db.run("SELECT 1 FROM pg_database WHERE datname = %s", (name,)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database not found")

    users = db.run(
        "SELECT username FROM managed_users WHERE database_name = %s", (name,)
    )
    db.run(
        """
        SELECT pg_terminate_backend(pid) FROM pg_stat_activity
        WHERE datname = %s AND pid <> pg_backend_pid()
        """,
        (name,),
    )
    db.run(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
    for (username,) in users:
        role = sql.Identifier(username)
        db.run(sql.SQL("DROP ROLE IF EXISTS {}").format(role))
    if users:
        db.run("DELETE FROM managed_users WHERE database_name = %s", (name,))
    pgbouncer.sync()
    return OkResponse(ok=True)
