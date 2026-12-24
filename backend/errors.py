from __future__ import annotations

from fastapi import HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .services import jobs, tables
from .services.backup import errors as backup_errors


async def validation_exception_handler(
    _: Request, cause: RequestValidationError
) -> JSONResponse:
    messages: list[str] = []
    for error in cause.errors():
        message = str(error.get("msg", "Invalid request")).removeprefix(
            "Value error, "
        )
        location = [
            str(part)
            for part in error.get("loc", ())
            if part not in ("body", "query", "path")
        ]
        if location and error.get("type") != "value_error":
            message = f"{'.'.join(location)}: {message}"
        messages.append(message)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": "; ".join(messages) or "Invalid request"},
    )


def http_for_backup(cause: backup_errors.BackupError) -> HTTPException:
    if isinstance(cause, backup_errors.BackupDisabledError):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif isinstance(cause, backup_errors.BackupNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    elif isinstance(cause, backup_errors.BackupValidationError):
        code = status.HTTP_400_BAD_REQUEST
    elif isinstance(cause, backup_errors.BackupConflictError):
        code = status.HTTP_409_CONFLICT
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(code, str(cause))


def http_for_job(cause: jobs.JobError) -> HTTPException:
    if isinstance(cause, jobs.JobConflictError):
        code = status.HTTP_409_CONFLICT
    elif isinstance(cause, jobs.JobNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    elif isinstance(cause, jobs.JobUnavailableError):
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(code, str(cause))


def http_for_table(cause: tables.TableError) -> HTTPException:
    if isinstance(cause, tables.TableNotFoundError):
        code = status.HTTP_404_NOT_FOUND
    elif isinstance(cause, tables.TableTimeoutError):
        code = status.HTTP_504_GATEWAY_TIMEOUT
    else:
        code = status.HTTP_500_INTERNAL_SERVER_ERROR
    return HTTPException(code, str(cause))
