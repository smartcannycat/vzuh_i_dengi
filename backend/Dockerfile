FROM python:3.13-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    DJANGO_SETTINGS_MODULE=backend.config.settings \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY backend/pyproject.toml backend/uv.lock ./backend/
RUN uv sync --frozen --no-dev --no-install-project --directory /app/backend

COPY backend ./backend
COPY data/sku_catalog_v1.csv ./data/sku_catalog_v1.csv

CMD ["sh", "-ec", "python -m django migrate --noinput && exec python -m django runserver 0.0.0.0:8000"]
