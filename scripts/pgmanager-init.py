#!/usr/bin/env python3
"""First-boot initialization for the simplified pgmanager.

Generates the internal PostgreSQL and PgBouncer passwords, stores them in the
data volume, creates the pgbouncer_auth lookup function, and locks down system
databases. No secrets come from .env — that file only holds the panel login.
"""

import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

DATA_DIR = Path("/var/lib/postgresql/data")
PASSWORD_FILE = DATA_DIR / "pgmanager-password"
AUTH_PASSWORD_FILE = DATA_DIR / "pgbouncer-auth-password"


def fatal(msg: str) -> None:
    print(f"FATAL: {msg}", file=sys.stderr)
    sys.exit(1)


def get_super_user() -> str:
    return os.environ.get("POSTGRES_USER", "postgres")


def get_db_name() -> str:
    return os.environ.get("POSTGRES_DB", "postgres")


def run_sql(sql: str, dbname: str = None) -> None:
    super_user = get_super_user()
    if dbname is None:
        dbname = get_db_name()
    result = subprocess.run(
        ["psql", "-v", "ON_ERROR_STOP=1", "-U", super_user, "-d", dbname, "-c", sql],
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"psql failed: {result.stderr.decode().strip()}")


def generate_password() -> str:
    return secrets.token_urlsafe(32)


def read_or_create_password(path: Path) -> str:
    if path.exists():
        value = path.read_text().strip()
        if value:
            return value
    return generate_password()


def write_password_file(path: Path, value: str) -> None:
    path.write_text(value)
    path.chmod(0o600)


def ensure_pgmanager_user(pg_pass: str) -> None:
    super_user = get_super_user()
    print(f"pgmanager-init: ensuring {super_user} user...")
    run_sql(f"ALTER USER {super_user} PASSWORD '{pg_pass}'")


def ensure_database() -> None:
    super_user = get_super_user()
    db_name = get_db_name()
    print(f"pgmanager-init: ensuring {db_name} database...")
    run_sql(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_database WHERE datname = '{db_name}') THEN
                CREATE DATABASE {db_name};
            END IF;
        END
        $$;
    """)
    run_sql(f"ALTER DATABASE {db_name} OWNER TO {super_user}")


def ensure_pgbouncer_auth(auth_pass: str) -> None:
    super_user = get_super_user()
    db_name = get_db_name()
    print("pgmanager-init: ensuring pgbouncer_auth user and function...")
    sql = f"""
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'pgbouncer_auth') THEN
            CREATE USER pgbouncer_auth WITH PASSWORD '{auth_pass}';
        ELSE
            ALTER USER pgbouncer_auth WITH PASSWORD '{auth_pass}';
        END IF;
    END
    $$;

    GRANT CONNECT ON DATABASE {db_name} TO pgbouncer_auth;
    GRANT USAGE ON SCHEMA public TO pgbouncer_auth;

    CREATE OR REPLACE FUNCTION public.pgbouncer_get_user(p_username TEXT)
    RETURNS TABLE (username TEXT, password TEXT)
    SECURITY DEFINER
    AS $$
    BEGIN
        RETURN QUERY
        SELECT r.rolname::TEXT, r.rolpassword::TEXT
        FROM pg_authid r
        WHERE r.rolname = p_username
          AND r.rolcanlogin = true
          AND r.rolname != '{super_user}';
    END;
    $$ LANGUAGE plpgsql;

    REVOKE ALL ON FUNCTION public.pgbouncer_get_user(TEXT) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION public.pgbouncer_get_user(TEXT) TO pgbouncer_auth;
    """
    run_sql(sql)


def ensure_hba_rules() -> None:
    """Replace the default catch-all rule with scoped Docker-network rules."""
    hba_file = DATA_DIR / "pg_hba.conf"
    content = hba_file.read_text()

    if "# pgmanager-init: managed" in content:
        print("pgmanager-init: HBA rules already configured")
        return

    new_rules = (
        "# pgmanager-init: managed (scram-sha-256 auth)\n"
        "host all pgmanager 172.16.0.0/12 scram-sha-256\n"
        "host all pgmanager 192.168.0.0/16 scram-sha-256\n"
        "host all pgmanager 10.0.0.0/8 scram-sha-256\n"
        "host all pgbouncer_auth 172.16.0.0/12 trust\n"
        "host all pgbouncer_auth 192.168.0.0/16 trust\n"
        "host all pgbouncer_auth 10.0.0.0/8 trust\n"
        "host all all 172.16.0.0/12 scram-sha-256\n"
        "host all all 192.168.0.0/16 scram-sha-256\n"
        "host all all 10.0.0.0/8 scram-sha-256\n"
        "host replication pgmanager 172.16.0.0/12 scram-sha-256\n"
        "host replication pgmanager 192.168.0.0/16 scram-sha-256\n"
        "host replication pgmanager 10.0.0.0/8 scram-sha-256\n"
    )
    content, count = re.subn(
        r"host\s+all\s+all\s+all\s+scram-sha-256",
        new_rules.rstrip(),
        content,
    )
    if count != 1:
        raise RuntimeError(
            f"Expected exactly one default scram-sha-256 HBA rule, found {count}"
        )
    hba_file.write_text(content)
    print("pgmanager-init: HBA rules updated")


def revoke_system_db_connect() -> None:
    print("pgmanager-init: revoking CONNECT on system databases from PUBLIC...")
    run_sql("REVOKE CONNECT ON DATABASE postgres FROM PUBLIC", dbname="postgres")
    run_sql("REVOKE CONNECT ON DATABASE template1 FROM PUBLIC", dbname="template1")


def main() -> int:
    print("pgmanager-init: starting...")

    pg_pass = read_or_create_password(PASSWORD_FILE)
    auth_pass = read_or_create_password(AUTH_PASSWORD_FILE)

    try:
        write_password_file(PASSWORD_FILE, pg_pass)
        write_password_file(AUTH_PASSWORD_FILE, auth_pass)
        ensure_pgmanager_user(pg_pass)
        ensure_database()
        ensure_pgbouncer_auth(auth_pass)
        ensure_hba_rules()
        revoke_system_db_connect()
        print("pgmanager-init: all checks passed")
    except Exception as exc:
        print(f"pgmanager-init: ERROR: {exc}", file=sys.stderr)
        return 1

    print("pgmanager-init: done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
