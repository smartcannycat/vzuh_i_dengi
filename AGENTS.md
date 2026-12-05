# Agent Guidelines

## 1. General Rules

- Language: English only for all code, comments, identifiers, and commit messages. User-facing Russian copy (e.g. UI labels, domain docs in `docs/`) stays in Russian only where explicitly required.
- No Emojis: Never use emojis in code, comments, commit messages, or documentation.
- Git Discipline: Work on a dedicated feature branch off `main`. Keep unrelated untracked or colleague changes intact. Use Conventional Commits (`type(scope): description`).

## 2. Package Manager

- Strictly use `uv` for Python (`backend/pyproject.toml`, `backend/uv.lock`, `synthetic_generator/pyproject.toml`, `synthetic_generator/uv.lock`) and `bun` for frontend/tools.
- Do not use `pip`, `poetry`, or `pipenv`.
- Never generate or commit foreign lockfiles (`poetry.lock`, `Pipfile.lock`, `requirements.txt`, `requirements.in`, `requirements.lock`).

## 3. Tooling & Quality

- Linter & Formatter: `ruff` (`make lint`, `make format`, or `./scripts/check-code staged`). Configured in `ruff.toml` with zero blind rule ignores. Do not add `flake8`, `black`, or `isort`.
- Test Runners: `unittest` for pure-Python domain tests (`backend/tests`) and Django test runner / `pytest` for PostgreSQL integration tests (`backend/planning/tests`).
- Git Hooks: Managed by `lefthook` (`lefthook.yml`, `.githooks/`), running `ruff check`, `ruff format --check`, `oxlint`, and `oxfmt`.
- Task Runner: `make` (use targets defined in `Makefile`).

## 4. Architecture & Python Standards

- Layout:
  - `backend/config/` — Django settings, URLs, Celery app.
  - `backend/orders/` — Pure-Python order evaluation engine (`evaluate_orders`). Zero imports of Django, Celery, psycopg, or network/clock I/O.
  - `backend/planning/` — Domain Django app for branches, T+1 daily plans, services, Celery tasks, and PostgreSQL tests.
  - `frontend/` — Vue 3 + TypeScript + Bun client.
  - `data/` and `synthetic_generator/` — Pilot 77-SKU catalog and 3-year synthetic data generator.
- API Framework: Django 5.2 LTS with Django Ninja (`/api/`).
- Typing: Use modern Python 3.13+ type annotations (`list[str]`, `dict[str, Any]`, `X | None`, `ClassVar`, `datetime.UTC`). Annotate all public function inputs and outputs.
- Money & Dates: Represent input money in integer kopecks (`price_kopecks`, `cost_kopecks`), never binary floats. Always distinguish `order_date`, `delivery_date`, and timezone-aware `as_of`.
- Tests: Split tests into focused modules by concern (`test_dates.py`, `test_services.py`, `test_tasks.py`) and cover real edge cases (boundaries, DST, leap years, concurrency/constraints, invalid inputs, immutability).

## 5. Server & Infrastructure

- Database: PostgreSQL 17 with `psycopg` (v3). Enforce uniqueness and invariants via PostgreSQL `UniqueConstraint` / `CheckConstraint`, not read-then-write checks.
- Queue & Scheduler: Redis 7 with Celery worker and Celery Beat (`compose.yaml`).
- Containers: Single shared backend image (`image: vzuh-backend` built from `backend/Dockerfile` on `python:3.13-bookworm` + `uv sync --frozen`).

## 6. Domain Invariants

- Delivery Date: T+1 next calendar day in branch local timezone (`Asia/Vladivostok` for pilot), including weekends, month boundaries (Jan 31 -> Feb 1), and year boundaries.
- Pilot Catalog: 77 SKUs (31 `TO_GO`, 46 `FACTORY`), 69 discountable at 21:00 (50% off), 8 non-discountable; track `cost_is_estimated` explicitly.
- Discount Rounding (demo): Per-unit half-up to whole kopeck `(price_kopecks + 1) // 2`, then multiplied by quantity.
- Risk & Ranking: Compare all options and edits on the same 20 scenarios; <= 2/20 shortages per popular SKU is eligible, >= 3/20 excludes from auto-recommendation (`requires_reason = true`).
- Confirmation & 1C: Group non-zero lines by workshop, save confirmed state and outbox/tasks in one PostgreSQL transaction, execute external HTTP outside DB transactions, reconcile `unknown` submissions by external key before retrying.

## 7. Verification Checklist

Run and ensure passing status before completing any task:

1. `make lint`
2. `./scripts/check-code staged`
3. `make test`
4. `make test-pg` (against running PostgreSQL in Docker Compose)
