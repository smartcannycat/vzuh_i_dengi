FROM python:3.13-slim-bookworm AS base

COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    DJANGO_SETTINGS_MODULE=backend.config.settings \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /home/app --create-home app \
    && mkdir -p /app /app/staticfiles /simulator \
    && chown app:app /app /app/staticfiles /simulator

WORKDIR /app

COPY backend/pyproject.toml backend/uv.lock ./backend/
RUN uv sync --frozen --no-dev --no-install-project --directory /app/backend

COPY --chown=app:app backend ./backend
COPY --chown=app:app data/sku_catalog_v1.csv ./data/sku_catalog_v1.csv

USER app

RUN DJANGO_SECRET_KEY=collectstatic \
    POSTGRES_DB=collectstatic \
    POSTGRES_USER=collectstatic \
    POSTGRES_PASSWORD=collectstatic \
    python -m django collectstatic --noinput

FROM base AS dev
CMD ["sh", "-ec", "python -m django migrate --noinput && exec python -m django runserver 0.0.0.0:8000"]

FROM base AS prod
EXPOSE 8000
CMD ["granian", "--interface", "wsgi", "backend.config.wsgi:application", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--blocking-threads", "4", "--workers-kill-timeout", "8", "--no-ws", "--access-log"]
