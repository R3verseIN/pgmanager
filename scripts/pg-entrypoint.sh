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
    exec /usr/local/bin/docker-entrypoint.sh postgres
fi

echo "pgmanager: starting PostgreSQL..."
exec postgres -D "$PGDATA"
