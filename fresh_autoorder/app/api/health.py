"""Liveness and readiness probe handlers (framework-agnostic + FastAPI router)."""

from __future__ import annotations

from app.core.settings import ServiceSettings
from app.infrastructure.config_loader import load_branch_profile


def live_status() -> dict[str, str]:
    """Return liveness probe payload."""
    return {"status": "alive"}


def ready_status(settings: ServiceSettings) -> dict[str, str]:
    """Validate active branch profile is readable and return readiness payload."""
    branch = load_branch_profile(settings.branch_config_path)
    return {
        "status": "ready",
        "branch_id": branch.branch_id,
        "mode": branch.markdown_policy_mode.value,
    }


def build_health_router(settings: ServiceSettings):
    """Build FastAPI APIRouter for /health/live and /health/ready."""
    from fastapi import APIRouter  # type: ignore[import-not-found]

    router = APIRouter(tags=["health"])

    @router.get("/health/live")
    async def health_live() -> dict[str, str]:
        return live_status()

    @router.get("/health/ready")
    async def health_ready() -> dict[str, str]:
        return ready_status(settings)

    return router
