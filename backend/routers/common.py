from __future__ import annotations

from fastapi import HTTPException, status

from .. import config, db


def check_name(value: str, label: str = "name") -> str:
    if not config.NAME_RE.match(value or ""):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Invalid {label}: start with a letter or underscore, then use "
            "letters, numbers, underscores or hyphens",
        )
    return value


def check_database(name: str) -> str:
    name = check_name(name, "database name")
    if name in config.PROTECTED_DATABASES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Database is protected")
    return name


def require_database_exists(name: str) -> None:
    if not db.run(
        "SELECT 1 FROM pg_database WHERE datname = %s AND datistemplate = false",
        (name,),
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database not found")
