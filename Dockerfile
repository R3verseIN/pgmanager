FROM oven/bun:1 AS frontend
WORKDIR /build
COPY backend/ui/package.json backend/ui/bun.lock ./
RUN bun install --frozen-lockfile
COPY backend/ui/ .
RUN bun run build

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS app
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# PostgreSQL 17 client tools (pg_dump / pg_restore) matching the db server,
# from the official PGDG apt repository.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
 && install -d /usr/share/postgresql-common/pgdg \
 && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
      https://www.postgresql.org/media/keys/ACCC4CF8.asc \
 && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
      > /etc/apt/sources.list.d/pgdg.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client-17 \
 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
COPY backend ./backend
RUN uv sync --frozen --no-dev

COPY --from=frontend /build/dist ./backend/static

EXPOSE 8080
CMD ["uv", "run", "--no-dev", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8080", "--ssl-certfile", "/var/lib/postgresql/data/pgmanager.crt", "--ssl-keyfile", "/var/lib/postgresql/data/pgmanager.key"]
