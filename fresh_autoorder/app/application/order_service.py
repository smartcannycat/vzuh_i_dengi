"""Use cases for order calculation, 20 scenarios, forecast, and override log."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import statistics
import time
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from app.core.errors import (
    IdempotencyConflictError,
    InvalidConfigurationError,
    ResourceNotFoundError,
)
from app.domain.economics import compute_lt_safe, compute_sku_economics
from app.domain.entities import (
    BranchProfile,
    CalendarRecord,
    CanonicalDataset,
    DQReport,
    SkuEconomics,
)
from app.domain.ports import StateRepositoryPort
from app.infrastructure.db.repositories import StoredForecastRun
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle
from app.ml.cqr import resolve_cqr_stratum
from app.ml.explain import ForecastExplainer
from app.ml.features import FeatureRow, LeakageSafeFeatureStore
from app.ml.scenarios import HourlyScenarioBuilder
from app.ml.target import TargetBuilder, TargetRow
from app.optimizer.variants import ThreeVariantPlanner


def _hash_payload(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _estimate_evening_demand(
    dataset: CanonicalDataset,
    target_date: dt.date,
    skus: Sequence[SkuEconomics],
    *,
    is_no_markdown_day: bool,
) -> dict[str, float]:
    """Estimate realistic 21:00-22:00 demand per SKU from trailing history."""
    if is_no_markdown_day:
        return {s.sku_id: 0.0 for s in skus}

    by_sku: dict[str, list[int]] = defaultdict(list)
    by_subcat: dict[str, list[int]] = defaultdict(list)
    lt_safe_by_ws = {
        ws_id: compute_lt_safe(
            ws.lead_time_days, ws.cut_off_time, dataset.branch.closes_at
        )
        for ws_id, ws in dataset.branch.workshops.items()
    }
    min_date = target_date - dt.timedelta(days=56)
    for fact in dataset.facts:
        sku_obj = dataset.skus.get(fact.sku_id)
        lt_safe = lt_safe_by_ws.get(sku_obj.workshop_id, 2) if sku_obj else 2
        cutoff_day = target_date - dt.timedelta(days=lt_safe)
        if min_date <= fact.date <= cutoff_day:
            if fact.store_open and fact.qty_markdown_50 >= 0:
                if (
                    fact.qty_markdown_50 > 0
                    or fact.qty_received > fact.qty_sold_daytime
                ):
                    by_sku[fact.sku_id].append(fact.qty_markdown_50)
                    if sku_obj is not None:
                        by_subcat[sku_obj.subcat].append(fact.qty_markdown_50)

    out: dict[str, float] = {}
    for sku in skus:
        if not sku.evening_discount_50:
            out[sku.sku_id] = 0.0
            continue
        hist = by_sku.get(sku.sku_id) or by_subcat.get(sku.subcat)
        out[sku.sku_id] = round(statistics.mean(hist), 2) if hist else 1.0
    return out


class ForecastOrderService:
    """Coordinates ML inference, CQR, MILP variants, 20 scenarios, and FVA."""

    def __init__(
        self,
        *,
        target_builder: TargetBuilder,
        feature_store: LeakageSafeFeatureStore,
        planner: ThreeVariantPlanner,
        scenario_builder: HourlyScenarioBuilder,
        explainer: ForecastExplainer,
        artifact_store: LocalArtifactStore,
        state_repo: StateRepositoryPort,
        default_backend_contract: str = "v1_legacy",
    ) -> None:
        self.target_builder = target_builder
        self.feature_store = feature_store
        self.planner = planner
        self.scenario_builder = scenario_builder
        self.explainer = explainer
        self.artifact_store = artifact_store
        self.state_repo = state_repo
        self.default_backend_contract = default_backend_contract
        self._bundle_cache: dict[str, tuple[float, TrainedArtifactBundle]] = {}
        self._targets_cache: dict[tuple[str, str], list[TargetRow]] = {}

    def clear_targets_cache(self) -> None:
        """Invalidate cached TargetRow matrices after a dataset refresh."""
        self._targets_cache.clear()

    def get_active_bundle(
        self, model_version: str | None = None
    ) -> TrainedArtifactBundle:
        """Load and cache the requested or active CHAMPION artifact bundle."""
        return self._active_bundle(model_version)

    def _active_bundle(self, model_version: str | None = None) -> TrainedArtifactBundle:
        ver = (
            model_version
            or self.state_repo.champion_version
            or self.artifact_store.latest_model_version()
        )
        if ver is None:
            raise ResourceNotFoundError("No trained CHAMPION model registered yet")
        pkl_path: Path = self.artifact_store.artifact_path(ver, ".pkl")
        if not pkl_path.exists():
            raise ResourceNotFoundError(f"Model artifact '{ver}' not found")
        mtime = pkl_path.stat().st_mtime
        cached = self._bundle_cache.get(ver)
        if cached is not None and cached[0] == mtime:
            return cached[1]
        bundle = self.artifact_store.load_bundle(ver)
        self._bundle_cache[ver] = (mtime, bundle)
        return bundle

    @staticmethod
    def _empty_dq_pass(branch: BranchProfile) -> DQReport:
        _ = branch
        return DQReport(
            gates=(),
            invalid_target_keys=frozenset(),
            blocked_sku_ids=frozenset(),
            requires_relaxed_milp=False,
            block_training=False,
        )

    @staticmethod
    def _validate_request_dates(
        dataset: CanonicalDataset,
        request_data: Mapping[str, Any],
    ) -> None:
        req_branch = request_data.get("branch_id")
        if req_branch and str(req_branch) != dataset.branch.branch_id:
            raise InvalidConfigurationError(
                f"Unknown branch_id '{req_branch}', expected "
                f"'{dataset.branch.branch_id}'"
            )
        order_raw = request_data.get("order_date")
        deliv_raw = request_data.get("delivery_date")
        if order_raw and deliv_raw:
            o_date = dt.date.fromisoformat(str(order_raw))
            d_date = dt.date.fromisoformat(str(deliv_raw))
            if d_date <= o_date:
                raise InvalidConfigurationError(
                    f"delivery_date ({d_date}) must be after order_date ({o_date})"
                )

    def _apply_sku_overrides(
        self,
        sku: SkuEconomics,
        resolved_ws: str,
        overrides: Mapping[str, Mapping[str, Any]] | None,
    ) -> SkuEconomics:
        ov = overrides.get(sku.sku_id) if overrides else None
        kwargs: dict[str, Any] = {}
        if resolved_ws != sku.workshop_id:
            kwargs["workshop_id"] = resolved_ws
        if ov:
            if "price_kopecks" in ov and ov["price_kopecks"] is not None:
                kwargs["price_kopecks"] = int(ov["price_kopecks"])
            if "cost_kopecks" in ov and ov["cost_kopecks"] is not None:
                kwargs["cost_kopecks"] = int(ov["cost_kopecks"])
                kwargs["cost_is_estimated"] = False
            if (
                "goodwill_penalty_kopecks" in ov
                and ov["goodwill_penalty_kopecks"] is not None
            ):
                kwargs["goodwill_penalty_kopecks"] = int(
                    ov["goodwill_penalty_kopecks"]
                )
        return replace(sku, **kwargs) if kwargs else sku

    def _get_targets_cached(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        bundle: TrainedArtifactBundle,
    ) -> list[TargetRow]:
        key = (dataset.data_version, bundle.model_version)
        if key not in self._targets_cache:
            self._targets_cache[key] = self.target_builder.build(
                dataset,
                dq_report=dq_report,
                profile_estimator=bundle.profile_estimator,
            )
        return self._targets_cache[key]

    def _prepare_day_inference(
        self,
        dataset: CanonicalDataset,
        bundle: TrainedArtifactBundle,
        *,
        delivery_date: dt.date,
        dq_report: DQReport | None = None,
        workshop_ids: Sequence[str] | None = None,
        dish_routes: Mapping[str, str] | None = None,
        economics_override: Mapping[str, Mapping[str, Any]] | None = None,
        stratify_by: str = "workshop_id",
    ) -> tuple[list[SkuEconomics], list[FeatureRow], np.ndarray, bool, bool, bool]:
        active_dq = dq_report or self._empty_dq_pass(dataset.branch)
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
            skus_all.append(
                self._apply_sku_overrides(sku, resolved_ws, economics_override)
            )

        cal = dataset.calendar.get(delivery_date)
        dataset_day = dataset
        used_synthetic_cal = False
        if cal is None and dataset.calendar:
            max_cal = max(dataset.calendar)
            gap_days = (delivery_date - max_cal).days
            if 0 < gap_days <= 14:
                ref_cal = dataset.calendar[max_cal]
                used_synthetic_cal = True
                cal = CalendarRecord(
                    date=delivery_date,
                    dow=delivery_date.weekday(),
                    is_weekend=delivery_date.weekday() >= 5,
                    is_working_day_transfer=False,
                    holiday_tier="none",
                    holiday_phase="none",
                    op_override="none",
                    income_window="neutral",
                    payout_intensity_index=0.0,
                    is_shifted_payday_friday=False,
                    days_since_major_payout=7,
                    forecast_apparent_temp_max=ref_cal.forecast_apparent_temp_max,
                    forecast_precip_bucket="dry",
                    forecast_wind_gust_alert=False,
                    forecast_ice_snow_flag=False,
                    forecast_issued_date=delivery_date - dt.timedelta(days=1),
                )
                dataset_day = replace(
                    dataset, calendar={**dataset.calendar, delivery_date: cal}
                )
        if cal is None:
            raise InvalidConfigurationError(
                f"No calendar or weather forecast available for {delivery_date}"
            )

        all_targets = self._get_targets_cached(dataset_day, active_dq, bundle)
        past_targets = [t for t in all_targets if t.date < delivery_date]
        frows = self.feature_store.build_matrix(
            dataset_day, past_targets, target_dates={delivery_date}
        )
        fmap = {f.sku_id: f for f in frows}
        ordered_feats = [fmap[s.sku_id] for s in skus_all if s.sku_id in fmap]
        ordered_skus = [s for s in skus_all if s.sku_id in fmap]

        store_closed = cal.op_override == "store_closed"
        no_md = cal.op_override == "no_evening_discount"

        if not ordered_feats:
            empty_q = np.zeros((0, len(bundle.model.quantiles)), dtype=np.float64)
            return [], [], empty_q, no_md, store_closed, used_synthetic_cal

        log_q = bundle.model.predict_log_quantiles(ordered_feats)
        strata = [resolve_cqr_stratum(f, stratify_by) for f in ordered_feats]
        unit_q = bundle.cqr.predict_units(log_q, strata=strata)
        return (
            ordered_skus,
            ordered_feats,
            unit_q,
            no_md,
            store_closed,
            used_synthetic_cal,
        )

    def _run_calculate_cpu(
        self,
        dataset: CanonicalDataset,
        bundle: TrainedArtifactBundle,
        request_data: dict[str, Any],
        dq_report: DQReport | None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], str, int]:
        order_date = dt.date.fromisoformat(str(request_data["order_date"]))
        delivery_date = dt.date.fromisoformat(str(request_data["delivery_date"]))
        mode = str(request_data.get("mode", "three_variants"))
        include_shap = bool(request_data.get("include_shap", True))
        active_dq = dq_report or self._empty_dq_pass(dataset.branch)

        (
            skus,
            feats,
            unit_q,
            no_md,
            store_closed,
            used_synth_cal,
        ) = self._prepare_day_inference(
            dataset,
            bundle,
            delivery_date=delivery_date,
            dq_report=active_dq,
            workshop_ids=request_data.get("workshop_ids"),
            dish_routes=request_data.get("dish_routes"),
            economics_override=request_data.get("economics_override"),
        )

        warnings: list[str] = []
        if used_synth_cal:
            warnings.append("SYNTHETIC_CALENDAR_FALLBACK")
        if store_closed:
            warnings.append("STORE_CLOSED")
        if no_md:
            warnings.append("NO_EVENING_DISCOUNT")
        n_est_cost = sum(1 for s in skus if s.cost_is_estimated)
        if n_est_cost > 0:
            warnings.append(f"COST_ESTIMATED:{n_est_cost}")
        n_cold = sum(1 for f in feats if f.cold_start_mode)
        if n_cold > 0:
            warnings.append(f"COLD_START:{n_cold}")
        blocked_set = active_dq.blocked_sku_ids
        n_blocked = sum(1 for s in skus if s.sku_id in blocked_set)
        if n_blocked > 0:
            warnings.append(f"DQ_BLOCKED_SKUS:{n_blocked}")

        if store_closed or not skus:
            zero_q = {s.sku_id: 0 for s in skus}
            plan_variants = {
                vid: {"expected_nv_loss_rub": "0.00", "total_units": 0}
                for vid in ("lean", "balance", "stock")
            }
            solver_status = "STORE_CLOSED" if store_closed else "EMPTY"
            fallback_lvl = 1
            selected_qty = zero_q
            selected_flags = {s.sku_id: "NORMAL" for s in skus}
            snaps = [
                compute_sku_economics(
                    s,
                    mode=dataset.branch.markdown_policy_mode,
                    alpha_md=dataset.branch.alpha_md,
                    no_evening_discount_day=no_md,
                    enforce_quantile_bounds=False,
                )
                for s in skus
            ]
            drivers_list: list[list[Any]] = [[] for _ in skus]
        else:
            valid_indices = [
                i for i, s in enumerate(skus) if s.sku_id not in blocked_set
            ]
            valid_skus = [skus[i] for i in valid_indices]
            valid_feats = [feats[i] for i in valid_indices]
            valid_q = [unit_q[i].tolist() for i in valid_indices]

            selected_qty = {}
            selected_flags = {}
            if valid_skus:
                plan = self.planner.build_three_variants(
                    branch=dataset.branch,
                    skus=valid_skus,
                    feature_rows=valid_feats,
                    quantile_demands=valid_q,
                    no_evening_discount_day=no_md,
                    ml_available=True,
                )
                sel = plan.variants["balance"]
                solver_status = sel.status
                fallback_lvl = sel.fallback_level
                if fallback_lvl > 1:
                    warnings.append(f"FALLBACK_LEVEL_{fallback_lvl}")
                selected_qty.update(sel.quantities_by_sku)
                selected_flags.update(sel.guardrail_flags)
                plan_variants = {
                    vid: {
                        "expected_nv_loss_rub": res.expected_nv_loss_rub,
                        "total_units": sum(res.quantities_by_sku.values()),
                    }
                    for vid, res in plan.variants.items()
                }
            else:
                solver_status = "BASELINE_FALLBACK"
                fallback_lvl = 3
                warnings.append("FALLBACK_LEVEL_3")
                plan_variants = {
                    vid: {"expected_nv_loss_rub": "0.00", "total_units": 0}
                    for vid in ("lean", "balance", "stock")
                }

            for i, s in enumerate(skus):
                if s.sku_id in blocked_set:
                    fb_qty = max(0, int(round(feats[i].same_dow_mean_4w)))
                    selected_qty[s.sku_id] = fb_qty
                    selected_flags[s.sku_id] = "DQ_BLOCKED_FALLBACK"
                    for pv in plan_variants.values():
                        pv["total_units"] = int(pv["total_units"]) + fb_qty

            snaps = [
                compute_sku_economics(
                    s,
                    mode=dataset.branch.markdown_policy_mode,
                    alpha_md=dataset.branch.alpha_md,
                    no_evening_discount_day=no_md,
                    enforce_quantile_bounds=False,
                )
                for s in skus
            ]
            target_qs = [sn.critical_quantile for sn in snaps]
            drivers_list = (
                self.explainer.explain_top_k(
                    bundle.model, feats, target_quantiles=target_qs
                )
                if include_shap
                else [[] for _ in skus]
            )

        quantiles = bundle.model.quantiles
        by_ws: dict[str, list[dict[str, Any]]] = {}
        db_items: list[dict[str, Any]] = []
        for idx, sku in enumerate(skus):
            snap = snaps[idx]
            qty = selected_qty.get(sku.sku_id, 0)
            row_q = unit_q[idx]
            q_dict = (
                {
                    "p05": 0.0,
                    "p50": 0.0,
                    "p85": 0.0,
                    "p95": 0.0,
                }
                if store_closed
                else {
                    "p05": round(float(np.interp(0.05, quantiles, row_q)), 2),
                    "p50": round(float(np.interp(0.50, quantiles, row_q)), 2),
                    "p85": round(float(np.interp(0.85, quantiles, row_q)), 2),
                    "p95": round(float(np.interp(0.95, quantiles, row_q)), 2),
                }
            )
            shap_dicts = [
                {
                    "feature": d.feature,
                    "impact_pct": d.impact_pct,
                    "label": d.label,
                }
                for d in drivers_list[idx]
            ]
            flag = selected_flags.get(sku.sku_id, "NORMAL")
            avail = feats[idx].availability_known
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
                    "forecast_quantiles": q_dict,
                    "guardrail_flag": flag,
                    "availability_known": avail,
                    "cold_start_mode": feats[idx].cold_start_mode,
                    "top_shap_drivers": shap_dicts,
                }
            )
            db_items.append(
                {
                    "variant_id": "balance",
                    "workshop_id": sku.workshop_id,
                    "sku_id": sku.sku_id,
                    "order_qty_units": qty,
                    "price_kopecks": snap.price_kopecks,
                    "cost_kopecks": snap.cost_kopecks,
                    "cu_kopecks": snap.cu_kopecks,
                    "co_kopecks": snap.co_kopecks,
                    "target_quantile_q": snap.critical_quantile,
                    "quantiles_json": json.dumps(q_dict),
                    "guardrail_flag": flag,
                    "availability_known": avail,
                    "shap_top3_json": json.dumps(shap_dicts, ensure_ascii=False),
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
        response: dict[str, Any] = {
            "run_id": run_id,
            "status": "COMPLETED",
            "branch_id": dataset.branch.branch_id,
            "order_date": order_date.isoformat(),
            "delivery_date": delivery_date.isoformat(),
            "data_version": dataset.data_version,
            "model_version": bundle.model_version,
            "calibration_date": bundle.cal_date.isoformat(),
            "solver_status": solver_status,
            "fallback_level": fallback_lvl,
            "variants": (
                plan_variants
                if mode == "three_variants"
                else {"balance": plan_variants["balance"]}
            ),
            "workshops": workshops_out,
            "warnings": warnings,
        }
        return response, db_items, solver_status, fallback_lvl

    async def calculate_orders(
        self,
        dataset: CanonicalDataset,
        request_data: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        model_version: str | None = None,
        dq_report: DQReport | None = None,
    ) -> dict[str, Any]:
        """Compute variants and SHAP without owning orders or selecting winner."""
        self._validate_request_dates(dataset, request_data)
        dry_run = bool(request_data.get("dry_run", False))
        force_recalc = bool(request_data.get("force_recalculate", False))
        req_hash = _hash_payload(
            {k: v for k, v in request_data.items() if k != "force_recalculate"}
        )

        if not dry_run:
            if not idempotency_key:
                raise IdempotencyConflictError(
                    "Idempotency-Key header is required when dry_run is false",
                    code="MISSING_IDEMPOTENCY_KEY",
                )
            existing = await self.state_repo.get_by_idempotency(
                idempotency_key,
                "__FORCE_NEW_KEY__" if force_recalc else req_hash,
            )
            if existing is not None:
                return existing.response

        bundle = self._active_bundle(model_version)
        order_date = dt.date.fromisoformat(str(request_data["order_date"]))
        delivery_date = dt.date.fromisoformat(str(request_data["delivery_date"]))
        mode = str(request_data.get("mode", "three_variants"))

        t0 = time.perf_counter()
        response, db_items, solver_status, fallback_lvl = await asyncio.to_thread(
            self._run_calculate_cpu, dataset, bundle, request_data, dq_report
        )
        latency_ms = int(round((time.perf_counter() - t0) * 1000.0))

        if not dry_run:
            await self.state_repo.save_run(
                StoredForecastRun(
                    run_id=str(response["run_id"]),
                    idempotency_key=idempotency_key,
                    request_hash=req_hash,
                    branch_id=dataset.branch.branch_id,
                    order_date=order_date,
                    delivery_date=delivery_date,
                    mode=mode,
                    model_version=bundle.model_version,
                    cal_date=bundle.cal_date,
                    solver_status=solver_status,
                    fallback_level=fallback_lvl,
                    response=response,
                    dry_run=False,
                    snapshot_hash=req_hash,
                    latency_ms=latency_ms,
                ),
                items=db_items,
            )
        return response

    def _run_scenarios_cpu(
        self,
        dataset: CanonicalDataset,
        bundle: TrainedArtifactBundle,
        request_data: dict[str, Any],
        dq_report: DQReport | None,
    ) -> dict[str, Any]:
        delivery_date = dt.date.fromisoformat(str(request_data["delivery_date"]))
        include_avail = request_data.get("include_availability_known")
        contract = str(
            request_data.get("backend_contract") or self.default_backend_contract
        )
        (
            skus,
            feats,
            unit_q,
            no_md,
            store_closed,
            _,
        ) = self._prepare_day_inference(
            dataset,
            bundle,
            delivery_date=delivery_date,
            dq_report=dq_report,
            workshop_ids=request_data.get("workshop_ids"),
            dish_routes=request_data.get("dish_routes"),
        )
        fmap = {f.sku_id: f for f in feats}
        skus_with_avail = [
            replace(s, availability_known=fmap[s.sku_id].availability_known)
            for s in skus
        ]
        if store_closed:
            zero_q = {s.sku_id: 0 for s in skus_with_avail}
            options_q = {v: zero_q for v in ("lean", "balance", "stock")}
            unit_q = np.zeros_like(unit_q)
            eve_demands = zero_q
        else:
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
            eve_demands = _estimate_evening_demand(
                dataset, delivery_date, skus_with_avail, is_no_markdown_day=no_md
            )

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
            backend_contract=contract,
            evening_demand_by_sku=eve_demands,
        )

    async def generate_scenarios_20(
        self,
        dataset: CanonicalDataset,
        request_data: dict[str, Any],
        *,
        model_version: str | None = None,
        dq_report: DQReport | None = None,
    ) -> dict[str, Any]:
        """Generate 20 hourly scenarios & 3 options for backend/orders."""
        self._validate_request_dates(dataset, request_data)
        bundle = self._active_bundle(model_version)
        return await asyncio.to_thread(
            self._run_scenarios_cpu, dataset, bundle, request_data, dq_report
        )

    def _run_predict_cpu(
        self,
        dataset: CanonicalDataset,
        bundle: TrainedArtifactBundle,
        request_data: dict[str, Any],
        dq_report: DQReport | None,
    ) -> dict[str, Any]:
        delivery_date = dt.date.fromisoformat(str(request_data["delivery_date"]))
        (
            skus,
            feats,
            unit_q,
            no_md,
            store_closed,
            used_synth_cal,
        ) = self._prepare_day_inference(
            dataset,
            bundle,
            delivery_date=delivery_date,
            dq_report=dq_report,
            workshop_ids=request_data.get("workshop_ids"),
            dish_routes=request_data.get("dish_routes"),
        )
        quantiles = bundle.model.quantiles
        warnings: list[str] = []
        if used_synth_cal:
            warnings.append("SYNTHETIC_CALENDAR_FALLBACK")
        if store_closed:
            warnings.append("STORE_CLOSED")
        if no_md:
            warnings.append("NO_EVENING_DISCOUNT")
        n_cold = sum(1 for f in feats if f.cold_start_mode)
        if n_cold > 0:
            warnings.append(f"COLD_START:{n_cold}")

        items: list[dict[str, Any]] = []
        for idx, sku in enumerate(skus):
            row_q = unit_q[idx]
            q_dict = (
                {"p05": 0.0, "p50": 0.0, "p85": 0.0, "p95": 0.0}
                if store_closed
                else {
                    "p05": round(float(np.interp(0.05, quantiles, row_q)), 2),
                    "p50": round(float(np.interp(0.50, quantiles, row_q)), 2),
                    "p85": round(float(np.interp(0.85, quantiles, row_q)), 2),
                    "p95": round(float(np.interp(0.95, quantiles, row_q)), 2),
                }
            )
            items.append(
                {
                    "sku_id": sku.sku_id,
                    "workshop_id": sku.workshop_id,
                    "expected_demand_units": q_dict["p50"],
                    "forecast_quantiles": q_dict,
                    "availability_known": feats[idx].availability_known,
                    "cold_start_mode": feats[idx].cold_start_mode,
                }
            )
        return {
            "branch_id": dataset.branch.branch_id,
            "delivery_date": delivery_date.isoformat(),
            "data_version": dataset.data_version,
            "forecast_version": bundle.model_version,
            "items": items,
            "warnings": warnings,
        }

    async def predict_forecast(
        self,
        dataset: CanonicalDataset,
        request_data: dict[str, Any],
        *,
        model_version: str | None = None,
        dq_report: DQReport | None = None,
    ) -> dict[str, Any]:
        """Return calibrated quantiles payload for Django adapters.forecast."""
        self._validate_request_dates(dataset, request_data)
        bundle = self._active_bundle(model_version)
        return await asyncio.to_thread(
            self._run_predict_cpu, dataset, bundle, request_data, dq_report
        )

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
