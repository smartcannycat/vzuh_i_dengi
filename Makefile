.PHONY: lint format test test-pg up down

lint:
	uv run --directory backend ruff check ../backend
	uv run --directory backend ruff format --check ../backend

format:
	uv run --directory backend ruff check --fix ../backend
	uv run --directory backend ruff format ../backend

test:
	uv run --project backend python -m unittest discover -s backend/tests -v

test-pg:
	docker compose exec -T api python -m django test backend.planning backend.catalog backend.integration_tests -v 2

up:
	docker compose up --build -d

down:
	docker compose down
