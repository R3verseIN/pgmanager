"""Managed database account types: full (owner/members), app (DML), readonly."""

from __future__ import annotations

from typing import Literal

from psycopg2 import sql

from .. import config, db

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
    owner: str,
    privileges: str,
    objects: str,
) -> None:
    # privileges/objects are internal constants chosen by grant_for_type.
    db.run(
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
            "GRANT {} ON {} TO {}"
        ).format(
            sql.Identifier(owner),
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
    owner: str,
) -> None:
    if account_type == "full":
        raise ValueError("Full accounts are handled by sync_database")
    role = sql.Identifier(username)
    db.run(
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database), role
        )
    )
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
            database, username, owner,
            "SELECT, INSERT, UPDATE, DELETE", "TABLES",
        )
        _default_privileges(
            database, username, owner, "USAGE, SELECT", "SEQUENCES"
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
        _default_privileges(database, username, owner, "SELECT", "TABLES")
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


def database_owner(database: str) -> str:
    rows = db.run(
        """
        SELECT r.rolname
        FROM pg_database d
        JOIN pg_roles r ON r.oid = d.datdba
        WHERE d.datname = %s
        """,
        (database,),
    )
    if not rows:
        raise ValueError(f"Database not found: {database}")
    return str(rows[0][0])


def sync_database(database: str) -> None:
    """Make database permissions match managed_users and actual ownership.

    One full account owns the database; every other full account is a member
    of that owner role. App and readonly accounts are re-granted against the
    real owner so future objects inherit the right privileges.
    """
    owner = database_owner(database)
    rows = db.run(
        "SELECT username, account_type FROM managed_users "
        "WHERE database_name = %s ORDER BY username",
        (database,),
    )
    full_accounts = [username for username, kind in rows if kind == "full"]
    if full_accounts and owner not in full_accounts:
        owner = full_accounts[0]
        transfer_ownership(database, owner)
    for username, account_type in rows:
        if account_type == "full":
            if username != owner:
                db.run(
                    sql.SQL("GRANT {} TO {}").format(
                        sql.Identifier(owner), sql.Identifier(username)
                    )
                )
        else:
            grant_for_type(database, username, account_type, owner)


def restore_access(database: str, previous_owner: str | None) -> None:
    if previous_owner is not None and database_owner(database) != previous_owner:
        transfer_ownership(database, previous_owner)
    sync_database(database)


def remove_account(database: str, username: str) -> None:
    database_exists = bool(
        db.run("SELECT 1 FROM pg_database WHERE datname = %s", (database,))
    )
    ownership_changed = False
    if database_exists and database_owner(database) == username:
        rows = db.run(
            "SELECT username FROM managed_users "
            "WHERE database_name = %s AND account_type = 'full' "
            "AND username <> %s ORDER BY username",
            (database, username),
        )
        replacement = str(rows[0][0]) if rows else config.PGUSER
        transfer_ownership(database, replacement, from_user=username)
        ownership_changed = True

    role = sql.Identifier(username)
    if database_exists:
        db.run(sql.SQL("DROP OWNED BY {}").format(role), dbname=database)
    db.run(sql.SQL("DROP ROLE IF EXISTS {}").format(role))
    db.run("DELETE FROM managed_users WHERE username = %s", (username,))
    if ownership_changed:
        sync_database(database)
