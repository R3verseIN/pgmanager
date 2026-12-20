FROM oven/bun:1 AS frontend
WORKDIR /build
COPY backend/ui/package.json backend/ui/bun.lock ./
RUN bun install --frozen-lockfile
COPY backend/ui/ .
RUN bun run build

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS app
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

COPY pyproject.toml uv.lock ./
COPY backend ./backend
RUN uv sync --frozen --no-dev

COPY --from=frontend /build/dist ./backend/static

EXPOSE 8080
CMD ["uv", "run", "--no-dev", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8080", "--ssl-certfile", "/var/lib/postgresql/data/pgmanager.crt", "--ssl-keyfile", "/var/lib/postgresql/data/pgmanager.key"]
