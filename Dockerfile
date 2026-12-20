FROM oven/bun:1 AS frontend
WORKDIR /build
COPY backend/ui/package.json backend/ui/bun.lock ./
RUN bun install --frozen-lockfile
COPY backend/ui/ .
RUN bun run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=frontend /build/dist ./static
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
