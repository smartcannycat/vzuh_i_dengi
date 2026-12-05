"""FastAPI ASGI entrypoint, config wiring, DI container, and middleware."""

from __future__ import annotations

import datetime as dt
import hmac
import re
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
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
    InvalidConfigurationError,
    LeakageAttemptError,
    ResourceNotFoundError,
)
from app.core.settings import ServiceSettings
from app.domain.ports import StateRepositoryPort
from app.dq.gates import DataQualityGateEngine
from app.infrastructure.adapters.vzuh_synth import VzuhSynthAdapter
from app.infrastructure.config_loader import (
    load_training_config,
    load_variants_config,
)
from app.infrastructure.db.repositories import (
    InMemoryStateRepository,
    PostgresStateRepository,
)
from app.infrastructure.storage import LocalArtifactStore
from app.ml.explain import ForecastExplainer
from app.ml.features import LeakageSafeFeatureStore
from app.ml.scenarios import HourlyScenarioBuilder
from app.ml.target import TargetBuilder
from app.optimizer.fallback import CascadingOrderSolver
from app.optimizer.highs_milp import HighsMilpSolver
from app.optimizer.variants import ThreeVariantPlanner


@dataclass
class _PrometheusCounters:
    requests_total: int = 0
    errors_total: int = 0
    last_latency_ms: float = 0.0


@dataclass
class ServiceContainer:
    """Holds wired application services via explicit Dependency Injection."""

    settings: ServiceSettings
    state_repo: StateRepositoryPort
    artifact_store: LocalArtifactStore
    ingest_service: IngestService
    train_service: TrainingService
    calibrate_service: CalibrationService
    order_service: ForecastOrderService
    dataset_cache: dict[tuple[str, tuple[tuple[str, str], ...]], Any] = field(
        default_factory=dict
    )
    metrics: _PrometheusCounters = field(default_factory=_PrometheusCounters)


def _load_optional_configs(
    config_dir: Path,
) -> tuple[dict[str, Any], dict[str, dict[str, float]] | None]:
    train_path = config_dir / "training_default.yaml"
    var_path = config_dir / "scenarios_variants.yaml"
    t_cfg: dict[str, Any] = (
        load_training_config(train_path) if train_path.exists() else {}
    )
    v_cfg: dict[str, dict[str, float]] | None = (
        load_variants_config(var_path) if var_path.exists() else None
    )
    return t_cfg, v_cfg


async def _ensure_latest_champion_registered(
    artifact_store: LocalArtifactStore,
    state_repo: StateRepositoryPort,
) -> None:
    """Register newest saved bundle if no CHAMPION is active yet."""
    if hasattr(state_repo, "sync_champion_cache"):
        await state_repo.sync_champion_cache()
    if state_repo.champion_version is not None:
        return
    latest = artifact_store.latest_model_version()
    if latest is None:
        return
    meta = artifact_store.load_metadata(latest)
    metrics = meta.get("metrics") if isinstance(meta.get("metrics"), dict) else {}
    train_start = dt.date.fromisoformat(str(meta.get("train_start", "2024-02-01")))
    train_end = dt.date.fromisoformat(str(meta.get("train_end", "2025-10-31")))
    pkl_path = artifact_store.artifacts_dir / f"{latest}.pkl"
    backend = "lightgbm" if "lightgbm" in latest else "auto"
    nv_rub = str(
        metrics.get("l8_nv_loss_rub") or metrics.get("cal_nv_loss_rub") or "0.00"
    )
    fva_rub = str(
        metrics.get("fva_vs_baseline_rub")
        or metrics.get("cal_fva_vs_baseline_rub")
        or "0.00"
    )
    await state_repo.register_model(
        model_version=latest,
        backend=backend,
        status="CHAMPION",
        train_start=train_start,
        train_end=train_end,
        backtest_nv_loss_rub=nv_rub,
        fva_vs_baseline_rub=fva_rub,
        artifact_uri=str(pkl_path),
    )
    if metrics:
        await state_repo.save_monitoring_metrics(dict(metrics))


def _sync_autoload_inmemory(
    artifact_store: LocalArtifactStore,
    state_repo: InMemoryStateRepository,
) -> None:
    latest = artifact_store.latest_model_version()
    if latest is None or state_repo.champion_version is not None:
        return
    meta = artifact_store.load_metadata(latest)
    metrics = meta.get("metrics") if isinstance(meta.get("metrics"), dict) else {}
    train_start = dt.date.fromisoformat(str(meta.get("train_start", "2024-02-01")))
    train_end = dt.date.fromisoformat(str(meta.get("train_end", "2025-10-31")))
    pkl_path = artifact_store.artifacts_dir / f"{latest}.pkl"
    nv_rub = str(
        metrics.get("l8_nv_loss_rub") or metrics.get("cal_nv_loss_rub") or "0.00"
    )
    fva_rub = str(
        metrics.get("fva_vs_baseline_rub")
        or metrics.get("cal_fva_vs_baseline_rub")
        or "0.00"
    )
    state_repo.champion_version = latest
    state_repo.models[latest] = {
        "model_version": latest,
        "backend": "lightgbm" if "lightgbm" in latest else "auto",
        "status": "CHAMPION",
        "train_start": train_start.isoformat(),
        "train_end": train_end.isoformat(),
        "backtest_nv_loss_rub": nv_rub,
        "fva_vs_baseline_rub": fva_rub,
        "artifact_uri": str(pkl_path),
    }
    if metrics:
        state_repo.latest_metrics = dict(metrics)


def build_container(settings: ServiceSettings | None = None) -> ServiceContainer:
    """Wire concrete adapters, YAML configs, engines, and services via DI."""
    active_settings = settings or ServiceSettings.from_env()
    train_cfg, variants_cfg = _load_optional_configs(active_settings.config_dir)

    state_repo: StateRepositoryPort
    if active_settings.use_postgres:
        state_repo = PostgresStateRepository(active_settings.database_url)
    else:
        state_repo = InMemoryStateRepository()

    artifact_store = LocalArtifactStore(active_settings.artifacts_dir)
    if isinstance(state_repo, InMemoryStateRepository):
        _sync_autoload_inmemory(artifact_store, state_repo)

    unc = train_cfg.get("uncensoring", {})
    target_builder = TargetBuilder(
        m_cap=float(unc.get("m_cap", 2.0)),
        max_delivery_delay_min=int(unc.get("max_delivery_delay_min", 120)),
        late_stockout_wh_threshold=float(unc.get("late_stockout_wh_threshold", 0.70)),
        clean_weight=float(unc.get("clean_weight", 1.0)),
        late_stockout_weight=float(unc.get("late_stockout_weight", 0.80)),
        early_stockout_weight=float(unc.get("early_stockout_weight", 0.45)),
    )
    feature_store = LeakageSafeFeatureStore()
    cqr_cfg = train_cfg.get("cqr", {})
    milp_cfg = train_cfg.get("milp", {})
    q_milp = tuple(
        float(q)
        for q in (
            train_cfg.get("quantiles_scenarios_20")
            or train_cfg.get("quantiles_milp")
            or ()
        )
    )
    solver_kwargs: dict[str, Any] = {}
    if q_milp:
        solver_kwargs["quantiles"] = q_milp

    milp_solver = HighsMilpSolver(
        timeout_sec=float(milp_cfg.get("timeout_sec", 3.0)),
        guardrail_alert_pct=float(milp_cfg.get("guardrail_alert_pct", 0.40)),
    )
    planner = ThreeVariantPlanner(
        solver=CascadingOrderSolver(milp_solver, **solver_kwargs),
        variant_modifiers=variants_cfg,
    )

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
            training_config=train_cfg,
        ),
        calibrate_service=CalibrationService(
            target_builder=target_builder,
            feature_store=feature_store,
            artifact_store=artifact_store,
            state_repo=state_repo,
            cqr_window_days=int(cqr_cfg.get("window_days", 30)),
        ),
        order_service=ForecastOrderService(
            target_builder=target_builder,
            feature_store=feature_store,
            planner=planner,
            scenario_builder=HourlyScenarioBuilder(),
            explainer=ForecastExplainer(),
            artifact_store=artifact_store,
            state_repo=state_repo,
            default_backend_contract=active_settings.backend_contract,
        ),
    )


def create_app(settings: ServiceSettings | None = None):
    """Create configured FastAPI app with auth, X-Request-ID, and Prometheus."""
    from fastapi import FastAPI, Request  # type: ignore[import-not-found]
    from fastapi.responses import (  # type: ignore[import-not-found]
        JSONResponse,
        PlainTextResponse,
    )

    from app.api.demo import build_demo_router
    from app.api.v1.router import build_v1_router

    container = build_container(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # type: ignore[type-arg]
        await _ensure_latest_champion_registered(
            container.artifact_store, container.state_repo
        )
        try:
            yield
        finally:
            if hasattr(container.state_repo, "close"):
                await container.state_repo.close()

    application = FastAPI(
        title="fresh-autoorder-service",
        version="0.1.0",
        description="ML auto-ordering service (Quantile GBDT + CQR + HiGHS MILP)",
        lifespan=lifespan,
    )
    application.state.settings = container.settings
    application.state.container = container

    _req_id_re = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

    @application.middleware("http")
    async def request_context_and_auth(request: Request, call_next: Any) -> Any:
        t0 = time.perf_counter()
        raw_req_id = request.headers.get("X-Request-ID", "").strip()
        req_id = raw_req_id if _req_id_re.match(raw_req_id) else str(uuid.uuid4())
        container.metrics.requests_total += 1
        token = container.settings.api_token
        allow_unauth = container.settings.allow_unauthenticated
        if (
            request.url.path.startswith("/api/v1/")
            and request.url.path != "/api/v1/demo/summary"
        ):
            if token is None and not allow_unauth:
                container.metrics.errors_total += 1
                resp = JSONResponse(
                    status_code=503,
                    content={
                        "error_code": "AUTH_NOT_CONFIGURED",
                        "message": "ML_API_TOKEN is required for /api/v1/* endpoints",
                    },
                )
                resp.headers["X-Request-ID"] = req_id
                resp.headers["X-Content-Type-Options"] = "nosniff"
                resp.headers["X-Frame-Options"] = "DENY"
                return resp
            if token is not None:
                auth_hdr = request.headers.get("Authorization", "")
                if not hmac.compare_digest(auth_hdr, f"Bearer {token}"):
                    container.metrics.errors_total += 1
                    resp = JSONResponse(
                        status_code=401,
                        content={
                            "error_code": "UNAUTHORIZED",
                            "message": "Invalid or missing Bearer token",
                        },
                    )
                    resp.headers["X-Request-ID"] = req_id
                    resp.headers["X-Content-Type-Options"] = "nosniff"
                    resp.headers["X-Frame-Options"] = "DENY"
                    return resp

        response = await call_next(request)
        if response.status_code >= 400:
            container.metrics.errors_total += 1
        container.metrics.last_latency_ms = round(
            (time.perf_counter() - t0) * 1000.0, 2
        )
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @application.get(
        "/metrics",
        include_in_schema=True,
        tags=["monitoring"],
        response_class=PlainTextResponse,
    )
    async def prometheus_metrics() -> Any:
        m = container.metrics
        champ = container.state_repo.champion_version or "none"
        lines = [
            "# HELP fresh_autoorder_requests_total Total HTTP requests.",
            "# TYPE fresh_autoorder_requests_total counter",
            f"fresh_autoorder_requests_total {m.requests_total}",
            "# HELP fresh_autoorder_errors_total Total HTTP >=400 responses.",
            "# TYPE fresh_autoorder_errors_total counter",
            f"fresh_autoorder_errors_total {m.errors_total}",
            "# HELP fresh_autoorder_last_latency_ms Last request latency ms.",
            "# TYPE fresh_autoorder_last_latency_ms gauge",
            f"fresh_autoorder_last_latency_ms {m.last_latency_ms}",
            f'fresh_autoorder_champion_info{{version="{champ}"}} 1',
        ]
        return PlainTextResponse("\n".join(lines) + "\n")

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
        elif isinstance(exc, InvalidConfigurationError):
            status_code = 400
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
