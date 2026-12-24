# Architecture

pgmanager is four containers: PostgreSQL 17, a Python/FastAPI app, PgBouncer, and an optional HAProxy + cloudflared pair.

## Network model

```
Browser ──TLS───────┐
                    ├─ HAProxy :8081 ──TLS──────▶ app :8080  (HTTPS, SPA + API)
App client ──PG─────┘              └─PG────────▶ pgbouncer :6432 ──▶ db :5432
```

Only HAProxy's port 8081 is optionally published. HAProxy inspects the first bytes of each connection: a TLS ClientHello goes to the app, PostgreSQL packets go to PgBouncer. The raw PostgreSQL port is never published.

The app connects to `db:5432` directly over the private Docker network. This is required because `CREATE DATABASE` and `CREATE ROLE` cannot be executed through a transaction-pooled PgBouncer session.

## Access paths (independent switches in `.env`)

- **LAN** (`lan` in `COMPOSE_PROFILES`) — publish HAProxy on 8081 on all interfaces.
- **Internal only** (`internal` in `COMPOSE_PROFILES`) — publish HAProxy on `127.0.0.1:8081` only. Reachable from the host; use an SSH tunnel or Tailscale Serve from other machines. Mutually exclusive with `lan`.
- **Cloudflare Tunnel** (`cloudflared` in `COMPOSE_PROFILES`) — one tunnel, two hostnames: `panel.example.com` → HTTP `https://app:8080`, `db.example.com` → TCP `tcp://pgbouncer:6432`. Clients use `cloudflared access tcp` and use `PGMANAGER_HOST` in copied connection strings. No Cloudflare Access policy; the tunnel token is server-only.
- **Docker network** (`NETWORK_EXTERNAL=true`) — external network `pgmanager` that other same-server projects can join to reach `pgbouncer:6432`.

`.env` is the single source of truth: Compose reads `COMPOSE_PROFILES` and `NETWORK_EXTERNAL` directly from it. `scripts/validate-env.sh` (run by `make up`/`down`) only checks values — profiles must be `lan`, `internal` and/or `cloudflared` (`lan` and `internal` cannot be combined), `NETWORK_EXTERNAL` must be exactly `true`/`false`, and the cloudflared profile requires both token and host. No defaults, no inference.

## Authentication

The panel has one account. `.env` holds `username` and `password`. `POST /api/auth/login` checks them and issues a server-side session (in-memory token, 12-hour expiry, `HttpOnly; SameSite=Strict` cookie); every `/api/*` route except login and the public config endpoint requires it. There are no roles. Restarting the app ends all sessions.

PostgreSQL's superuser password and PgBouncer's auth-user password are generated on first boot and written to the data volume.

## TLS

A self-signed certificate is generated into the data volume on first boot (via `init/00-init.sh`) and regenerated on later starts only if missing or expired (`scripts/ensure-cert.py`, called from `pg-entrypoint.sh`). It uses openssl only — no database dependency. SANs: localhost, pgmanager, pgbouncer, haproxy, app, 127.0.0.1, host IP. Valid 10 years; no renewal job.

- Uvicorn serves the app over HTTPS with the cert.
- PgBouncer requires client TLS (`client_tls_sslmode = require`) with the same cert. `sslmode=require` does not verify self-signed certs, so clients connect without warnings.
- HAProxy is a TCP passthrough; it does not terminate TLS.

## User and database creation

Creating an account validates names, creates a login role, records the assignment in `managed_users`, and regenerates PgBouncer's HBA rules. Exactly one account owns each database; additional full-access accounts are members of that owner role, while app and readonly accounts are granted read/write or read-only privileges on existing and future tables. The owner is read from PostgreSQL (`pg_database.datdba`) rather than stored separately. Deleting the owner transfers ownership to another full-access account when one exists, otherwise back to pgmanager. Deleting a database terminates connections, drops it and its linked accounts, then regenerates HBA rules. System databases (`postgres`, `template0`, `template1`, `pgmanager`) are protected.

## Table preview

The database **Data** tab lists ordinary and partitioned tables in non-system schemas from `pg_class`/`pg_namespace`. A preview opens the target database through the internal connection in a read-only transaction with a 5-second `statement_timeout`, resolves the requested schema/table from the catalog, and quotes identifiers with `psycopg2.sql.Identifier`. It returns at most 100 rows (`LIMIT 101` detects whether more exist), casts values to text, truncates long cells, and never runs `COUNT(*)`, `OFFSET`, arbitrary SQL, or server-side search. System databases remain protected, and all routes require the panel session.

## API schema and client

Pydantic models in `backend/models.py` are the request/response contract. FastAPI validates route responses with them; `scripts/export-openapi.py` exports `backend/ui/openapi.json` offline (`/openapi.json` is not served), and Orval generates the TypeScript Fetch client and models from that file. The frontend calls the generated functions directly.

## PgBouncer

`pgbouncer.ini` uses a wildcard database entry (`* = host=db port=5432`). Authentication is `auth_type = hba` with an `auth_query` calling `pgbouncer_get_user()`, which reads live password hashes from `pg_authid`. The app writes one allow-all rule per managed user and sends `RELOAD` over a TLS admin connection.

## Failures are loud

Required environment variables are required; a missing UI build, missing shared volume, unreadable error response, or bad switch value raises an error instead of quietly continuing with a default.
