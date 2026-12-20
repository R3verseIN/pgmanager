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

# Public host:port for the cloudflared connection string. Strictly required by
# the env gate when cloudflared is enabled.
PGMANAGER_HOST = os.getenv("PGMANAGER_HOST", "")

def boolean(name: str) -> bool:
    value = required(name)
    if value not in ("true", "false"):
        raise RuntimeError(f"{name} must be exactly 'true' or 'false' (got '{value}')")
    return value == "true"


# Which access paths are enabled. The UI shows a connection string for every
# enabled path so users can pick the one that reaches them.
ENABLE_LAN = boolean("ENABLE_LAN")
ENABLE_CLOUDFLARED = boolean("ENABLE_CLOUDFLARED")
ENABLE_NETWORK = boolean("ENABLE_NETWORK")

if ENABLE_CLOUDFLARED and not PGMANAGER_HOST:
    raise RuntimeError("PGMANAGER_HOST is required when ENABLE_CLOUDFLARED=true")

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
