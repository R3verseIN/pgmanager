from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from .. import auth, config
from ..models import LoginRequest, OkResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", operation_id="login")
def login(req: LoginRequest, request: Request, response: Response) -> OkResponse:
    if not req.username or not req.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username and password are required",
        )
    username_valid = secrets.compare_digest(req.username, config.PANEL_USERNAME)
    password_valid = secrets.compare_digest(req.password, config.PANEL_PASSWORD)
    if not (username_valid and password_valid):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    token = auth.create_session()
    response.set_cookie(
        auth.SESSION_COOKIE,
        token,
        max_age=auth.SESSION_TTL_SECONDS,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return OkResponse(ok=True)


@router.post("/logout", operation_id="logout")
def logout(
    request: Request,
    response: Response,
    token: str = Depends(auth.require_session),
) -> OkResponse:
    auth.delete_session(token)
    response.delete_cookie(
        auth.SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return OkResponse(ok=True)


@router.get(
    "/session",
    operation_id="getSession",
    dependencies=[Depends(auth.require_session)],
)
def session() -> OkResponse:
    return OkResponse(ok=True)
