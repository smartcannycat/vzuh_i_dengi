"""Use cases for order calculation, 20 scenarios, forecast, and override log."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from app.core.errors import IdempotencyConflictError, ResourceNotFoundError
from app.domain.economics import compute_sku_economics
from app.domain.entities import BranchProfile, CanonicalDataset, SkuEconomics
from app.infrastructure.db.repositories import (
    InMemoryStateRepository,
    StoredForecastRun,
)
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle
from app.ml.explain import ForecastExplainer
from app.ml.features import FeatureRow, LeakageSafeFeatureStore
from app.ml.scenarios import HourlyScenarioBuilder
from app.ml.target import TargetBuilder
from app.optimizer.variants import ThreeVariantPlanner


def _hash_payload(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ForecastOrderService:
    """Coordinates ML inference, CQR, MILP variants, 20 scenarios, and FVA feedback."""

    def __init__(
        self,
        *,
        target_builder: TargetBuilder,
        feature_store: LeakageSafeFeatureStore,
        planner: ThreeVariantPlanner,
        scenario_builder: HourlyScenarioBuilder,
        explainer: ForecastExplainer,
        artifact_store: LocalArtifactStore,
        state_repo: InMemoryStateRepository,
    ) -> None:
        self.target_builder = target_builder
        self.feature_store = feature_store
        self.planner = planner
        self.scenario_builder = scenario_builder
        self.explainer = explainer
        self.artifact_store = artifact_store
        self.state_repo = state_repo

    def _active_bundle(self, model_version: str | None = None) -> TrainedArtifactBundle:
        ver = model_version or self.state_repo.champion_version
        if ver is None:
            raise ResourceNotFoundError("No trained CHAMPION model registered yet")
        return self.artifact_store.load_bundle(ver)

    def _prepare_day_inference(
        self,
        dataset: CanonicalDataset,
        bundle: TrainedArtifactBundle,
        *,
        delivery_date: dt.date,
        workshop_ids: Sequence[str] | None = None,
        dish_routes: Mapping[str, str] | None = None,
        stratify_by: str = "workshop_id",
    ) -> tuple[list[SkuEconomics], list[FeatureRow], Any, bool]:
        branch = dataset.branch
        skus_all: list[SkuEconomics] = []
        ws_filter = set(workshop_ids) if workshop_ids else None
        for sku in sorted(dataset.skus.values(), key=lambda s: s.sku_id):
            if delivery_date < sku.launch_date:
                continue
            resolved_ws = (
                dish_routes.get(sku.sku_id, sku.workshop_id)
                if dish_routes
                else sku.workshop_id
            )
            if ws_filter is not None and resolved_ws not in ws_filter:
                continue
            if resolved_ws != sku.workshop_id:
                sku = SkuEconomics(
                    sku_id=sku.sku_id,
                    workshop_id=resolved_ws,
                    subcat=sku.subcat,
                    name=sku.name,
                    price_tier=sku.price_tier,
                    sku_thermal_profile=sku.sku_thermal_profile,
                    evening_discount_50=sku.evening_discount_50,
                    price_kopecks=sku.price_kopecks,
                    cost_kopecks=sku.cost_kopecks,
                    cost_is_estimated=sku.cost_is_estimated,
                    launch_date=sku.launch_date,
                    popular=sku.popular,
                    availability_known=sku.availability_known,
                    unit_volume=sku.unit_volume,
                    display_min_qty=sku.display_min_qty,
                )
            skus_all.append(sku)

        targets = [
            t
            for t in self.target_builder.build(
                dataset,
                dq_report=self._empty_dq_pass(branch),
                profile_estimator=bundle.profile_estimator,
            )
            if t.date < delivery_date
        ]
        frows = self.feature_store.build_matrix(
            dataset, targets, target_dates={delivery_date}
        )
        fmap = {f.sku_id: f for f in frows}
        ordered_feats = [fmap[s.sku_id] for s in skus_all if s.sku_id in fmap]
        ordered_skus = [s for s in skus_all if s.sku_id in fmap]

        log_q = bundle.model.predict_log_quantiles(ordered_feats)
        strata = [f.categorical.get(stratify_by, "global") for f in ordered_feats]
        unit_q = bundle.cqr.predict_units(log_q, strata=strata)
        cal = dataset.calendar.get(delivery_date)
        no_md = cal is not None and cal.op_override == "no_evening_discount"
        return ordered_skus, ordered_feats, unit_q, no_md

    @staticmethod
    def _empty_dq_pass(branch: BranchProfile) -> Any:
        from app.domain.entities import DQReport

        _ = branch
        return DQReport(
            gates=(),
            invalid_target_keys=frozenset(),
            blocked_sku_ids=frozenset(),
            requires_relaxed_milp=False,
            block_training=False,
        )

    async def calculate_orders(
        self,
        dataset: CanonicalDataset,
        request_data: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        model_version: str | None = None,
    ) -> dict[str, Any]:
        """Compute variants and SHAP without owning orders or selecting winner."""
        dry_run = bool(request_data.get("dry_run", False))
        force_recalc = bool(request_data.get("force_recalculate", False))
        req_hash = _hash_payload(request_data)

        if not dry_run:
            if not idempotency_key:
                raise IdempotencyConflictError(
                    "Idempotency-Key header is required when dry_run is false",
                    code="MISSING_IDEMPOTENCY_KEY",
                )
            if not force_recalc:
                existing = await self.state_repo.get_by_idempotency(
                    idempotency_key, req_hash
                )
                if existing is not None:
                    return existing.response

        bundle = self._active_bundle(model_version)
        order_date = dt.date.fromisoformat(str(request_data["order_date"]))
        delivery_date = dt.date.fromisoformat(str(request_data["delivery_date"]))
        dish_routes = request_data.get("dish_routes")
        workshop_ids = request_data.get("workshop_ids")
        mode = str(request_data.get("mode", "three_variants"))
        include_shap = bool(request_data.get("include_shap", True))

        skus, feats, unit_q, no_md = self._prepare_day_inference(
            dataset,
            bundle,
            delivery_date=delivery_date,
            workshop_ids=workshop_ids,
            dish_routes=dish_routes,
        )
        plan = self.planner.build_three_variants(
            branch=dataset.branch,
            skus=skus,
            feature_rows=feats,
            quantile_demands=unit_q.tolist(),
            no_evening_discount_day=no_md,
        )
        drivers_list = (
            self.explainer.explain_top_k(bundle.model, feats)
            if include_shap
            else [[] for _ in skus]
        )

        selected_outcome = plan.variants["balance"]
        quantiles = bundle.model.quantiles
        q_idx = {round(q, 3): i for i, q in enumerate(quantiles)}

        by_ws: dict[str, list[dict[str, Any]]] = {}
        for idx, sku in enumerate(skus):
            snap = compute_sku_economics(
                sku,
                mode=dataset.branch.markdown_policy_mode,
                alpha_md=dataset.branch.alpha_md,
                no_evening_discount_day=no_md,
                enforce_quantile_bounds=False,
            )
            qty = selected_outcome.quantities_by_sku.get(sku.sku_id, 0)
            row_q = unit_q[idx]
            by_ws.setdefault(sku.workshop_id, []).append(
                {
                    "sku_id": sku.sku_id,
                    "sku_name": sku.name,
                    "workshop_id": sku.workshop_id,
                    "order_qty_units": qty,
                    "price_kopecks": snap.price_kopecks,
                    "cost_kopecks": snap.cost_kopecks,
                    "cu_kopecks": snap.cu_kopecks,
                    "co_kopecks": snap.co_kopecks,
                    "target_quantile_q": snap.critical_quantile,
                    "forecast_quantiles": {
                        "p05": round(float(row_q[q_idx.get(0.05, 0)]), 2),
                        "p50": round(float(row_q[q_idx.get(0.55, len(row_q) // 2)]), 2),
                        "p85": round(float(row_q[q_idx.get(0.85, -2)]), 2),
                        "p95": round(float(row_q[q_idx.get(0.95, -1)]), 2),
                    },
                    "guardrail_flag": selected_outcome.guardrail_flags.get(
                        sku.sku_id, "NORMAL"
                    ),
                    "availability_known": feats[idx].availability_known,
                    "cold_start_mode": feats[idx].cold_start_mode,
                    "top_shap_drivers": [
                        {
                            "feature": d.feature,
                            "impact_pct": d.impact_pct,
                            "label": d.label,
                        }
                        for d in drivers_list[idx]
                    ],
                }
            )

        workshops_out = []
        for ws_id, items in sorted(by_ws.items()):
            ws_cfg = dataset.branch.workshops.get(ws_id)
            tot_kop = sum(
                it["order_qty_units"] * it["cost_kopecks"] for it in items
            )
            workshops_out.append(
                {
                    "workshop_id": ws_id,
                    "lead_time_days": ws_cfg.lead_time_days if ws_cfg else 1,
                    "cut_off_local": ws_cfg.cut_off_time if ws_cfg else "14:00",
                    "total_order_cost_rub": f"{tot_kop // 100}.{tot_kop % 100:02d}",
                    "items": items,
                }
            )

        run_id = str(uuid.uuid4())
        variants_summary = {
            vid: {
                "expected_nv_loss_rub": res.expected_nv_loss_rub,
                "total_units": sum(res.quantities_by_sku.values()),
            }
            for vid, res in plan.variants.items()
        }
        response: dict[str, Any] = {
            "run_id": run_id,
            "status": "COMPLETED",
            "branch_id": dataset.branch.branch_id,
            "order_date": order_date.isoformat(),
            "delivery_date": delivery_date.isoformat(),
            "data_version": dataset.data_version,
            "model_version": bundle.model_version,
            "calibration_date": bundle.cal_date.isoformat(),
            "solver_status": selected_outcome.status,
            "fallback_level": selected_outcome.fallback_level,
            "variants": (
                variants_summary
                if mode == "three_variants"
                else {"balance": variants_summary["balance"]}
            ),
            "workshops": workshops_out,
            "warnings": [],
        }

        if not dry_run:
            await self.state_repo.save_run(
                StoredForecastRun(
                    run_id=run_id,
                    idempotency_key=idempotency_key,
                    request_hash=req_hash,
                    branch_id=dataset.branch.branch_id,
                    order_date=order_date,
                    delivery_date=delivery_date,
                    mode=mode,
                    model_version=bundle.model_version,
                    cal_date=bundle.cal_date,
                    solver_status=selected_outcome.status,
                    fallback_level=selected_outcome.fallback_level,
                    response=response,
                )
            )
        return response

    async def generate_scenarios_20(
        self,
        dataset: CanonicalDataset,
        request_data: dict[str, Any],
        *,
        model_version: str | None = None,
    ) -> dict[str, Any]:
        """Generate 20 hourly scenarios & 3 options for backend/orders."""
        bundle = self._active_bundle(model_version)
        delivery_date = dt.date.fromisoformat(str(request_data["delivery_date"]))
        include_avail = bool(request_data.get("include_availability_known", True))
        skus, feats, unit_q, no_md = self._prepare_day_inference(
            dataset,
            bundle,
            delivery_date=delivery_date,
            workshop_ids=request_data.get("workshop_ids"),
            dish_routes=request_data.get("dish_routes"),
        )
        # Update availability_known from cold-start status on target day.
        fmap = {f.sku_id: f for f in feats}
        skus_with_avail = [
            SkuEconomics(
                sku_id=s.sku_id,
                workshop_id=s.workshop_id,
                subcat=s.subcat,
                name=s.name,
                price_tier=s.price_tier,
                sku_thermal_profile=s.sku_thermal_profile,
                evening_discount_50=s.evening_discount_50,
                price_kopecks=s.price_kopecks,
                cost_kopecks=s.cost_kopecks,
                cost_is_estimated=s.cost_is_estimated,
                launch_date=s.launch_date,
                popular=s.popular,
                availability_known=fmap[s.sku_id].availability_known,
                unit_volume=s.unit_volume,
                display_min_qty=s.display_min_qty,
            )
            for s in skus
        ]
        plan = self.planner.build_three_variants(
            branch=dataset.branch,
            skus=skus_with_avail,
            feature_rows=feats,
            quantile_demands=unit_q.tolist(),
            no_evening_discount_day=no_md,
        )
        options_q = {
            vid: res.quantities_by_sku for vid, res in plan.variants.items()
        }
        return self.scenario_builder.build_evaluate_request(
            branch=dataset.branch,
            delivery_date=delivery_date,
            data_version=dataset.data_version,
            skus=skus_with_avail,
            input_quantiles=bundle.model.quantiles,
            calibrated_unit_quantiles=unit_q,
            profile_estimator=bundle.profile_estimator,
            options_quantities=options_q,
            is_no_markdown_day=no_md,
            include_availability_known=include_avail,
        )

    async def predict_forecast(
        self,
        dataset: CanonicalDataset,
        request_data: dict[str, Any],
        *,
        model_version: str | None = None,
    ) -> dict[str, Any]:
        """Return lightweight forecast payload for Django adapters.forecast."""
        bundle = self._active_bundle(model_version)
        delivery_date = dt.date.fromisoformat(str(request_data["delivery_date"]))
        skus, feats, unit_q, _ = self._prepare_day_inference(
            dataset,
            bundle,
            delivery_date=delivery_date,
            workshop_ids=request_data.get("workshop_ids"),
            dish_routes=request_data.get("dish_routes"),
        )
        mid_idx = len(bundle.model.quantiles) // 2
        return {
            "branch_id": dataset.branch.branch_id,
            "delivery_date": delivery_date.isoformat(),
            "data_version": dataset.data_version,
            "forecast_version": bundle.model_version,
            "items": [
                {
                    "sku_id": sku.sku_id,
                    "workshop_id": sku.workshop_id,
                    "expected_demand_units": round(float(unit_q[idx, mid_idx]), 2),
                    "availability_known": feats[idx].availability_known,
                    "cold_start_mode": feats[idx].cold_start_mode,
                }
                for idx, sku in enumerate(skus)
            ],
            "warnings": [],
        }

    async def record_override_feedback(
        self, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Passively store manager override event emitted by Django for FVA."""
        override_id = str(uuid.uuid4())
        record = {
            "override_id": override_id,
            "branch_id": str(payload["branch_id"]),
            "delivery_date": str(payload["delivery_date"]),
            "sku_id": str(payload["sku_id"]),
            "order_version": int(payload["order_version"]),
            "system_qty": int(payload["system_qty"]),
            "manual_qty": int(payload["manual_qty"]),
            "reason": str(payload["reason"]).strip(),
            "created_at": dt.datetime.now(dt.UTC).isoformat(),
        }
        await self.state_repo.save_feedback_override(record)
        return {"override_id": override_id, "status": "RECORDED"}

    async def get_run(self, run_id: str) -> dict[str, Any]:
        """Return previously stored calculation response."""
        run = await self.state_repo.get_run(run_id)
        return run.response

    async def get_monitoring_metrics(self) -> dict[str, Any]:
        """Return aggregated monitoring metrics from state repository."""
        return await self.state_repo.get_monitoring_metrics()
