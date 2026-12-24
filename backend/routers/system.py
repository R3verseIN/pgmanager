from __future__ import annotations

from fastapi import APIRouter

from .. import config
from ..models import AppConfig, OkResponse

router = APIRouter()


@router.get("/health", include_in_schema=False)
def health() -> OkResponse:
    return OkResponse(ok=True)


@router.get("/api/config", operation_id="getConfig", tags=["config"])
def public_config() -> AppConfig:
    return AppConfig(
        enable_lan=config.ENABLE_LAN,
        enable_internal=config.ENABLE_INTERNAL,
        enable_cloudflared=config.ENABLE_CLOUDFLARED,
        enable_network=config.ENABLE_NETWORK,
        cloudflared_host=config.PGMANAGER_HOST,
        backup_enabled=config.BACKUP_ENABLED,
    )
