"""Environment and file-path configuration.

Every required value is required. Nothing silently falls back to a default if
the deployment is misconfigured. The .env file is the single source of truth;
Compose reads COMPOSE_PROFILES and the network vars directly from it too.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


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
# profiled services start. Only lan, internal and cloudflared are valid.
COMPOSE_PROFILES = required("COMPOSE_PROFILES")
_profiles = {p.strip() for p in COMPOSE_PROFILES.split(",") if p.strip()}
_invalid = _profiles - {"lan", "internal", "cloudflared"}
if _invalid:
    raise RuntimeError(f"COMPOSE_PROFILES contains unknown profiles: {sorted(_invalid)}")
if "lan" in _profiles and "internal" in _profiles:
    raise RuntimeError(
        "COMPOSE_PROFILES cannot include both lan and internal "
        "(both publish host port 8081)"
    )

# Network: external (name + external=true) or private (stack-scoped).
NETWORK_EXTERNAL = boolean("NETWORK_EXTERNAL")

# Public host:port for the cloudflared connection string. Required only when
# the cloudflared profile is active.
PGMANAGER_HOST = os.getenv("PGMANAGER_HOST", "")

# S3 vars are all-or-nothing; empty disables backups. Endpoint optional.
S3_REQUIRED_VARS = (
    "S3_BUCKET",
    "S3_REGION",
    "S3_ACCESS_KEY_ID",
    "S3_SECRET_ACCESS_KEY",
)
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

_KEY_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def parse_backup_encryption_key(value: str | None) -> bytes | None:
    if value is None or value == "":
        return None
    if not _KEY_RE.fullmatch(value):
        raise RuntimeError(
            "BACKUP_ENCRYPTION_KEY must be exactly 64 hexadecimal characters "
            "(a 32-byte key)"
        )
    return bytes.fromhex(value)


BACKUP_ENCRYPTION_KEY = parse_backup_encryption_key(
    os.getenv("BACKUP_ENCRYPTION_KEY")
)

# Which access paths are enabled, derived from the same values Compose uses.
ENABLE_LAN = "lan" in _profiles
ENABLE_INTERNAL = "internal" in _profiles
ENABLE_CLOUDFLARED = "cloudflared" in _profiles
ENABLE_NETWORK = NETWORK_EXTERNAL

if ENABLE_CLOUDFLARED and not PGMANAGER_HOST:
    raise RuntimeError(
        "PGMANAGER_HOST is required when COMPOSE_PROFILES includes cloudflared"
    )

DATA_DIR = Path("/var/lib/postgresql/data")
SECRET_PATH = DATA_DIR / "pgmanager-password"
CERT_PATH = DATA_DIR / "pgmanager.crt"

# Shared volume with the PgBouncer container
SHARED_DIR = Path("/etc/pgbouncer/shared")
HBA_PATH = SHARED_DIR / "pg_hba.conf"

# pgconfig volume path.
CONFIG_DIR = Path(os.environ.get("PGCONFIG_DIR", "/etc/pgmanager"))
BACKUP_SCHEDULES_PATH = CONFIG_DIR / "backup-schedules.json"
PGBOUNCER_TUNING_PATH = CONFIG_DIR / "pgbouncer-tuning.json"
PGBOUNCER_TUNING_INCLUDE = SHARED_DIR / "pgbouncer-tuning.ini"

# Backup/restore scratch space and job concurrency. Temporary files are deleted
# after each operation; the directory can be mounted on a large volume.
BACKUP_TEMP_DIR = Path(os.environ.get("BACKUP_TEMP_DIR", "/tmp/pgmanager"))
_workers_raw = os.environ.get("BACKUP_WORKERS", "1")
try:
    BACKUP_WORKERS = int(_workers_raw)
except ValueError as cause:
    raise RuntimeError(
        f"BACKUP_WORKERS must be a positive integer (got {_workers_raw!r})"
    ) from cause
if BACKUP_WORKERS < 1:
    raise RuntimeError(
        f"BACKUP_WORKERS must be a positive integer (got {_workers_raw!r})"
    )

# Static React build. STATIC_DIR is explicit so tests can point at a temp build.
STATIC_DIR = Path(
    os.environ.get("STATIC_DIR", str(Path(__file__).resolve().parent / "static"))
)

PROTECTED_DATABASES = frozenset({"postgres", "template0", "template1", "pgmanager"})
