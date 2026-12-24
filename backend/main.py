"""pgmanager — create databases and users, exposed through PgBouncer."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config, db
from .errors import validation_exception_handler
from .models import ErrorResponse
from .routers import auth as auth_router
from .routers import backups, databases, health, pgbouncer as pgbouncer_router
from .routers import system, tables, users
from .services import jobs, pgbouncer, ratelimit
from .services.backup import runtime, scheduler


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not (config.STATIC_DIR / "index.html").is_file():
        raise RuntimeError(f"UI build missing: {config.STATIC_DIR / 'index.html'}")
    if not (config.STATIC_DIR / "assets").is_dir():
        raise RuntimeError(f"UI assets missing: {config.STATIC_DIR / 'assets'}")
    runtime.prepare_workspace()
    db.init_schema()
    try:
        pgbouncer.apply_saved_tuning()
    except pgbouncer.PgBouncerError as cause:
        raise RuntimeError(str(cause)) from cause
    pgbouncer.sync()
    scheduler.start_scheduler()
    try:
        yield
    finally:
        scheduler.stop_scheduler()
        runtime.cancel_active_operations()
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
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
        status.HTTP_504_GATEWAY_TIMEOUT: {"model": ErrorResponse},
    },
)


app.add_exception_handler(RequestValidationError, validation_exception_handler)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/") or path in ("/api/config", "/health"):
        return await call_next(request)

    if path == "/api/auth/login":
        key = f"ip:{request.client.host if request.client else 'unknown'}"
        allowed = ratelimit.check(key, ratelimit.LOGIN_LIMIT, ratelimit.LOGIN_WINDOW)
    else:
        token = request.cookies.get(auth.SESSION_COOKIE)
        key = (
            f"session:{token}"
            if token
            else f"ip:{request.client.host if request.client else 'unknown'}"
        )
        allowed = ratelimit.check(key, ratelimit.API_LIMIT, ratelimit.API_WINDOW)

    if not allowed:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many requests"},
            headers={"Retry-After": "60"},
        )
    return await call_next(request)


app.include_router(system.router)
app.include_router(health.router)
app.include_router(pgbouncer_router.router)
app.include_router(auth_router.router)
app.include_router(databases.router)
app.include_router(users.router)
app.include_router(tables.router)
app.include_router(backups.router)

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
