#!/bin/sh
set -e

# === FIRST PASS (root): switch to postgres user ===
if [ "$(id -u)" = '0' ]; then
    exec gosu postgres "$0" "$@"
fi

# === SECOND PASS (postgres): PostgreSQL lifecycle ===
PGDATA=/var/lib/postgresql/data

if [ ! -f "$PGDATA/PG_VERSION" ]; then
    echo "pgmanager: first start, initializing via official entrypoint..."
    # The official entrypoint runs initdb, then /docker-entrypoint-initdb.d/
    # which generates the cert and initialises the database.
    exec /usr/local/bin/docker-entrypoint.sh "$@"
fi

# Subsequent start: ensure the cert is present and still valid, then boot.
python3 /usr/local/bin/ensure-cert.py
echo "pgmanager: starting PostgreSQL..."
exec postgres -D "$PGDATA"
