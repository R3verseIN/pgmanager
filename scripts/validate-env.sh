#!/bin/sh
# Strict startup gate, sourced by make so exports reach docker compose.
set -eu

fail() {
    echo "validate-env: $1" >&2
    return 1 2>/dev/null || exit 1
}

[ -n "${username:-}" ] || { echo "validate-env: username is not set in .env" >&2; exit 1; }
[ -n "${password:-}" ] || { echo "validate-env: password is not set in .env" >&2; exit 1; }
[ -n "${ENABLE_LAN:-}" ] || { echo "validate-env: ENABLE_LAN is not set (true|false)" >&2; exit 1; }
[ -n "${ENABLE_CLOUDFLARED:-}" ] || { echo "validate-env: ENABLE_CLOUDFLARED is not set (true|false)" >&2; exit 1; }
[ -n "${ENABLE_NETWORK:-}" ] || { echo "validate-env: ENABLE_NETWORK is not set (true|false)" >&2; exit 1; }

for var in ENABLE_LAN ENABLE_CLOUDFLARED ENABLE_NETWORK; do
    eval "value=\$$var"
    case "$value" in
        true|false) ;;
        *) echo "validate-env: $var must be exactly 'true' or 'false' (got '$value')" >&2; exit 1 ;;
    esac
done

if [ "$ENABLE_CLOUDFLARED" = "true" ]; then
    [ -n "${TUNNEL_TOKEN:-}" ] || { echo "validate-env: TUNNEL_TOKEN is required when ENABLE_CLOUDFLARED=true" >&2; exit 1; }
    [ -n "${PGMANAGER_HOST:-}" ] || { echo "validate-env: PGMANAGER_HOST is required when ENABLE_CLOUDFLARED=true" >&2; exit 1; }
fi

profiles=""
if [ "$ENABLE_LAN" = "true" ]; then
    profiles="lan"
fi
if [ "$ENABLE_CLOUDFLARED" = "true" ]; then
    if [ -n "$profiles" ]; then
        profiles="$profiles,cloudflared"
    else
        profiles="cloudflared"
    fi
fi

if [ "$ENABLE_NETWORK" = "true" ]; then
    NETWORK_NAME="pgmanager"
    NETWORK_EXTERNAL="true"
else
    NETWORK_NAME="pgmanager_default"
    NETWORK_EXTERNAL="false"
fi

export COMPOSE_PROFILES="$profiles"
export NETWORK_NAME
export NETWORK_EXTERNAL

echo "validate-env: profiles='$profiles' network='$NETWORK_NAME' external=$NETWORK_EXTERNAL"
