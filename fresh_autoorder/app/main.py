"""FastAPI ASGI entrypoint for fresh-autoorder-service."""

from __future__ import annotations

from app.api.health import build_health_router
from app.core.errors import (
    DataQualityBlockedError,
    EconomicsValidationError,
    FreshAutoorderError,
    LeakageAttemptError,
)
from app.core.settings import ServiceSettings


def create_app(settings: ServiceSettings | None = None):
    """Create configured FastAPI application with domain exception handlers."""
    from fastapi import FastAPI, Request  # type: ignore[import-not-found]
    from fastapi.responses import JSONResponse  # type: ignore[import-not-found]

    active_settings = settings or ServiceSettings.from_env()
    application = FastAPI(
        title="fresh-autoorder-service",
        version="0.1.0",
        description="ML auto-ordering service (Quantile Grid GBDT + CQR + HiGHS MILP)",
    )
    application.state.settings = active_settings
    application.include_router(build_health_router(active_settings))

    @application.exception_handler(FreshAutoorderError)
    async def domain_error_handler(
        request: Request, exc: FreshAutoorderError
    ) -> JSONResponse:
        status_code = 400
        if isinstance(
            exc,
            (LeakageAttemptError, DataQualityBlockedError, EconomicsValidationError),
        ):
            status_code = 422
        return JSONResponse(
            status_code=status_code,
            content={
                "error_code": exc.code,
                "message": exc.message,
                "details": exc.details,
            },
        )

    return application


try:
    import fastapi as _fastapi  # type: ignore[import-not-found]  # noqa: F401
except ImportError:
    app = None
else:
    app = create_app()
