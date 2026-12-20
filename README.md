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
- **Back up** a database to S3 on a per-database schedule (interval and retention set in the UI), and **restore** any backup by listing S3 directly — even if the database no longer exists.
- The panel is protected by one account from `.env` using a cookie-based session login.
- Everything is TLS: the panel is HTTPS and PostgreSQL connections are encrypted to PgBouncer.
- Three independent access paths — LAN, Cloudflare Tunnel, and a shared Docker network — each switchable on/off in `.env`.

There are no roles, no SQL console, no data browser, and no settings screens. Just the operations you need.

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
# Combine any of: lan, cloudflared. Empty = neither.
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
```

`.env` is the single source of truth — a raw `docker compose --env-file .env up -d` works directly; `make up` just validates first. When `NETWORK_EXTERNAL=true`, create the network once with `docker network create pgmanager`. When `false`, Compose creates a private network scoped to this stack.

### Ports

| Port | Service | Purpose |
|------|---------|---------|
| `8081` | haproxy | HTTPS panel + PostgreSQL (when `lan` is in `COMPOSE_PROFILES`) |

HAProxy inspects the first bytes of each connection: a TLS ClientHello goes to the app on internal `8080`, PostgreSQL packets go to PgBouncer on internal `6432`. The `db` container has no published port.

## Connecting an application

The panel shows a connection string for **every enabled access path**:

- **LAN** — `postgresql://USER:PASS@<host>:8081/DB?sslmode=require`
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

Account passwords are not stored. Copy the full connection string right after creating or resetting an account.

## Backups and restore

With the four `S3_*` variables set, open a database and set its backup interval (minutes) and retention count in the **Backup** section — for example every 60 minutes keeping the last 100 backups. Schedules are stored in the `pgconfig` Docker volume (mounted at `/etc/pgmanager` in the app container), which future features can reuse. Each run uploads a `pg_dump` custom-format file to `<database>/<database>-<timestamp>.dump` in the bucket and deletes older objects beyond the retention count. Nothing is stored locally.

The **Restore** page lists backups straight from S3, grouped by database — it does not check which databases currently exist, so a backup can be restored after its database was deleted. Restoring creates the database with the name from the backup key if it is missing, or drops and recreates it if it exists (live connections are terminated, managed accounts keep their access). Deleting a database deletes neither its S3 backups nor its schedule, so a restored database resumes its schedule.

Leave all `S3_*` variables unset and the backup/restore features are disabled in the UI; the rest of the panel runs normally. Setting only some of them is a startup error.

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

- **haproxy** — the optional LAN port. Sniffs the first bytes and routes TLS to the app, PostgreSQL to PgBouncer.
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
| GET | `/api/databases` | List databases |
| POST | `/api/databases` | Create database |
| DELETE | `/api/databases/{name}` | Delete database |
| GET | `/api/users` | List accounts |
| POST | `/api/users` | Create account |
| PATCH | `/api/users/{username}/password` | Reset password |
| DELETE | `/api/users/{username}` | Delete account |
| GET | `/api/backups/config` | Backup feature state + per-database schedules |
| PUT | `/api/backups/schedules/{database}` | Set backup interval (minutes) and retention |
| DELETE | `/api/backups/schedules/{database}` | Remove a database's backup schedule |
| POST | `/api/backups/schedules/{database}/run` | Back up now |
| GET | `/api/backups` | List backups directly from S3, grouped by database |
| POST | `/api/backups/restore` | Restore `{database, key}` from S3 |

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

## License

[MIT](LICENSE)
