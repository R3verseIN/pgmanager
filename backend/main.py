"""pgmanager — create databases and users, exposed through PgBouncer."""

from __future__ import annotations

import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from psycopg2 import sql
from pydantic import BaseModel

from . import config, db, pgbouncer

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
security = HTTPBasic()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not (config.STATIC_DIR / "index.html").is_file():
        raise RuntimeError(f"UI build missing: {config.STATIC_DIR / 'index.html'}")
    if not (config.STATIC_DIR / "assets").is_dir():
        raise RuntimeError(f"UI assets missing: {config.STATIC_DIR / 'assets'}")
    db.init_schema()
    pgbouncer.sync()
    yield


app = FastAPI(title="pgmanager", docs_url=None, redoc_url=None, lifespan=lifespan)


def require_auth(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    valid = secrets.compare_digest(
        credentials.username, config.PANEL_USERNAME
    ) and secrets.compare_digest(credentials.password, config.PANEL_PASSWORD)
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": 'Basic realm="pgmanager"'},
        )
    return credentials.username


def check_name(value: str, label: str = "name") -> str:
    if not NAME_RE.match(value or ""):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid {label}")
    return value


class DatabaseRequest(BaseModel):
    name: str


class UserRequest(BaseModel):
    username: str
    password: str
    database: str


@app.get("/api/databases", dependencies=[Depends(require_auth)])
def list_databases() -> list[dict[str, str]]:
    rows = db.run(
        "SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname"
    )
    return [
        {"name": name}
        for (name,) in rows
        if name not in config.PROTECTED_DATABASES
    ]


@app.post("/api/databases", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_auth)])
def create_database(req: DatabaseRequest) -> dict[str, str]:
    name = check_name(req.name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database name is reserved")
    if db.run("SELECT 1 FROM pg_database WHERE datname = %s", (name,)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Database already exists")

    db.run(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    pgbouncer.sync()
    return {"name": name}


@app.delete("/api/databases/{name}", dependencies=[Depends(require_auth)])
def delete_database(name: str) -> dict[str, bool]:
    name = check_name(name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database is protected")
    if not db.run("SELECT 1 FROM pg_database WHERE datname = %s", (name,)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database not found")

    db.run(
        """
        SELECT pg_terminate_backend(pid) FROM pg_stat_activity
        WHERE datname = %s AND pid <> pg_backend_pid()
        """,
        (name,),
    )
    db.run(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
    pgbouncer.sync()
    return {"ok": True}


@app.get("/api/users", dependencies=[Depends(require_auth)])
def list_users() -> list[dict[str, str]]:
    rows = db.run(
        "SELECT username, database_name FROM managed_users ORDER BY username"
    )
    return [{"username": user, "database": database} for user, database in rows]


@app.post("/api/users", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_auth)])
def create_user(req: UserRequest) -> dict[str, str]:
    username = check_name(req.username, "username")
    database = check_name(req.database, "database name")
    if not req.password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password is required")
    if not db.run(
        "SELECT 1 FROM pg_database WHERE datname = %s AND datistemplate = false",
        (database,),
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database not found")
    if db.run("SELECT 1 FROM pg_roles WHERE rolname = %s", (username,)):
        raise HTTPException(status.HTTP_409_CONFLICT, "User already exists")

    role = sql.Identifier(username)
    db.run(
        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            role, sql.Literal(req.password)
        )
    )
    db.run(
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database), role
        )
    )
    db.run(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role), dbname=database)
    db.run(
        sql.SQL(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}"
        ).format(role),
        dbname=database,
    )
    db.run(
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
        ).format(role),
        dbname=database,
    )
    db.run(
        """
        INSERT INTO managed_users (username, database_name) VALUES (%s, %s)
        ON CONFLICT (username) DO UPDATE SET database_name = EXCLUDED.database_name
        """,
        (username, database),
    )
    pgbouncer.sync()
    return {"username": username, "database": database}


@app.delete("/api/users/{username}", dependencies=[Depends(require_auth)])
def delete_user(username: str) -> dict[str, bool]:
    username = check_name(username, "username")
    row = db.run(
        "SELECT database_name FROM managed_users WHERE username = %s", (username,)
    )
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    database = row[0][0]
    role = sql.Identifier(username)
    if db.run("SELECT 1 FROM pg_database WHERE datname = %s", (database,)):
        db.run(sql.SQL("DROP OWNED BY {}").format(role), dbname=database)
    db.run(sql.SQL("DROP ROLE IF EXISTS {}").format(role))
    db.run("DELETE FROM managed_users WHERE username = %s", (username,))
    pgbouncer.sync()
    return {"ok": True}


@app.get("/health", include_in_schema=False)
def health() -> dict[str, bool]:
    return {"ok": True}


app.mount(
    "/assets",
    StaticFiles(directory=config.STATIC_DIR / "assets"),
    name="assets",
)


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str, _: str = Depends(require_auth)):
    if full_path.startswith("api/"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

    static_root = config.STATIC_DIR.resolve()
    candidate = (static_root / full_path).resolve()
    if candidate.is_file() and static_root in candidate.parents:
        return FileResponse(candidate)

    if Path(full_path).suffix:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

    return FileResponse(static_root / "index.html")
