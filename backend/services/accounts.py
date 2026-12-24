"""Managed database account types: full (owner), app (DML), readonly."""

from __future__ import annotations

from typing import Literal

from psycopg2 import sql

from .. import db

AccountType = Literal["full", "app", "readonly"]

_KIND_VERBS = {
    "r": "TABLE",
    "p": "TABLE",
    "v": "VIEW",
    "m": "MATERIALIZED VIEW",
    "f": "FOREIGN TABLE",
    "S": "SEQUENCE",
}


def _default_privileges(
    database: str,
    username: str,
    owner_username: str | None,
    privileges: str,
    objects: str,
) -> None:
    # privileges/objects are internal constants chosen by grant_for_type.
    for_role = (
        sql.SQL(" FOR ROLE {}").format(sql.Identifier(owner_username))
        if owner_username
        else sql.SQL("")
    )
    db.run(
        sql.SQL("ALTER DEFAULT PRIVILEGES{} IN SCHEMA public GRANT {} ON {} TO {}").format(
            for_role,
            sql.SQL(privileges),
            sql.SQL(objects),
            sql.Identifier(username),
        ),
        dbname=database,
    )


def grant_for_type(
    database: str,
    username: str,
    account_type: str,
    owner_username: str | None = None,
) -> None:
    role = sql.Identifier(username)
    db.run(
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database), role
        )
    )
    if account_type == "full":
        return
    if account_type == "app":
        db.run(
            sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(role),
            dbname=database,
        )
        db.run(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}"
            ).format(role),
            dbname=database,
        )
        db.run(
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                role
            ),
            dbname=database,
        )
        _default_privileges(
            database, username, owner_username,
            "SELECT, INSERT, UPDATE, DELETE", "TABLES",
        )
        _default_privileges(
            database, username, owner_username, "USAGE, SELECT", "SEQUENCES"
        )
        return
    if account_type == "readonly":
        db.run(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role),
            dbname=database,
        )
        db.run(
            sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(role),
            dbname=database,
        )
        _default_privileges(database, username, owner_username, "SELECT", "TABLES")
        return
    raise ValueError(f"Unknown account type: {account_type!r}")


def transfer_ownership(
    database: str, to_user: str, from_user: str | None = None
) -> None:
    """Make to_user own the database, public schema, and public objects.

    With from_user set, only objects currently owned by that user move.
    """
    db.run(
        sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
            sql.Identifier(database), sql.Identifier(to_user)
        )
    )
    db.run(
        sql.SQL("ALTER SCHEMA public OWNER TO {}").format(sql.Identifier(to_user)),
        dbname=database,
    )
    if from_user is not None:
        condition = "c.relowner = (SELECT oid FROM pg_roles WHERE rolname = %s)"
        params: tuple[str, ...] = (from_user,)
        func_condition = "p.proowner = (SELECT oid FROM pg_roles WHERE rolname = %s)"
    else:
        condition = "c.relowner <> (SELECT oid FROM pg_roles WHERE rolname = %s)"
        params = (to_user,)
        func_condition = "p.proowner <> (SELECT oid FROM pg_roles WHERE rolname = %s)"

    objects = db.run(
        f"""
        SELECT n.nspname, c.relname, c.relkind
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
          AND {condition}
        ORDER BY c.relname
        """,
        params,
        dbname=database,
    )
    for schema_name, relname, relkind in objects:
        db.run(
            sql.SQL("ALTER {} {} OWNER TO {}").format(
                sql.SQL(_KIND_VERBS[relkind]),
                sql.SQL("{}.{}").format(
                    sql.Identifier(schema_name), sql.Identifier(relname)
                ),
                sql.Identifier(to_user),
            ),
            dbname=database,
        )

    routines = db.run(
        f"""
        SELECT p.proname, pg_get_function_identity_arguments(p.oid), p.prokind
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public' AND p.prokind IN ('f', 'p') AND {func_condition}
        ORDER BY p.proname
        """,
        params,
        dbname=database,
    )
    for proname, args, prokind in routines:
        verb = "FUNCTION" if prokind == "f" else "PROCEDURE"
        db.run(
            sql.SQL("ALTER {} {}({}) OWNER TO {}").format(
                sql.SQL(verb),
                sql.Identifier(proname),
                sql.SQL(args),
                sql.Identifier(to_user),
            ),
            dbname=database,
        )


def find_full_owner(database: str, exclude_username: str | None = None) -> str | None:
    if exclude_username is not None:
        rows = db.run(
            "SELECT username FROM managed_users WHERE database_name = %s "
            "AND account_type = 'full' AND username <> %s",
            (database, exclude_username),
        )
    else:
        rows = db.run(
            "SELECT username FROM managed_users WHERE database_name = %s "
            "AND account_type = 'full'",
            (database,),
        )
    return str(rows[0][0]) if rows else None


def apply_existing_users(database: str, owner_username: str) -> None:
    rows = db.run(
        "SELECT username, account_type FROM managed_users WHERE database_name = %s "
        "AND username <> %s",
        (database, owner_username),
    )
    for username, account_type in rows:
        grant_for_type(database, username, account_type, owner_username=owner_username)


def regrant_after_restore(database: str) -> None:
    rows = db.run(
        "SELECT username, account_type FROM managed_users WHERE database_name = %s",
        (database,),
    )
    full_owner = next((u for u, t in rows if t == "full"), None)
    if full_owner is not None:
        transfer_ownership(database, full_owner)
    for username, account_type in rows:
        grant_for_type(
            database, username, account_type, owner_username=full_owner
        )
