#!/bin/sh
# Strict validation of .env. The .env file is the single source of truth:
# Compose reads COMPOSE_PROFILES and NETWORK_EXTERNAL directly from it. This
# script only checks values and fails loudly; it exports nothing.
set -eu

[ -n "${username:-}" ] || { echo "validate-env: username is not set in .env" >&2; exit 1; }
[ -n "${password:-}" ] || { echo "validate-env: password is not set in .env" >&2; exit 1; }
[ -n "${COMPOSE_PROFILES:-}" ] || { echo "validate-env: COMPOSE_PROFILES is not set (e.g. lan,cloudflared)" >&2; exit 1; }
[ -n "${NETWORK_EXTERNAL:-}" ] || { echo "validate-env: NETWORK_EXTERNAL is not set (true|false)" >&2; exit 1; }

case "$NETWORK_EXTERNAL" in
    true|false) ;;
    *) echo "validate-env: NETWORK_EXTERNAL must be exactly 'true' or 'false' (got '$NETWORK_EXTERNAL')" >&2; exit 1 ;;
esac

# Only lan, internal and cloudflared are valid profile names.
# lan and internal both publish host port 8081, so they are mutually exclusive.
HAS_LAN=0
HAS_INTERNAL=0
OLD_IFS=$IFS
IFS=','
for profile in $COMPOSE_PROFILES; do
    case "$profile" in
        lan) HAS_LAN=1 ;;
        internal) HAS_INTERNAL=1 ;;
        cloudflared) ;;
        *) echo "validate-env: unknown profile '$profile' in COMPOSE_PROFILES" >&2; exit 1 ;;
    esac
done
IFS=$OLD_IFS

if [ "$HAS_LAN" -eq 1 ] && [ "$HAS_INTERNAL" -eq 1 ]; then
    echo "validate-env: COMPOSE_PROFILES cannot include both lan and internal (both publish host port 8081)" >&2
    exit 1
fi

# cloudflared active requires the token and a public host.
case ",$COMPOSE_PROFILES," in
    *,cloudflared,*)
        [ -n "${TUNNEL_TOKEN:-}" ] || { echo "validate-env: TUNNEL_TOKEN is required when cloudflared profile is active" >&2; exit 1; }
        [ -n "${PGMANAGER_HOST:-}" ] || { echo "validate-env: PGMANAGER_HOST is required when cloudflared profile is active" >&2; exit 1; }
        ;;
esac

# S3 vars are all-or-nothing; endpoint optional.
S3_SET_COUNT=0
S3_MISSING=""
for var in S3_BUCKET S3_REGION S3_ACCESS_KEY_ID S3_SECRET_ACCESS_KEY; do
    eval "_value=\${$var:-}"
    if [ -n "$_value" ]; then
        S3_SET_COUNT=$((S3_SET_COUNT + 1))
    else
        S3_MISSING="$S3_MISSING $var"
    fi
done
if [ "$S3_SET_COUNT" -ne 0 ] && [ "$S3_SET_COUNT" -ne 4 ]; then
    echo "validate-env: S3 backup settings are incomplete, missing:$S3_MISSING (set all S3 variables or leave them all unset)" >&2
    exit 1
fi
BACKUP_STORAGE=disabled
[ "$S3_SET_COUNT" -eq 4 ] && BACKUP_STORAGE=s3

# Optional backup encryption key: empty disables encryption, otherwise 64 hex chars.
BACKUP_ENCRYPTION=disabled
if [ -n "${BACKUP_ENCRYPTION_KEY:-}" ]; then
    case "$BACKUP_ENCRYPTION_KEY" in
        *[!0-9a-fA-F]*|"")
            echo "validate-env: BACKUP_ENCRYPTION_KEY must be exactly 64 hexadecimal characters (a 32-byte key)" >&2
            exit 1
            ;;
    esac
    if [ "${#BACKUP_ENCRYPTION_KEY}" -ne 64 ]; then
        echo "validate-env: BACKUP_ENCRYPTION_KEY must be exactly 64 hexadecimal characters (a 32-byte key)" >&2
        exit 1
    fi
    BACKUP_ENCRYPTION=configured
fi

echo "validate-env: profiles='$COMPOSE_PROFILES' network_external=$NETWORK_EXTERNAL backup_storage=$BACKUP_STORAGE backup_encryption=$BACKUP_ENCRYPTION"
