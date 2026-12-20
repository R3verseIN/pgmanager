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

# Only lan and cloudflared are valid profile names.
OLD_IFS=$IFS
IFS=','
for profile in $COMPOSE_PROFILES; do
    case "$profile" in
        lan|cloudflared) ;;
        *) echo "validate-env: unknown profile '$profile' in COMPOSE_PROFILES" >&2; exit 1 ;;
    esac
done
IFS=$OLD_IFS

# cloudflared active requires the token and a public host.
case ",$COMPOSE_PROFILES," in
    *,cloudflared,*)
        [ -n "${TUNNEL_TOKEN:-}" ] || { echo "validate-env: TUNNEL_TOKEN is required when cloudflared profile is active" >&2; exit 1; }
        [ -n "${PGMANAGER_HOST:-}" ] || { echo "validate-env: PGMANAGER_HOST is required when cloudflared profile is active" >&2; exit 1; }
        ;;
esac

# S3 backups are all-or-nothing: leave every S3 value unset to disable the
# backup/restore features, or set bucket, region, and both keys. A partial
# group is a misconfiguration, never a silent guess. S3_ENDPOINT_URL is
# optional (empty = AWS S3) and does not count toward the group.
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

echo "validate-env: profiles='$COMPOSE_PROFILES' network_external=$NETWORK_EXTERNAL backup_storage=$BACKUP_STORAGE"
