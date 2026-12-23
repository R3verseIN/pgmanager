.PHONY: build up down test test-e2e logs clean validate api

# .env is the single source of truth: Compose reads COMPOSE_PROFILES and
# NETWORK_EXTERNAL directly from it. validate only checks values.
validate:
	@set -a; . ./.env; set +a; . ./scripts/validate-env.sh

build: validate
	docker compose build

up: validate
	docker compose up -d --build

down: validate
	docker compose down

test:
	uv run pytest tests --ignore=tests/e2e

api:
	uv run python scripts/export-openapi.py
	cd backend/ui && bun run orval

test-e2e:
	docker compose -f docker-compose.test.yml -p pgtest up --build --abort-on-container-exit --exit-code-from e2e e2e
	docker compose -f docker-compose.test.yml -p pgtest down -v

logs:
	docker compose logs -f

clean:
	docker compose -f docker-compose.test.yml -p pgtest down -v
