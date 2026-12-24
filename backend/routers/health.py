from __future__ import annotations

from fastapi import APIRouter, Depends

from ..auth import require_session
from ..models import SystemHealth
from ..services import health

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("", operation_id="getHealthStatus")
def health_status(
    _: str = Depends(require_session),
) -> SystemHealth:
    return SystemHealth.model_validate(health.get_system_health())
