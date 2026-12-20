"""Environment and file-path configuration.

Every required value is required. Nothing silently falls back to a default if
the deployment is misconfigured. The .env file is the single source of truth;
Compose reads COMPOSE_PROFILES and the network vars directly from it too.
"""

from __future__ import annotations

import os
from pathlib import Path


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Required environment variable '{name}' is not set")
    return value


def boolean(name: str) -> bool:
    value = required(name)
    if value not in ("true", "false"):
        raise RuntimeError(f"{name} must be exactly 'true' or 'false' (got '{value}')")
    return value == "true"


# Panel login — the only two values that live in .env
PANEL_USERNAME = required("username")
PANEL_PASSWORD = required("password")

# Internal PostgreSQL connection. The superuser password is generated on first
# boot and stored in the data volume, never in .env.
PGHOST = required("PGHOST")
PGPORT = int(required("PGPORT"))
PGUSER = required("PGUSER")
PGDATABASE = required("PGDATABASE")

# Compose-native profile list; the same .env value Compose uses to decide which
# profiled services start. Only lan and cloudflared are valid.
COMPOSE_PROFILES = required("COMPOSE_PROFILES")
_profiles = {p.strip() for p in COMPOSE_PROFILES.split(",") if p.strip()}
_invalid = _profiles - {"lan", "cloudflared"}
if _invalid:
    raise RuntimeError(f"COMPOSE_PROFILES contains unknown profiles: {sorted(_invalid)}")

# Network: external (name + external=true) or private (stack-scoped).
NETWORK_EXTERNAL = boolean("NETWORK_EXTERNAL")

# Public host:port for the cloudflared connection string. Required only when
# the cloudflared profile is active.
PGMANAGER_HOST = os.getenv("PGMANAGER_HOST", "")

# Which access paths are enabled, derived from the same values Compose uses.
ENABLE_LAN = "lan" in _profiles
ENABLE_CLOUDFLARED = "cloudflared" in _profiles
ENABLE_NETWORK = NETWORK_EXTERNAL

if ENABLE_CLOUDFLARED and not PGMANAGER_HOST:
    raise RuntimeError(
        "PGMANAGER_HOST is required when COMPOSE_PROFILES includes cloudflared"
    )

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
