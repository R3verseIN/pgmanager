"""pgmanager — create databases and users, exposed through PgBouncer."""

from __future__ import annotations

import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg2 import sql

from . import accounts, backup, config, db, jobs, pgbouncer, ratelimit, tables
from .models import (
    AppConfig,
    BackupConfig,
    BackupDatabase,
    BackupDatabaseSummary,
    BackupJob,
    BackupScheduleRequest,
    CreateDatabaseRequest,
    CreateUserRequest,
    Database,
    DatabaseTables,
    ErrorResponse,
    LoginRequest,
    ManagedUser,
    OkResponse,
    ResetPasswordRequest,
    RestoreRequest,
    SavedBackupSchedule,
    SetAccessRequest,
    TablePreview,
)
SESSION_COOKIE = "pgmanager_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
_sessions: dict[str, float] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not (config.STATIC_DIR / "index.html").is_file():
        raise RuntimeError(f"UI build missing: {config.STATIC_DIR / 'index.html'}")
    if not (config.STATIC_DIR / "assets").is_dir():
        raise RuntimeError(f"UI assets missing: {config.STATIC_DIR / 'assets'}")
    backup.prepare_workspace()
    db.init_schema()
    pgbouncer.sync()
    backup.start_scheduler()
    try:
        yield
    finally:
        backup.stop_scheduler()
        backup.cancel_active_operations()
        jobs.manager.shutdown()


app = FastAPI(
    title="pgmanager",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
        status.HTTP_504_GATEWAY_TIMEOUT: {"model": ErrorResponse},
    },
)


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


@app.post("/api/auth/login", operation_id="login", tags=["auth"])
def login(req: LoginRequest, request: Request, response: Response) -> OkResponse:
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
    return OkResponse(ok=True)


@app.post("/api/auth/logout", operation_id="logout", tags=["auth"])
def logout(
    request: Request,
    response: Response,
    token: str = Depends(require_session),
) -> OkResponse:
    _sessions.pop(token, None)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return OkResponse(ok=True)


@app.get(
    "/api/auth/session",
    operation_id="getSession",
    tags=["auth"],
    dependencies=[Depends(require_session)],
)
def session() -> OkResponse:
    return OkResponse(ok=True)


def check_name(value: str, label: str = "name") -> str:
    if not config.NAME_RE.match(value or ""):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid {label}")
    return value


@app.get(
    "/api/databases",
    operation_id="listDatabases",
    tags=["databases"],
    dependencies=[Depends(require_session)],
)
def list_databases() -> list[Database]:
    rows = db.run(
        "SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname"
    )
    return [
        Database(name=name)
        for (name,) in rows
        if name not in config.PROTECTED_DATABASES
    ]


@app.post(
    "/api/databases",
    status_code=status.HTTP_201_CREATED,
    operation_id="createDatabase",
    tags=["databases"],
    dependencies=[Depends(require_session)],
)
def create_database(req: CreateDatabaseRequest) -> Database:
    name = check_name(req.name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database name is reserved")
    if db.run("SELECT 1 FROM pg_database WHERE datname = %s", (name,)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Database already exists")

    db.run(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    pgbouncer.sync()
    return Database(name=name)


@app.delete(
    "/api/databases/{name}",
    operation_id="deleteDatabase",
    tags=["databases"],
    dependencies=[Depends(require_session)],
)
def delete_database(name: str) -> OkResponse:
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


@app.get(
    "/api/users",
    operation_id="listUsers",
    tags=["users"],
    dependencies=[Depends(require_session)],
)
def list_users() -> list[ManagedUser]:
    rows = db.run(
        "SELECT username, database_name, account_type FROM managed_users "
        "ORDER BY username"
    )
    return [
        ManagedUser(
            username=user,
            database=database,
            account_type=account_type,
        )
        for user, database, account_type in rows
    ]


@app.post(
    "/api/users",
    status_code=status.HTTP_201_CREATED,
    operation_id="createUser",
    tags=["users"],
    dependencies=[Depends(require_session)],
)
def create_user(req: CreateUserRequest) -> ManagedUser:
    username = check_name(req.username, "username")
    database = check_name(req.database, "database name")
    if database in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database is protected")
    if not req.password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password is required")
    if not db.run(
        "SELECT 1 FROM pg_database WHERE datname = %s AND datistemplate = false",
        (database,),
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database not found")
    if db.run("SELECT 1 FROM pg_roles WHERE rolname = %s", (username,)):
        raise HTTPException(status.HTTP_409_CONFLICT, "User already exists")
    if req.account_type == "full" and accounts.find_full_owner(database):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Database already has a full-access account",
        )

    role = sql.Identifier(username)
    db.run(
        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            role, sql.Literal(req.password)
        )
    )
    if req.account_type == "full":
        accounts.transfer_ownership(database, username)
        accounts.grant_for_type(database, username, "full")
        accounts.apply_existing_users(database, username)
    else:
        owner = accounts.find_full_owner(database)
        accounts.grant_for_type(
            database, username, req.account_type, owner_username=owner
        )
    db.run(
        """
        INSERT INTO managed_users (username, database_name, account_type)
        VALUES (%s, %s, %s)
        ON CONFLICT (username) DO UPDATE SET
            database_name = EXCLUDED.database_name,
            account_type = EXCLUDED.account_type
        """,
        (username, database, req.account_type),
    )
    pgbouncer.sync()
    return ManagedUser(
        username=username,
        database=database,
        account_type=req.account_type,
    )


@app.patch(
    "/api/users/{username}/password",
    operation_id="resetUserPassword",
    tags=["users"],
    dependencies=[Depends(require_session)],
)
def reset_user_password(username: str, req: ResetPasswordRequest) -> OkResponse:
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
    return OkResponse(ok=True)


@app.patch(
    "/api/users/{username}/access",
    operation_id="setFullAccess",
    tags=["users"],
    dependencies=[Depends(require_session)],
)
def set_full_access(
    username: str, req: SetAccessRequest
) -> ManagedUser:
    username = check_name(username, "username")
    if req.account_type != "full":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Only conversion to full access is supported; "
            "delete and recreate the account to downgrade",
        )
    row = db.run(
        "SELECT database_name, account_type FROM managed_users WHERE username = %s",
        (username,),
    )
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    database, current_type = row[0]
    if database in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database is protected")
    if current_type != "full":
        if accounts.find_full_owner(database, exclude_username=username):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Database already has a full-access account",
            )
        accounts.transfer_ownership(database, username)
        accounts.grant_for_type(database, username, "full")
        db.run(
            "UPDATE managed_users SET account_type = 'full' WHERE username = %s",
            (username,),
        )
    return ManagedUser(
        username=username,
        database=database,
        account_type="full",
    )


@app.delete(
    "/api/users/{username}",
    operation_id="deleteUser",
    tags=["users"],
    dependencies=[Depends(require_session)],
)
def delete_user(username: str) -> OkResponse:
    username = check_name(username, "username")
    row = db.run(
        "SELECT database_name, account_type FROM managed_users WHERE username = %s",
        (username,),
    )
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    database, account_type = row[0]
    role = sql.Identifier(username)
    if db.run("SELECT 1 FROM pg_database WHERE datname = %s", (database,)):
        if account_type == "full":
            accounts.transfer_ownership(
                database, config.PGUSER, from_user=username
            )
        db.run(sql.SQL("DROP OWNED BY {}").format(role), dbname=database)
    db.run(sql.SQL("DROP ROLE IF EXISTS {}").format(role))
    db.run("DELETE FROM managed_users WHERE username = %s", (username,))
    pgbouncer.sync()
    return OkResponse(ok=True)


def _http_for_backup(cause: backup.BackupError) -> HTTPException:
    if isinstance(cause, backup.BackupDisabledError):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif isinstance(cause, backup.BackupNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(code, str(cause))


def _http_for_job(cause: jobs.JobError) -> HTTPException:
    if isinstance(cause, jobs.JobConflictError):
        code = status.HTTP_409_CONFLICT
    elif isinstance(cause, jobs.JobNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    elif isinstance(cause, jobs.JobUnavailableError):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(code, str(cause))


def require_backup_enabled() -> None:
    try:
        backup.require_enabled()
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause


def _check_database(name: str) -> str:
    name = check_name(name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database is protected")
    return name


def _require_database_exists(name: str) -> None:
    if not db.run(
        "SELECT 1 FROM pg_database WHERE datname = %s AND datistemplate = false",
        (name,),
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database not found")


def _http_for_table(cause: tables.TableError) -> HTTPException:
    if isinstance(cause, tables.TableNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    elif isinstance(cause, tables.TableTimeoutError):
        code = status.HTTP_504_GATEWAY_TIMEOUT
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(code, str(cause))


@app.get(
    "/api/databases/{name}/tables",
    operation_id="listDatabaseTables",
    tags=["tables"],
    dependencies=[Depends(require_session)],
)
def list_database_tables(name: str) -> DatabaseTables:
    database = _check_database(name)
    _require_database_exists(database)
    try:
        return tables.list_tables(database)
    except tables.TableError as cause:
        raise _http_for_table(cause) from cause


@app.get(
    "/api/databases/{name}/table",
    operation_id="previewDatabaseTable",
    tags=["tables"],
    dependencies=[Depends(require_session)],
)
def preview_database_table(
    name: str, schema: str, table: str
) -> TablePreview:
    database = _check_database(name)
    _require_database_exists(database)
    try:
        return tables.preview_table(database, schema, table)
    except tables.TableError as cause:
        raise _http_for_table(cause) from cause


@app.get(
    "/api/backups/config",
    operation_id="getBackupConfig",
    tags=["backups"],
    dependencies=[Depends(require_session)],
)
def backup_config() -> BackupConfig:
    if not config.BACKUP_ENABLED:
        return BackupConfig(enabled=False, schedules={})
    try:
        return BackupConfig(enabled=True, schedules=backup.get_schedules())
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause


@app.put(
    "/api/backups/schedules/{database}",
    operation_id="saveBackupSchedule",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def save_backup_schedule(
    database: str, req: BackupScheduleRequest
) -> SavedBackupSchedule:
    database = _check_database(database)
    _require_database_exists(database)
    try:
        entry = backup.save_schedule(database, req.interval_minutes, req.keep)
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    return SavedBackupSchedule(database=database, **entry)


@app.delete(
    "/api/backups/schedules/{database}",
    operation_id="deleteBackupSchedule",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def delete_backup_schedule(database: str) -> OkResponse:
    database = _check_database(database)
    try:
        deleted = backup.delete_schedule(database)
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    if not deleted:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"No backup schedule configured for database '{database}'",
        )
    return OkResponse(ok=True)


@app.post(
    "/api/backups/schedules/{database}/run",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="runBackupNow",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def run_backup_now(database: str) -> BackupJob:
    database = _check_database(database)
    _require_database_exists(database)
    try:
        if database not in backup.get_schedules():
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"No backup schedule configured for database '{database}'",
            )
        return BackupJob.model_validate(backup.start_backup(database))
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    except jobs.JobError as cause:
        raise _http_for_job(cause) from cause


@app.get(
    "/api/backups",
    operation_id="listBackupDatabases",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def list_backup_databases() -> list[BackupDatabaseSummary]:
    try:
        return [
            BackupDatabaseSummary.model_validate(item)
            for item in backup.list_backup_databases()
        ]
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause


@app.post(
    "/api/backups/restore",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="restoreBackup",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def restore_backup(req: RestoreRequest) -> BackupJob:
    database = _check_database(req.database)
    try:
        backup.validate_backup_key(database, req.key)
    except backup.BackupError as cause:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(cause)) from cause
    try:
        return BackupJob.model_validate(backup.start_restore(database, req.key))
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause
    except jobs.JobError as cause:
        raise _http_for_job(cause) from cause


@app.get(
    "/api/backups/jobs",
    operation_id="listBackupJobs",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def list_backup_jobs(
    database: str | None = None, active: bool = False
) -> list[BackupJob]:
    if database is not None:
        database = _check_database(database)
    return [
        BackupJob.model_validate(job)
        for job in jobs.manager.list_jobs(database=database, active_only=active)
    ]


@app.get(
    "/api/backups/jobs/{job_id}",
    operation_id="getBackupJob",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def get_backup_job(job_id: str) -> BackupJob:
    try:
        return BackupJob.model_validate(jobs.manager.get(job_id))
    except jobs.JobError as cause:
        raise _http_for_job(cause) from cause


@app.get(
    "/api/backups/{database}",
    operation_id="listDatabaseBackups",
    tags=["backups"],
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def list_database_backups(database: str) -> BackupDatabase:
    database = _check_database(database)
    try:
        return BackupDatabase.model_validate(
            backup.list_database_backups(database)
        )
    except backup.BackupError as cause:
        raise _http_for_backup(cause) from cause


@app.get("/health", include_in_schema=False)
def health() -> OkResponse:
    return OkResponse(ok=True)


@app.get("/api/config", operation_id="getConfig", tags=["config"])
def public_config() -> AppConfig:
    return AppConfig(
        enable_lan=config.ENABLE_LAN,
        enable_internal=config.ENABLE_INTERNAL,
        enable_cloudflared=config.ENABLE_CLOUDFLARED,
        enable_network=config.ENABLE_NETWORK,
        cloudflared_host=config.PGMANAGER_HOST,
        backup_enabled=config.BACKUP_ENABLED,
    )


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
