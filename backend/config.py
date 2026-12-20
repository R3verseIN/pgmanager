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

# S3 backup storage. The core variables are an all-or-nothing group: leave
# every one unset to disable backups (the panel still runs), or set them all.
# A partial group is a misconfiguration and fails loudly at startup.
# S3_ENDPOINT_URL stays optional (empty = AWS S3) for S3-compatible stores.
S3_REQUIRED_VARS = ("S3_BUCKET", "S3_REGION", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY")
_s3_present = [name for name in S3_REQUIRED_VARS if os.getenv(name)]
BACKUP_ENABLED = len(_s3_present) == len(S3_REQUIRED_VARS)
if _s3_present and not BACKUP_ENABLED:
    _missing = [name for name in S3_REQUIRED_VARS if name not in _s3_present]
    raise RuntimeError(
        "S3 backup settings are incomplete: missing "
        + ", ".join(_missing)
        + " (set every S3 variable, or leave them all unset to disable backups)"
    )
S3_BUCKET = os.getenv("S3_BUCKET", "")
S3_REGION = os.getenv("S3_REGION", "")
S3_ACCESS_KEY_ID = os.getenv("S3_ACCESS_KEY_ID", "")
S3_SECRET_ACCESS_KEY = os.getenv("S3_SECRET_ACCESS_KEY", "")
S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL", "")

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

# pgconfig volume: manager-owned configuration files shared by features that
# need durable settings outside PostgreSQL (currently backup schedules).
# Mounted only into the app container; reused by future features.
CONFIG_DIR = Path(os.environ.get("PGCONFIG_DIR", "/etc/pgmanager"))
BACKUP_SCHEDULES_PATH = CONFIG_DIR / "backup-schedules.json"

# Static React build. STATIC_DIR is explicit so tests can point at a temp build.
STATIC_DIR = Path(
    os.environ.get("STATIC_DIR", str(Path(__file__).resolve().parent / "static"))
)

PROTECTED_DATABASES = frozenset({"postgres", "template0", "template1", "pgmanager"})
