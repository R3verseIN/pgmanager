<p align="center">
  <img src="docs/logo.png" alt="pgmanager logo" width="200">
</p>

<h1 align="center">pgmanager</h1>

<p align="center">
  A tiny self-hosted tool to create PostgreSQL databases and accounts in front of PgBouncer.
</p>

---

## What it does

- **Create a database** and **create an account** (username + password + database).
- **Reset an account password** at any time.
- **Delete** either one. Deleting a database also removes its accounts.
- **Back up** a database to S3 on a UI-set schedule, and **restore** from S3 even if the database no longer exists, or **restore as a new database** without touching the source.
- **Preview tables** read-only: browse ordinary tables and inspect their first 100 rows.
- **Tune PgBouncer** pool and timeout settings from the UI; changes persist and apply via `RELOAD`.
- **Monitor health/status**: S3 connectivity, last backup, storage usage, failed schedules, certificate expiry, database size and active connections.
- The panel is protected by one account from `.env` using a cookie-based session login.
- Everything is TLS: the panel is HTTPS and PostgreSQL connections are encrypted to PgBouncer.
- Four independent access paths — LAN, internal only (localhost), Cloudflare Tunnel, and a shared Docker network — each switchable on/off in `.env`.

There are no roles and no SQL console. The Data tab is a bounded read-only preview, not a query editor.

## Quick start

```bash
cp .env.example .env
# edit .env: set username and password
docker network create pgmanager   # needed only when NETWORK_EXTERNAL=true
make up
```

Open **https://localhost:8081** and log in with the `username` / `password` from `.env`. The panel uses a self-signed certificate, so your browser shows a warning once — accept it and it is remembered for that host.

## Configuration

`.env` has strict values — missing or invalid settings stop startup with a clear error. There are no silent defaults.

```env
username=admin
password=change-me

# Optional Compose services — Compose reads this directly from .env.
# Combine any of: lan, internal, cloudflared. Empty = none.
# lan and internal are mutually exclusive (both publish host port 8081).
COMPOSE_PROFILES=lan

# Network: true = external "pgmanager" network others can join;
#          false = private network scoped to this stack.
NETWORK_EXTERNAL=true

# Required only when COMPOSE_PROFILES includes cloudflared:
TUNNEL_TOKEN=             # server-side only; clients never get it
PGMANAGER_HOST=           # host:port written into connection strings

# S3 backups: set all four to enable, leave all four empty to disable.
# S3_ENDPOINT_URL is optional (empty = AWS S3; set it for MinIO/R2/etc.).
S3_BUCKET=
S3_REGION=
S3_ACCESS_KEY_ID=
S3_SECRET_ACCESS_KEY=
S3_ENDPOINT_URL=
# Optional backup encryption key: 64 hex characters (32 bytes).
# Generate with: openssl rand -hex 32
BACKUP_ENCRYPTION_KEY=
```

`.env` is the single source of truth — a raw `docker compose --env-file .env up -d` works directly; `make up` just validates first. When `NETWORK_EXTERNAL=true`, create the network once with `docker network create pgmanager`. When `false`, Compose creates a private network scoped to this stack.

### Ports

| Port | Service | Purpose |
|------|---------|---------|
| `8081` | haproxy | HTTPS panel + PostgreSQL (when `lan` or `internal` is in `COMPOSE_PROFILES`; `lan` binds all interfaces, `internal` binds `127.0.0.1` only) |

HAProxy inspects the first bytes of each connection: a TLS ClientHello goes to the app on internal `8080`, PostgreSQL packets go to PgBouncer on internal `6432`. The `db` container has no published port.

## Connecting an application

The panel shows a connection string for **every enabled access path**:

- **LAN** — `postgresql://USER:PASS@<host>:8081/DB?sslmode=require`
- **Internal only** — `postgresql://USER:PASS@localhost:8081/DB?sslmode=require` (reachable only from the host)
- **Cloudflare Tunnel** — uses `PGMANAGER_HOST` from `.env`
- **Docker network** — `postgresql://USER:PASS@pgbouncer:6432/DB?sslmode=require` from another container on the `pgmanager` network

### Cloudflare Tunnel

With `cloudflared` in `COMPOSE_PROFILES`, create one tunnel with two public hostnames (no Cloudflare Access policy needed):

| Hostname | Type | URL |
|----------|------|-----|
| `panel.example.com` | HTTP | `https://app:8080` |
| `db.example.com` | TCP | `tcp://pgbouncer:6432` |

For the `panel.example.com` route, under **Additional application settings → TLS**, leave certificate verification **on** and set **Path to your custom CA certificate** to `/certs/pgmanager.crt`. This is the self-signed cert generated into the data volume and mounted read-only into cloudflared, so the tunnel trusts our own CA instead of disabling verification. Leave SNI empty and the handshake timeout at its default.

On the client machine, install `cloudflared` and run:

```bash
cloudflared access tcp --hostname db.example.com --url 127.0.0.1:5432
psql "postgresql://USER:PASS@127.0.0.1:5432/DB?sslmode=require"
```

Set `PGMANAGER_HOST=127.0.0.1:5432` so copied connection strings match the local proxy. The tunnel token is server-side only — clients never receive it. Clients need egress on 80/443. Serverless platforms (Vercel, etc.) cannot run `cloudflared` and need Hyperdrive or a public IP instead.

### Internal only (localhost)

With `internal` in `COMPOSE_PROFILES`, HAProxy is published only on `127.0.0.1:8081` — never on LAN interfaces. The panel is at `https://localhost:8081` and applications on the same host connect with:

```text
postgresql://USER:PASS@localhost:8081/DB?sslmode=require
```

To reach it from another machine, forward the port privately instead of exposing it to the LAN:

- **SSH tunnel** — `ssh -L 8081:localhost:8081 user@server`, then use `localhost:8081` on the client.
- **Tailscale** — run `tailscale serve --bg --tcp=8081 tcp://127.0.0.1:8081` on the server, then connect from any device in your tailnet. See [`docs/tailscale.md`](docs/tailscale.md) for what Tailscale and Tailscale Serve are and the full steps.

Account passwords are not stored. Copy the full connection string right after creating or resetting an account.

## Backups and restore

- Enable with the four `S3_*` variables; leave them empty to disable. A partial set is a startup error. A malformed `BACKUP_ENCRYPTION_KEY` is also a startup error.
- Per-database interval, retention, and encryption are set in the UI and stored in `backup-schedules.json` in the `pgconfig` volume. Backups are deterministic plain-SQL `pg_dump` archives compressed with gzip at `<database>/<database>-<timestamp>-<content-id>.sql.gz` (or `.sql.gz.enc` when encryption is enabled). Temporary files live in `BACKUP_TEMP_DIR` (default `/tmp/pgmanager`), are removed after every operation, and stale files are cleaned at startup.
- Encryption is disabled by default per database. Set `BACKUP_ENCRYPTION_KEY` and enable it in the Backup tab. Encrypted backups use PyNaCl XChaCha20-Poly1305 secretstream in 1 MiB authenticated chunks, so streamed encryption/decryption never loads the whole backup into memory. Backups with encryption enabled fail before upload when the key is missing; they never fall back to plaintext. Restores detect encryption from the `.sql.gz.enc` suffix and fail before touching the database when the key is missing, wrong, or the ciphertext is corrupted/truncated. Changing the single key makes older encrypted backups unreadable until the old key is restored.
- Each backup's content ID is part of its key: SHA-256 of plaintext SQL for unencrypted backups, or a keyed HMAC-SHA-256 for encrypted backups. If a new dump matches the latest backup with the same encryption mode, the upload is skipped; mode changes never deduplicate against the other mode.
- Backup and restore requests start background jobs and return `202`. The UI polls job status/progress; `BACKUP_WORKERS` (default `1`) controls concurrent operations. Job failures include the failing phase and full error; there are no fallback formats or silent retries.
- The Restore page lists S3 directly, so a backup can be restored after its database was deleted. Open a database from that list to see its backups and restore one; restore creates the database if missing, or drops and recreates it if present. **Restore as new** creates a separate database and leaves the source untouched; no accounts are copied to the clone.
- During restore the target database is blocked and its connections killed: PgBouncer `DISABLE`/`KILL`, PostgreSQL connection limit `0`, and session termination. The internal superuser restores, then unlocks and resumes PgBouncer. Clone failure drops the partial target; overwrite retains the partial target behavior and always releases the connection block.
- Deleting a database keeps its backups and schedule.
- Legacy custom-format `.dump` objects are ignored. They are never deleted automatically; use `scripts/purge-legacy-backups.py` (dry-run by default, `--apply` to delete) after loading the S3 variables into the environment.

## Table preview

The **Data** tab on a database lists ordinary and partitioned tables in user schemas (system schemas, views, and foreign tables are omitted). Opening a table shows its first 100 rows, read-only:

- No SQL input, sorting, paging, or server-side search.
- Row counts in the table list are PostgreSQL estimates; an exact `COUNT(*)` is never run.
- A filter box searches only the rows already loaded in the browser.
- Large cell values are truncated, and queries run with a read-only transaction and a 5-second statement timeout.

## Rate limiting

The web UI/API has an in-memory sliding-window rate limiter: login is capped at 10/minute per peer IP, and other `/api/*` routes at 120/minute per session. Exceeding a limit returns `429` with a `Retry-After` header. Counters are per-process and reset on restart; `/health` and `/api/config` are exempt. PostgreSQL/PgBouncer traffic is not rate limited by this — PgBouncer uses its own connection limits.

## TLS certificate

On first boot, a self-signed certificate is generated into the data volume (valid 10 years). On every later start it is checked and **regenerated only if missing or expired**. SANs include `localhost`, `pgmanager`, `pgbouncer`, `haproxy`, `app`, `127.0.0.1`, and the host IP. The app serves HTTPS with it; PgBouncer requires TLS with it. No renewal job — if you wipe the volume, the browser warning simply returns once.

## Architecture

```
Browser ──TLS───────┐
                    ├─ HAProxy :8081 ──TLS──────▶ app :8080  (HTTPS, SPA + API)
App client ──PG─────┘              └─PG────────▶ PgBouncer :6432 ──▶ db :5432
```

- **haproxy** — the optional published port. Sniffs the first bytes and routes TLS to the app, PostgreSQL to PgBouncer.
- **app** — Python/FastAPI serving the React UI over HTTPS. Talks directly to `db` over the private network because `CREATE DATABASE` / `CREATE ROLE` cannot run through PgBouncer.
- **pgbouncer** — TLS-required connection pooling with `scram-sha-256` and an `auth_query` reading live role hashes.
- **db** — PostgreSQL 17, private network only.

## API

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/auth/login` | Log in; sets the session cookie |
| POST | `/api/auth/logout` | Log out |
| GET | `/api/auth/session` | Check session |
| GET | `/api/config` | Enabled access paths + configured host (public) |
| GET | `/api/health` | System health: S3, backups, schedules, certificate |
| GET | `/api/pgbouncer/tuning` | Read saved PgBouncer tuning |
| PUT | `/api/pgbouncer/tuning` | Save tuning, reload PgBouncer, verify applied values |
| GET | `/api/databases` | List databases with size and active connections |
| POST | `/api/databases` | Create database |
| DELETE | `/api/databases/{name}` | Delete database |
| GET | `/api/databases/{name}/tables` | List tables in user schemas with estimated row counts |
| GET | `/api/databases/{name}/table?schema=&table=` | Preview the first 100 rows of one table |
| GET | `/api/users` | List accounts |
| POST | `/api/users` | Create account |
| PATCH | `/api/users/{username}/password` | Reset password |
| DELETE | `/api/users/{username}` | Delete account |
| GET | `/api/backups/config` | Backup feature state, encryption availability + per-database schedules |
| PUT | `/api/backups/schedules/{database}` | Set backup interval, retention, and encryption |
| DELETE | `/api/backups/schedules/{database}` | Remove a database's backup schedule |
| POST | `/api/backups/schedules/{database}/run` | Start backup job (`202`, returns job) |
| GET | `/api/backups/jobs` | List jobs (`database`, `active=true` filters) |
| GET | `/api/backups/jobs/{job_id}` | Get job status/progress/result/error |
| GET | `/api/backups` | List backup databases directly from S3 (summaries) |
| GET | `/api/backups/{database}` | List backups for one database directly from S3 |
| POST | `/api/backups/restore` | Start restore job (`202`) for `{database, key}` |
| POST | `/api/backups/restore-new` | Start restore-as-new job (`202`) for `{source_database, key, target_database}` |

## Development

```bash
# UI
cd backend/ui && bun install --frozen-lockfile && bun run build

# Backend — uv manages the environment and lockfile
uv sync --all-groups
uv run uvicorn backend.main:app --reload --port 8080
```

```bash
make test        # local tests, no Docker
make test-e2e    # full stack in Docker
```

### API client

The backend's Pydantic models define the OpenAPI schema; the frontend client is generated from it.

```bash
make api
```

This runs `scripts/export-openapi.py` and Orval, updating `backend/ui/openapi.json`, `backend/ui/src/api/generated.ts`, and `backend/ui/src/api/generated.schemas.ts`. UI code imports those generated functions and types directly; do not edit the generated files by hand.

## License

[MIT](LICENSE)
