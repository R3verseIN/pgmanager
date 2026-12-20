# Architecture

pgmanager is four containers: HAProxy, a small Python/FastAPI app, PostgreSQL 17, and PgBouncer.

## Network model

```
Browser ──HTTP──────┐
                    ├─ HAProxy :8081 ──HTTP─────▶ app :8080  (SPA + API)
App client ──PG─────┘                └─PG bytes──▶ PgBouncer :6432 ──▶ db :5432
```

Only HAProxy's port 8081 is published. HAProxy inspects the first bytes of each connection: HTTP requests go to the app, PostgreSQL Startup/SSLRequest messages go to PgBouncer. The raw PostgreSQL port is never published to the host.

Because both protocols share one port, the UI derives connection strings from the URL in the browser's address bar: host and port come from `window.location`, and the scheme is `postgresql://` with `sslmode=disable`. A user who opens the panel at `http://host:8081` gets a connection string pointing at `host:8081`.

The app connects to `db:5432` directly over the private Docker network. This is required because `CREATE DATABASE` and `CREATE ROLE` cannot be executed through a transaction-pooled PgBouncer session. This connection is internal and does not expose the database.

## Authentication

The panel has one account. `.env` holds only `username` and `password`. `POST /api/auth/login` checks them and issues a server-side session (in-memory token, 12-hour expiry, `HttpOnly; SameSite=Strict` cookie); every `/api/*` route except login requires it, and logout deletes the token server-side. There are no roles or user tables in the panel. Restarting the app ends all sessions.

PostgreSQL's superuser password and PgBouncer's auth-user password are generated on first boot and written to the data volume. Nothing about them lives in `.env`.

## Account and database creation

Creating an account:

1. Validates the name and checks that the target database exists.
2. Creates a login role with the given password.
3. Grants `CONNECT` on the database and `USAGE` on `public`.
4. Grants read/write on existing and future tables in `public`.
5. Records the account → database assignment in `managed_users` inside the internal `pgmanager` database.
6. Regenerates PgBouncer's HBA rules.

Resetting an account password runs `ALTER ROLE ... PASSWORD ...`. PgBouncer reads the live password hash through `auth_query`, so new connections require the new password immediately. Existing connections are not terminated. Passwords are never stored by the app; the UI shows the full connection string only once, right after creation or reset.

Deleting an account drops owned objects in its database, then drops the role and its assignment, then regenerates HBA rules.

Deleting a database first finds its assigned accounts, terminates connections, drops the database, then drops those roles and their `managed_users` rows, and finally regenerates HBA rules. System databases (`postgres`, `template0`, `template1`, `pgmanager`) are protected.

## PgBouncer

`pgbouncer.ini` uses a wildcard database entry (`* = host=db port=5432`), so every database created in the panel is reachable without editing PgBouncer's database list.

Authentication uses `auth_type = hba` and an `auth_query` calling `pgbouncer_get_user()`, which reads the live password hash from `pg_authid`. A deleted role therefore cannot authenticate anymore.

The app writes `/etc/pgbouncer/shared/pg_hba.conf` with one rule per managed account:

```
host <database> <user> 0.0.0.0/0 scram-sha-256
host <database> <user> ::0/0 scram-sha-256
```

followed by a catch-all `reject`. Access is allowed from any IP by design. The app then sends `RELOAD` to PgBouncer's admin console, so the new rules take effect immediately without restarting the process.

## Failures are loud

There are no silent fallbacks. Required environment variables are required; a missing UI build, missing shared volume, missing rule to replace, or unreadable error response raises an error instead of quietly continuing with a default.
