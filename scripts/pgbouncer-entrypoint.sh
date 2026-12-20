#!/bin/sh
set -eu

echo "pgmanager-pgbouncer: reading passwords from files..."
PGMGR_PASS=$(cat /var/lib/postgresql/data/pgmanager-password)
AUTH_PASS=$(cat /var/lib/postgresql/data/pgbouncer-auth-password)
printf '"pgbouncer_auth" "%s"\n"pgmanager" "%s"\n' "$AUTH_PASS" "$PGMGR_PASS" \
    > /etc/pgbouncer/userlist.txt

cp /etc/pgbouncer/pgbouncer.ini /etc/pgbouncer/shared/pgbouncer.ini

pgbouncer /etc/pgbouncer/shared/pgbouncer.ini &
PID=$!
echo "pgmanager-pgbouncer: started (PID $PID)"

trap 'echo "pgmanager-pgbouncer: shutting down..."; kill -TERM "$PID"' SIGTERM SIGINT
wait "$PID"
