"""Liveness and readiness probe handlers (framework-agnostic + FastAPI router)."""

from typing import Any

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
    from fastapi import APIRouter, Request  # type: ignore[import-not-found]
    from fastapi.responses import JSONResponse  # type: ignore[import-not-found]

    router = APIRouter(tags=["health"])

    @router.get("/health/live")
    async def health_live() -> dict[str, str]:
        return live_status()

    @router.get("/health/ready", response_class=JSONResponse)
    async def health_ready(request: Request) -> Any:
        payload = ready_status(settings)
        container = getattr(request.app.state, "container", None)
        db_ok = True
        if container is not None:
            db_ok = await container.state_repo.ping()
        payload["db_connected"] = "true" if db_ok else "false"
        if not db_ok:
            payload["status"] = "not_ready"
            return JSONResponse(status_code=503, content=payload)
        return JSONResponse(status_code=200, content=payload)

    return router
