"""Environment and file-path configuration.

Every required value is required. Nothing silently falls back to a default if
the deployment is misconfigured.
"""

from __future__ import annotations

import os
from pathlib import Path


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Required environment variable '{name}' is not set")
    return value


# Panel login — the only two values that live in .env
PANEL_USERNAME = required("username")
PANEL_PASSWORD = required("password")

# Internal PostgreSQL connection. The superuser password is generated on first
# boot and stored in the data volume, never in .env.
PGHOST = required("PGHOST")
PGPORT = int(required("PGPORT"))
PGUSER = required("PGUSER")
PGDATABASE = required("PGDATABASE")
DATA_DIR = Path("/var/lib/postgresql/data")
SECRET_PATH = DATA_DIR / "pgmanager-password"

# Shared volume with the PgBouncer container
SHARED_DIR = Path("/etc/pgbouncer/shared")
HBA_PATH = SHARED_DIR / "pg_hba.conf"

# Static React build. STATIC_DIR is explicit so tests can point at a temp build.
STATIC_DIR = Path(
    os.environ.get("STATIC_DIR", str(Path(__file__).resolve().parent / "static"))
)

PROTECTED_DATABASES = frozenset({"postgres", "template0", "template1", "pgmanager"})
