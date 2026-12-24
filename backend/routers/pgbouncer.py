from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from ..auth import require_session
from ..models import PgBouncerTuning
from ..services import pgbouncer

router = APIRouter(prefix="/api/pgbouncer", tags=["pgbouncer"])


def _raise_http(cause: pgbouncer.PgBouncerError) -> HTTPException:
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(cause))


@router.get("/tuning", operation_id="getPgBouncerTuning")
def get_tuning(
    _: str = Depends(require_session),
) -> PgBouncerTuning:
    try:
        return pgbouncer.load_tuning()
    except pgbouncer.PgBouncerError as cause:
        raise _raise_http(cause) from cause


@router.put("/tuning", operation_id="savePgBouncerTuning")
def save_tuning(
    req: PgBouncerTuning,
    _: str = Depends(require_session),
) -> PgBouncerTuning:
    try:
        return pgbouncer.save_tuning(req)
    except pgbouncer.PgBouncerError as cause:
        raise _raise_http(cause) from cause
