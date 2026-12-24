from __future__ import annotations

import secrets
import time

from fastapi import HTTPException, Request, status

SESSION_COOKIE = "pgmanager_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
_sessions: dict[str, float] = {}


def _prune_expired_sessions() -> None:
    now = time.monotonic()
    expired = [token for token, expiry in _sessions.items() if expiry <= now]
    for token in expired:
        del _sessions[token]


def create_session() -> str:
    _prune_expired_sessions()
    token = secrets.token_urlsafe(32)
    _sessions[token] = time.monotonic() + SESSION_TTL_SECONDS
    return token


def delete_session(token: str) -> None:
    _sessions.pop(token, None)


def require_session(request: Request) -> str:
    _prune_expired_sessions()
    token = request.cookies.get(SESSION_COOKIE)
    if token is None or token not in _sessions:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )
    return token
