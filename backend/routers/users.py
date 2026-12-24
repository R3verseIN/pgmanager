from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from psycopg2 import sql

from .. import config, db
from ..auth import require_session
from ..models import (
    CreateUserRequest,
    ManagedUser,
    OkResponse,
    ResetPasswordRequest,
    SetAccessRequest,
)
from ..services import accounts, pgbouncer
from .common import check_name

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", operation_id="listUsers")
def list_users(
    _: str = Depends(require_session),
) -> list[ManagedUser]:
    rows = db.run(
        """
        SELECT u.username, u.database_name, u.account_type,
               COALESCE(u.account_type = 'full' AND r.rolname = u.username, false)
        FROM managed_users u
        LEFT JOIN pg_database d ON d.datname = u.database_name
        LEFT JOIN pg_roles r ON r.oid = d.datdba
        ORDER BY u.username
        """
    )
    return [
        ManagedUser(
            username=user,
            database=database,
            account_type=account_type,
            is_owner=is_owner,
        )
        for user, database, account_type, is_owner in rows
    ]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    operation_id="createUser",
)
def create_user(
    req: CreateUserRequest,
    _: str = Depends(require_session),
) -> ManagedUser:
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

    role = sql.Identifier(username)
    db.run(
        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            role, sql.Literal(req.password)
        )
    )
    db.run(
        "INSERT INTO managed_users (username, database_name, account_type) "
        "VALUES (%s, %s, %s)",
        (username, database, req.account_type),
    )
    accounts.sync_database(database)
    pgbouncer.sync()
    return ManagedUser(
        username=username,
        database=database,
        account_type=req.account_type,
        is_owner=(
            req.account_type == "full"
            and accounts.database_owner(database) == username
        ),
    )


@router.patch("/{username}/password", operation_id="resetUserPassword")
def reset_user_password(
    username: str,
    req: ResetPasswordRequest,
    _: str = Depends(require_session),
) -> OkResponse:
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


@router.patch("/{username}/access", operation_id="setFullAccess")
def set_full_access(
    username: str,
    req: SetAccessRequest,
    _: str = Depends(require_session),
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
        db.run(
            "UPDATE managed_users SET account_type = 'full' WHERE username = %s",
            (username,),
        )
        accounts.sync_database(database)
    return ManagedUser(
        username=username,
        database=database,
        account_type="full",
        is_owner=accounts.database_owner(database) == username,
    )


@router.delete("/{username}", operation_id="deleteUser")
def delete_user(
    username: str,
    _: str = Depends(require_session),
) -> OkResponse:
    username = check_name(username, "username")
    row = db.run(
        "SELECT database_name FROM managed_users WHERE username = %s",
        (username,),
    )
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    database = row[0][0]
    accounts.remove_account(database, username)
    pgbouncer.sync()
    return OkResponse(ok=True)
