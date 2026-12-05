"""Thin async FastAPI v1 controllers delegating all logic to Application Services."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, Request  # type: ignore[import-not-found]

from app.api.v1.schemas import (
    CalibrateRefreshRequest,
    FeedbackOverrideRequest,
    ForecastPredictRequest,
    IngestBatchRequest,
    OrderCalculateRequest,
    ScenariosGenerateRequest,
    TrainTriggerRequest,
)
from app.infrastructure.config_loader import load_branch_profile


def _resolve_source_dir(container: Any, raw_source: str | None) -> Path:
    """Resolve user-provided or default synthetic directory cleanly inside Docker."""
    data_dir: Path = container.settings.data_dir
    if not raw_source or not raw_source.strip():
        return data_dir / "synthetic" / "base"
    if raw_source.strip() in {"base", "weak", "strong"}:
        return data_dir / "synthetic" / raw_source.strip()
    candidate = Path(raw_source)
    if candidate.exists():
        return candidate
    cleaned = raw_source.replace("\\", "/").lstrip("./")
    if cleaned.startswith("data/"):
        cleaned = cleaned[len("data/") :]
    return data_dir / cleaned


async def _get_ingested(
    container: Any,
    source_dir: str | None,
    *,
    dish_routes: Mapping[str, str] | None = None,
    data_version: str | None = None,
    force_refresh: bool = False,
) -> Any:
    """Cache loaded CanonicalDataset per (source_path, dish_routes) for fast UI."""
    resolved = _resolve_source_dir(container, source_dir)
    routes_key = tuple(sorted((dish_routes or {}).items()))
    cache_key = (str(resolved.resolve()), routes_key)
    if not force_refresh and cache_key in container.dataset_cache:
        return container.dataset_cache[cache_key]
    branch = load_branch_profile(container.settings.branch_config_path)
    outcome = await container.ingest_service.ingest_directory(
        resolved,
        branch,
        data_version=data_version,
        dish_routes=dish_routes,
    )
    container.dataset_cache[cache_key] = outcome
    return outcome


def build_v1_router() -> APIRouter:
    """Create thin async /api/v1 router wired via app.state.container."""
    router = APIRouter(prefix="/api/v1", tags=["v1"])

    @router.post("/ingest/batch")
    async def ingest_batch(
        payload: IngestBatchRequest, request: Request
    ) -> dict[str, Any]:
        c = request.app.state.container
        outcome = await _get_ingested(
            c,
            payload.source_dir,
            dish_routes=payload.dish_routes,
            data_version=payload.data_version,
            force_refresh=True,
        )
        return {
            "run_id": outcome.run_id,
            "data_version": outcome.dataset.data_version,
            "all_passed": outcome.dq_report.all_passed,
            "block_training": outcome.dq_report.block_training,
            "gates": [
                {
                    "gate_code": g.gate_code,
                    "passed": g.passed,
                    "severity": g.severity,
                    "failed_rows_cnt": g.failed_rows_cnt,
                }
                for g in outcome.dq_report.gates
            ],
        }

    @router.post("/training/trigger")
    async def trigger_training(
        payload: TrainTriggerRequest, request: Request
    ) -> dict[str, Any]:
        c = request.app.state.container
        ing = await _get_ingested(c, payload.source_dir)
        bundle = await c.train_service.train_and_register(
            ing.dataset,
            ing.dq_report,
            train_end_date=payload.train_end_date,
            cal_end_date=payload.cal_end_date,
            model_version=payload.model_version,
            backend=payload.backend,
        )
        return {
            "model_version": bundle.model_version,
            "cal_date": bundle.cal_date.isoformat(),
            "metrics": bundle.metrics,
        }

    @router.post("/calibration/refresh")
    async def refresh_calibration(
        payload: CalibrateRefreshRequest, request: Request
    ) -> dict[str, Any]:
        c = request.app.state.container
        ing = await _get_ingested(c, payload.source_dir)
        bundle = c.order_service._active_bundle(payload.model_version)
        updated = await c.calibrate_service.refresh_calibration(
            ing.dataset,
            ing.dq_report,
            bundle,
            cal_end_date=payload.cal_end_date,
            window_days=payload.window_days,
        )
        return {
            "model_version": updated.model_version,
            "cal_date": updated.cal_date.isoformat(),
            "metrics": updated.metrics,
        }

    @router.post("/orders/calculate")
    async def calculate_orders(
        payload: OrderCalculateRequest,
        request: Request,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c = request.app.state.container
        ing = await _get_ingested(
            c, payload.source_dir, dish_routes=payload.dish_routes
        )
        return await c.order_service.calculate_orders(
            ing.dataset,
            payload.model_dump(mode="json"),
            idempotency_key=idempotency_key,
            model_version=payload.model_version,
        )

    @router.post("/scenarios/generate")
    async def generate_scenarios(
        payload: ScenariosGenerateRequest, request: Request
    ) -> dict[str, Any]:
        c = request.app.state.container
        ing = await _get_ingested(
            c, payload.source_dir, dish_routes=payload.dish_routes
        )
        return await c.order_service.generate_scenarios_20(
            ing.dataset,
            payload.model_dump(mode="json"),
            model_version=payload.model_version,
        )

    @router.post("/forecast/predict")
    async def predict_forecast(
        payload: ForecastPredictRequest, request: Request
    ) -> dict[str, Any]:
        c = request.app.state.container
        ing = await _get_ingested(
            c, payload.source_dir, dish_routes=payload.dish_routes
        )
        return await c.order_service.predict_forecast(
            ing.dataset,
            payload.model_dump(mode="json"),
            model_version=payload.model_version,
        )

    @router.get("/runs/{run_id}")
    async def get_run(run_id: str, request: Request) -> dict[str, Any]:
        c = request.app.state.container
        return await c.order_service.get_run(run_id)

    @router.post("/feedback/overrides")
    async def feedback_override(
        payload: FeedbackOverrideRequest, request: Request
    ) -> dict[str, Any]:
        c = request.app.state.container
        return await c.order_service.record_override_feedback(
            payload.model_dump(mode="json")
        )

    @router.get("/monitoring/metrics")
    async def monitoring_metrics(request: Request) -> dict[str, Any]:
        c = request.app.state.container
        return await c.order_service.get_monitoring_metrics()

    return router
