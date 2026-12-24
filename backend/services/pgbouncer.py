"""Keep PgBouncer's HBA rules in sync with the managed users.

Every user is allowed from any IP (the simplified setup has no allowlist UI).
After writing the file, PgBouncer is told to RELOAD through its admin console —
no process restarts, no signal files.
"""

from __future__ import annotations

import time

import psycopg2

from .. import config, db

BASE_RULES = """# Managed by pgmanager - do not edit
host all pgbouncer_auth 172.16.0.0/12 trust
host all pgbouncer_auth 192.168.0.0/16 trust
host all pgbouncer_auth 10.0.0.0/8 trust
host all pgmanager 172.16.0.0/12 scram-sha-256
host all pgmanager 192.168.0.0/16 scram-sha-256
host all pgmanager 10.0.0.0/8 scram-sha-256"""


def reload() -> None:
    deadline = time.monotonic() + 30
    while True:
        try:
            connection = psycopg2.connect(
                host="pgbouncer",
                port=6432,
                dbname="pgbouncer",
                user="pgbouncer_auth",
                connect_timeout=3,
                sslmode="require",
            )
            break
        except psycopg2.Error:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)

    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("RELOAD")
    finally:
        connection.close()


def render_hba(users: list[tuple[str, str]]) -> str:
    """Build the complete HBA file for a list of (username, database) pairs."""
    lines = [BASE_RULES]
    for username, database_name in users:
        lines.append(f"host {database_name} {username} 0.0.0.0/0 scram-sha-256")
        lines.append(f"host {database_name} {username} ::0/0 scram-sha-256")
    lines.append("host all all 0.0.0.0/0 reject")
    lines.append("host all all ::0/0 reject")
    return "\n".join(lines) + "\n"


def sync() -> None:
    users = db.run(
        "SELECT username, database_name FROM managed_users ORDER BY username"
    )
    config.HBA_PATH.write_text(render_hba(users))
    reload()
