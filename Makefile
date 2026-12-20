.PHONY: build up down test test-e2e logs clean validate

# .env + strict gate + compose must run in the same shell so exports reach compose.
define CHECK
set -a; . ./.env; set +a; . ./scripts/validate-env.sh &&
endef

validate:
	@set -a; . ./.env; set +a; . ./scripts/validate-env.sh

build:
	$(CHECK) docker compose build

up:
	$(CHECK) docker compose up -d --build

down:
	$(CHECK) docker compose down

test:
	uv run pytest tests --ignore=tests/e2e

test-e2e:
	docker compose -f docker-compose.test.yml -p pgtest up --build --abort-on-container-exit --exit-code-from e2e e2e
	docker compose -f docker-compose.test.yml -p pgtest down -v

logs:
	docker compose logs -f

clean:
	docker compose -f docker-compose.test.yml -p pgtest down -v
