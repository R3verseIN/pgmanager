#!/bin/sh
set -eu

echo "pgmanager-pgbouncer: reading passwords from files..."
PGMGR_PASS=$(cat /var/lib/postgresql/data/pgmanager-password)
AUTH_PASS=$(cat /var/lib/postgresql/data/pgbouncer-auth-password)
printf '"pgbouncer_auth" "%s"\n"pgmanager" "%s"\n' "$AUTH_PASS" "$PGMGR_PASS" \
    > /etc/pgbouncer/userlist.txt

cp /etc/pgbouncer/pgbouncer.ini /etc/pgbouncer/shared/pgbouncer.ini

# The app writes tuning overrides here; touch it before PgBouncer starts so
# existing shared volumes never fail on the %include directive.
TUNING=/etc/pgbouncer/shared/pgbouncer-tuning.ini
[ -f "$TUNING" ] || printf '# Managed by pgmanager - do not edit\n' > "$TUNING"

# Require TLS from clients using the self-signed cert generated on first boot.
CERT=/var/lib/postgresql/data/pgmanager.crt
KEY=/var/lib/postgresql/data/pgmanager.key
if [ ! -f "$CERT" ] || [ ! -f "$KEY" ]; then
    echo "pgmanager-pgbouncer: TLS certificate not found in data volume" >&2
    exit 1
fi

# Publish a world-readable copy for consumers outside the postgres user
# (e.g. cloudflared verifying the panel origin). This container runs as root
# and owns the shared volume, unlike the db container which runs as postgres.
cp "$CERT" /etc/pgbouncer/shared/pgmanager.crt
chmod 644 /etc/pgbouncer/shared/pgmanager.crt

cat >> /etc/pgbouncer/shared/pgbouncer.ini <<EOF

client_tls_sslmode = require
client_tls_cert_file = $CERT
client_tls_key_file = $KEY
EOF

pgbouncer /etc/pgbouncer/shared/pgbouncer.ini &
PID=$!
echo "pgmanager-pgbouncer: started (PID $PID)"

trap 'echo "pgmanager-pgbouncer: shutting down..."; kill -TERM "$PID"' SIGTERM SIGINT
wait "$PID"
