"""Thin async FastAPI v1 controllers delegating all logic to Application Services."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, Request  # type: ignore[import-not-found]

from app.api.v1.schemas import (
    BatchRunRequest,
    CalibrateRefreshRequest,
    FeedbackOverrideRequest,
    ForecastPredictRequest,
    IngestBatchRequest,
    OrderCalculateRequest,
    ScenariosGenerateRequest,
    TrainTriggerRequest,
)
from app.core.errors import InvalidConfigurationError
from app.infrastructure.config_loader import load_branch_profile


def _resolve_source_dir(container: Any, raw_source: str | None) -> Path:
    """Resolve data directory safely, blocking Path Traversal outside data_dir."""
    data_dir: Path = container.settings.data_dir.resolve()
    if not raw_source or not raw_source.strip():
        candidate = data_dir / "synthetic" / "base"
    elif raw_source.strip() in {"base", "weak", "strong"}:
        candidate = data_dir / "synthetic" / raw_source.strip()
    else:
        norm = raw_source.strip().replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if norm.startswith("data/"):
            norm = norm[len("data/") :]
        raw_path = Path(norm)
        candidate = raw_path if raw_path.is_absolute() else (data_dir / raw_path)

    resolved = candidate.resolve()
    if not resolved.is_relative_to(data_dir):
        raise InvalidConfigurationError(
            f"source_dir must stay inside data_dir: {raw_source!r}"
        )
    return resolved


_MAX_DATASET_CACHE = 8


async def _get_ingested(
    container: Any,
    source_dir: str | None,
    *,
    dish_routes: Mapping[str, str] | None = None,
    data_version: str | None = None,
    force_refresh: bool = False,
) -> Any:
    """Cache loaded CanonicalDataset per (source_path, dish_routes) with LRU bound."""
    resolved = _resolve_source_dir(container, source_dir)
    routes_key = tuple(sorted((dish_routes or {}).items()))
    cache_key = (str(resolved), routes_key)
    if not force_refresh and cache_key in container.dataset_cache:
        return container.dataset_cache[cache_key]
    branch = load_branch_profile(container.settings.branch_config_path)
    outcome = await container.ingest_service.ingest_directory(
        resolved,
        branch,
        data_version=data_version,
        dish_routes=dish_routes,
    )
    if force_refresh:
        container.order_service.clear_targets_cache()
    if len(container.dataset_cache) >= _MAX_DATASET_CACHE:
        container.dataset_cache.pop(next(iter(container.dataset_cache)))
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
        bundle = c.order_service.get_active_bundle(payload.model_version)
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
            dq_report=ing.dq_report,
        )

    @router.post("/orders/batch-run")
    async def batch_run_orders(
        payload: BatchRunRequest, request: Request
    ) -> dict[str, Any]:
        c = request.app.state.container
        ing = await _get_ingested(c, payload.source_dir)
        results: list[dict[str, Any]] = []
        failures: list[dict[str, str]] = []
        for idx, bid in enumerate(payload.branch_ids):
            try:
                req_dict = {
                    "branch_id": bid,
                    "order_date": payload.order_date.isoformat(),
                    "delivery_date": payload.delivery_date.isoformat(),
                    "mode": payload.mode,
                    "dry_run": payload.dry_run,
                    "include_shap": payload.include_shap,
                }
                idem = None if payload.dry_run else f"batch-{uuid.uuid4()}-{idx}"
                res = await c.order_service.calculate_orders(
                    ing.dataset,
                    req_dict,
                    idempotency_key=idem,
                    dq_report=ing.dq_report,
                )
                results.append(
                    {
                        "branch_id": bid,
                        "run_id": res["run_id"],
                        "solver_status": res["solver_status"],
                        "variants": res["variants"],
                    }
                )
            except Exception as exc:
                err_code = getattr(exc, "code", type(exc).__name__)
                failures.append({"branch_id": bid, "error": str(err_code)})
        return {
            "batch_id": str(uuid.uuid4()),
            "status": "COMPLETED" if not failures else "PARTIAL_FAILURE",
            "results": results,
            "failures": failures,
        }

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
            dq_report=ing.dq_report,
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
            dq_report=ing.dq_report,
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
