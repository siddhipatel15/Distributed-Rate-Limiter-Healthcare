.PHONY: build up down migrate seed test lint format openapi cleanup benchmark

build:
	docker compose build

up:
	docker compose up -d --build

down:
	docker compose down

migrate:
	docker compose run --rm migrate

seed:
	docker compose exec api-1 python scripts/seed_data.py

logs:
	docker compose logs -f api-1 api-2 nginx

test:
	pytest --cov=app --cov-report=term-missing --cov-report=html:htmlcov --junitxml=junit.xml

lint:
	ruff check app tests scripts load_tests

format:
	ruff format app tests scripts load_tests

openapi:
	python scripts/export_openapi.py

cleanup:
	python scripts/cleanup_idempotency.py
