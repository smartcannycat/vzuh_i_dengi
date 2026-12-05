"""FastAPI ASGI entrypoint and Dependency Injection container."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from app.api.health import build_health_router
from app.application.calibrate_service import CalibrationService
from app.application.ingest_service import IngestService
from app.application.order_service import ForecastOrderService
from app.application.train_service import TrainingService
from app.core.errors import (
    DataQualityBlockedError,
    EconomicsValidationError,
    FreshAutoorderError,
    IdempotencyConflictError,
    LeakageAttemptError,
    ResourceNotFoundError,
)
from app.core.settings import ServiceSettings
from app.dq.gates import DataQualityGateEngine
from app.infrastructure.adapters.vzuh_synth import VzuhSynthAdapter
from app.infrastructure.db.repositories import InMemoryStateRepository
from app.infrastructure.storage import LocalArtifactStore
from app.ml.explain import ForecastExplainer
from app.ml.features import LeakageSafeFeatureStore
from app.ml.scenarios import HourlyScenarioBuilder
from app.ml.target import TargetBuilder
from app.optimizer.variants import ThreeVariantPlanner


@dataclass
class ServiceContainer:
    """Holds wired application services via explicit Dependency Injection."""

    settings: ServiceSettings
    state_repo: InMemoryStateRepository
    artifact_store: LocalArtifactStore
    ingest_service: IngestService
    train_service: TrainingService
    calibrate_service: CalibrationService
    order_service: ForecastOrderService
    dataset_cache: dict[tuple[str, tuple[tuple[str, str], ...]], Any] = field(
        default_factory=dict
    )


def _auto_register_latest_champion(
    artifact_store: LocalArtifactStore,
    state_repo: InMemoryStateRepository,
) -> None:
    """Register newest saved model bundle on startup when artifacts exist."""
    latest = artifact_store.latest_model_version()
    if latest is None or state_repo.champion_version is not None:
        return
    meta = artifact_store.load_metadata(latest)
    metrics = meta.get("metrics") if isinstance(meta.get("metrics"), dict) else {}
    train_start = dt.date.fromisoformat(str(meta.get("train_start", "2024-02-01")))
    train_end = dt.date.fromisoformat(str(meta.get("train_end", "2025-10-31")))
    pkl_path = artifact_store.artifacts_dir / f"{latest}.pkl"
    backend = "lightgbm" if "lightgbm" in latest else "auto"

    state_repo.champion_version = latest
    state_repo.models[latest] = {
        "model_version": latest,
        "backend": backend,
        "status": "CHAMPION",
        "train_start": train_start.isoformat(),
        "train_end": train_end.isoformat(),
        "backtest_nv_loss_rub": str(metrics.get("l8_nv_loss_rub", "0.00")),
        "fva_vs_baseline_rub": str(metrics.get("fva_vs_baseline_pct", "0.00")),
        "artifact_uri": str(pkl_path),
    }
    if metrics:
        state_repo.latest_metrics = dict(metrics)


def build_container(settings: ServiceSettings | None = None) -> ServiceContainer:
    """Wire concrete adapters, engines, and application services."""
    active_settings = settings or ServiceSettings.from_env()
    state_repo = InMemoryStateRepository()
    artifact_store = LocalArtifactStore(active_settings.artifacts_dir)
    _auto_register_latest_champion(artifact_store, state_repo)
    target_builder = TargetBuilder()
    feature_store = LeakageSafeFeatureStore()
    return ServiceContainer(
        settings=active_settings,
        state_repo=state_repo,
        artifact_store=artifact_store,
        ingest_service=IngestService(
            loader=VzuhSynthAdapter(),
            dq_engine=DataQualityGateEngine(),
            state_repo=state_repo,
        ),
        train_service=TrainingService(
            target_builder=target_builder,
            feature_store=feature_store,
            artifact_store=artifact_store,
            state_repo=state_repo,
        ),
        calibrate_service=CalibrationService(
            target_builder=target_builder,
            feature_store=feature_store,
            artifact_store=artifact_store,
        ),
        order_service=ForecastOrderService(
            target_builder=target_builder,
            feature_store=feature_store,
            planner=ThreeVariantPlanner(),
            scenario_builder=HourlyScenarioBuilder(),
            explainer=ForecastExplainer(),
            artifact_store=artifact_store,
            state_repo=state_repo,
        ),
    )


def create_app(settings: ServiceSettings | None = None):
    """Create configured FastAPI application with v1 routes and error mapping."""
    from fastapi import FastAPI, Request  # type: ignore[import-not-found]
    from fastapi.responses import JSONResponse  # type: ignore[import-not-found]

    from app.api.demo import build_demo_router
    from app.api.v1.router import build_v1_router

    container = build_container(settings)
    application = FastAPI(
        title="fresh-autoorder-service",
        version="0.1.0",
        description="ML auto-ordering service (Quantile Grid GBDT + CQR + HiGHS MILP)",
    )
    application.state.settings = container.settings
    application.state.container = container
    application.include_router(build_health_router(container.settings))
    application.include_router(build_demo_router())
    application.include_router(build_v1_router())

    @application.exception_handler(FreshAutoorderError)
    async def domain_error_handler(
        request: Request, exc: FreshAutoorderError
    ) -> JSONResponse:
        status_code = 400
        if isinstance(exc, IdempotencyConflictError):
            status_code = 409
        elif isinstance(exc, ResourceNotFoundError):
            status_code = 404
        elif isinstance(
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
