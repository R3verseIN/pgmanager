"""pgmanager — create databases and users, exposed through PgBouncer."""

from __future__ import annotations

import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg2 import sql
from pydantic import BaseModel, Field

from . import backup, config, db, pgbouncer, ratelimit

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
SESSION_COOKIE = "pgmanager_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
_sessions: dict[str, float] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not (config.STATIC_DIR / "index.html").is_file():
        raise RuntimeError(f"UI build missing: {config.STATIC_DIR / 'index.html'}")
    if not (config.STATIC_DIR / "assets").is_dir():
        raise RuntimeError(f"UI assets missing: {config.STATIC_DIR / 'assets'}")
    db.init_schema()
    pgbouncer.sync()
    backup.start_scheduler()
    try:
        yield
    finally:
        backup.stop_scheduler()


app = FastAPI(title="pgmanager", docs_url=None, redoc_url=None, lifespan=lifespan)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/") or path in ("/api/config", "/health"):
        return await call_next(request)

    if path == "/api/auth/login":
        key = f"ip:{request.client.host if request.client else 'unknown'}"
        allowed = ratelimit.check(key, ratelimit.LOGIN_LIMIT, ratelimit.LOGIN_WINDOW)
    else:
        token = request.cookies.get(SESSION_COOKIE)
        key = f"session:{token}" if token else f"ip:{request.client.host if request.client else 'unknown'}"
        allowed = ratelimit.check(key, ratelimit.API_LIMIT, ratelimit.API_WINDOW)

    if not allowed:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many requests"},
            headers={"Retry-After": "60"},
        )
    return await call_next(request)


def _prune_expired_sessions() -> None:
    now = time.monotonic()
    expired = [token for token, expiry in _sessions.items() if expiry <= now]
    for token in expired:
        del _sessions[token]


def require_session(request: Request) -> str:
    _prune_expired_sessions()
    token = request.cookies.get(SESSION_COOKIE)
    if token is None or token not in _sessions:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )
    return token


class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login(req: LoginRequest, request: Request, response: Response) -> dict[str, bool]:
    username_valid = secrets.compare_digest(req.username, config.PANEL_USERNAME)
    password_valid = secrets.compare_digest(req.password, config.PANEL_PASSWORD)
    if not (username_valid and password_valid):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    _prune_expired_sessions()
    token = secrets.token_urlsafe(32)
    _sessions[token] = time.monotonic() + SESSION_TTL_SECONDS
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"ok": True}


@app.post("/api/auth/logout")
def logout(
    request: Request,
    response: Response,
    token: str = Depends(require_session),
) -> dict[str, bool]:
    _sessions.pop(token, None)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"ok": True}


@app.get("/api/auth/session", dependencies=[Depends(require_session)])
def session() -> dict[str, bool]:
    return {"ok": True}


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


class PasswordRequest(BaseModel):
    password: str


@app.get("/api/databases", dependencies=[Depends(require_session)])
def list_databases() -> list[dict[str, str]]:
    rows = db.run(
        "SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname"
    )
    return [
        {"name": name}
        for (name,) in rows
        if name not in config.PROTECTED_DATABASES
    ]


@app.post("/api/databases", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_session)])
def create_database(req: DatabaseRequest) -> dict[str, str]:
    name = check_name(req.name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database name is reserved")
    if db.run("SELECT 1 FROM pg_database WHERE datname = %s", (name,)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Database already exists")

    db.run(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    pgbouncer.sync()
    return {"name": name}


@app.delete("/api/databases/{name}", dependencies=[Depends(require_session)])
def delete_database(name: str) -> dict[str, bool]:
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
    return {"ok": True}


@app.get("/api/users", dependencies=[Depends(require_session)])
def list_users() -> list[dict[str, str]]:
    rows = db.run(
        "SELECT username, database_name FROM managed_users ORDER BY username"
    )
    return [{"username": user, "database": database} for user, database in rows]


@app.post("/api/users", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_session)])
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
    db.run(
        sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(role),
        dbname=database,
    )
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


@app.patch("/api/users/{username}/password", dependencies=[Depends(require_session)])
def reset_user_password(username: str, req: PasswordRequest) -> dict[str, bool]:
    username = check_name(username, "username")
    if not req.password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password is required")
    if not db.run("SELECT 1 FROM managed_users WHERE username = %s", (username,)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    role = sql.Identifier(username)
    db.run(
        sql.SQL("ALTER ROLE {} PASSWORD {}").format(
            role, sql.Literal(req.password)
        )
    )
    return {"ok": True}


@app.delete("/api/users/{username}", dependencies=[Depends(require_session)])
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


class BackupScheduleRequest(BaseModel):
    interval_minutes: int = Field(ge=1)
    keep: int = Field(ge=1)


class RestoreRequest(BaseModel):
    database: str
    key: str


def _http_for_backup(cause: backup.BackupError) -> HTTPException:
    if isinstance(cause, backup.BackupDisabledError):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif isinstance(cause, backup.BackupConflictError):
        code = status.HTTP_409_CONFLICT
    elif isinstance(cause, backup.BackupNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(code, str(cause))


def _check_backup_database(name: str) -> str:
    name = check_name(name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database is protected")
    return name


def _require_backup_database_exists(name: str) -> None:
    if not db.run(
        "SELECT 1 FROM pg_database WHERE datname = %s AND datistemplate = false",
        (name,),
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database not found")


@app.get("/api/backups/config", dependencies=[Depends(require_session)])
def backup_config() -> dict[str, object]:
    if not config.BACKUP_ENABLED:
        return {"enabled": False, "schedules": {}}
    try:
        return {"enabled": True, "schedules": backup.get_schedules()}
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause


@app.put(
    "/api/backups/schedules/{database}",
    dependencies=[Depends(require_session)],
)
def save_backup_schedule(database: str, req: BackupScheduleRequest) -> dict[str, object]:
    try:
        backup.require_enabled()
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    database = _check_backup_database(database)
    _require_backup_database_exists(database)
    try:
        entry = backup.save_schedule(database, req.interval_minutes, req.keep)
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    return {"database": database, **entry}


@app.delete(
    "/api/backups/schedules/{database}",
    dependencies=[Depends(require_session)],
)
def delete_backup_schedule(database: str) -> dict[str, bool]:
    try:
        backup.require_enabled()
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    database = _check_backup_database(database)
    try:
        deleted = backup.delete_schedule(database)
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    if not deleted:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"No backup schedule configured for database '{database}'",
        )
    return {"ok": True}


@app.post(
    "/api/backups/schedules/{database}/run",
    dependencies=[Depends(require_session)],
)
def run_backup_now(database: str) -> dict[str, str]:
    try:
        backup.require_enabled()
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    database = _check_backup_database(database)
    _require_backup_database_exists(database)
    try:
        if database not in backup.get_schedules():
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"No backup schedule configured for database '{database}'",
            )
        key = backup.run_backup(database)
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    return {"key": key}


@app.get("/api/backups", dependencies=[Depends(require_session)])
def list_backups() -> list[dict[str, object]]:
    try:
        return backup.list_backups()
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause


@app.post("/api/backups/restore", dependencies=[Depends(require_session)])
def restore_backup(req: RestoreRequest) -> dict[str, object]:
    try:
        backup.require_enabled()
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    database = _check_backup_database(req.database)
    if not req.key.startswith(f"{database}/") or not req.key.endswith(".dump"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Invalid backup key for database '{database}'",
        )
    try:
        key = backup.restore_backup(database, req.key)
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    try:
        pgbouncer.sync()
    except Exception as cause:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            f"Restore completed, but PgBouncer sync failed: {cause}",
        ) from cause
    return {"ok": True, "database": database, "key": key}


@app.get("/health", include_in_schema=False)
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/config")
def public_config() -> dict[str, object]:
    return {
        "enable_lan": config.ENABLE_LAN,
        "enable_cloudflared": config.ENABLE_CLOUDFLARED,
        "enable_network": config.ENABLE_NETWORK,
        "cloudflared_host": config.PGMANAGER_HOST,
        "backup_enabled": config.BACKUP_ENABLED,
    }


app.mount(
    "/assets",
    StaticFiles(directory=config.STATIC_DIR / "assets"),
    name="assets",
)


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

    static_root = config.STATIC_DIR.resolve()
    candidate = (static_root / full_path).resolve()
    if candidate.is_file() and static_root in candidate.parents:
        return FileResponse(candidate)

    if Path(full_path).suffix:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

    return FileResponse(static_root / "index.html")
