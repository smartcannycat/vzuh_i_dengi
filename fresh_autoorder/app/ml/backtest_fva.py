"""Chronological FVA Ladder (L0..L8) & Rolling-Origin CV backtest CLI."""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from app.domain.economics import (
    compute_guardrail_max_qty,
    compute_sku_economics,
    kopecks_to_rub_str,
)
from app.domain.entities import BranchProfile, CanonicalDataset
from app.dq.gates import DataQualityGateEngine
from app.infrastructure.adapters.vzuh_synth import VzuhSynthAdapter
from app.infrastructure.config_loader import (
    load_branch_profile,
    load_training_config,
    load_variants_config,
)
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle
from app.ml.cqr import CQRCalibrator, resolve_cqr_stratum
from app.ml.evaluation import (
    EvaluationSummary,
    check_champion_vs_challenger,
    evaluate_decisions_kopecks,
    load_ground_truth_for_eval_only,
    mean_pinball_loss,
)
from app.ml.explain import ForecastExplainer
from app.ml.features import FeatureRow, LeakageSafeFeatureStore
from app.ml.profile_wh import OrderStatProfileEstimator
from app.ml.quantile_gbdt import QuantileGridModel, SeasonalDowBaseline
from app.ml.target import TargetBuilder
from app.optimizer.fallback import CascadingOrderSolver
from app.optimizer.highs_milp import HighsMilpSolver, SkuOptimizationInput

CORE_FEATURES: frozenset[str] = frozenset(
    {
        "dow",
        "is_weekend",
        "doy_sin",
        "doy_cos",
        "week_of_month",
        "promo_discount_pct",
        "promo_cooldown",
        "cannibalization_group_promo",
        "log_price",
        "evening_discount_50",
        "sku_age_days",
        "is_cold_start",
        "lag_safe",
        "lag_safe_plus_1",
        "lag_7",
        "lag_14",
        "lag_21",
        "lag_28",
        "same_dow_log_std_4w",
        "same_dow_log_max_4w",
        "same_dow_log_iqr_4w",
        "roll_mean_14d",
        "roll_std_14d",
        "trend_7_28",
        "trend_vs_anchor",
        "roll_stockout_rate_28d",
        "subcat_roll_mean_14d",
        "workshop_roll_mean_14d",
        "workshop_id",
        "subcat",
        "price_tier",
        "promo_type",
    }
)
CALENDAR_FEATURES: frozenset[str] = frozenset(
    {
        "is_working_day_transfer",
        "is_maslenitsa",
        "is_no_evening_discount",
        "holiday_tier",
        "holiday_phase",
    }
)
PAYDAY_FEATURES: frozenset[str] = frozenset(
    {
        "payout_intensity_index",
        "is_shifted_payday_friday",
        "days_since_major_payout",
        "income_window",
    }
)
WEATHER_FEATURES: frozenset[str] = frozenset(
    {
        "forecast_apparent_temp_max",
        "temp_delta_7d",
        "forecast_heavy_rain",
        "forecast_drizzle",
        "forecast_wind_gust_alert",
        "forecast_ice_snow_flag",
        "heavy_rain_x_walk",
        "sku_thermal_profile",
    }
)
SMM_NOVELTY_FEATURES: frozenset[str] = frozenset(
    {
        "new_competitors_in_subcat",
        "smm_event_type",
        "novelty_phase",
    }
)

LADDER_SPECS: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("L2_GBDT_CORE", "GBDT Core (Lag + Promo + Price)", CORE_FEATURES),
    (
        "L3_CALENDAR",
        "+ Calendar (Holidays + Maslenitsa)",
        CORE_FEATURES | CALENDAR_FEATURES,
    ),
    (
        "L4_PAYDAYS",
        "+ Paydays (Income Window + Index)",
        CORE_FEATURES | CALENDAR_FEATURES | PAYDAY_FEATURES,
    ),
    (
        "L5_WEATHER",
        "+ Weather (T+1 + Delta7d + Walk)",
        CORE_FEATURES | CALENDAR_FEATURES | PAYDAY_FEATURES | WEATHER_FEATURES,
    ),
    (
        "L6_SMM_NOVELTY",
        "+ SMM & Novelty Lifecycle (All Features)",
        CORE_FEATURES
        | CALENDAR_FEATURES
        | PAYDAY_FEATURES
        | WEATHER_FEATURES
        | SMM_NOVELTY_FEATURES,
    ),
)

CV_FOLDS: tuple[tuple[str, dt.date, dt.date, dt.date, dt.date], ...] = (
    (
        "Q2_2025",
        dt.date(2025, 2, 28),
        dt.date(2025, 3, 31),
        dt.date(2025, 4, 1),
        dt.date(2025, 6, 30),
    ),
    (
        "Q3_2025",
        dt.date(2025, 5, 31),
        dt.date(2025, 6, 30),
        dt.date(2025, 7, 1),
        dt.date(2025, 9, 30),
    ),
    (
        "Q4_2025",
        dt.date(2025, 8, 31),
        dt.date(2025, 9, 30),
        dt.date(2025, 10, 1),
        dt.date(2025, 12, 31),
    ),
)


def _optimal_discrete_newsvendor_order(
    unit_quantiles: np.ndarray,
    cu_kopecks: int,
    co_kopecks: int,
    guardrail_max: int,
    display_min: int = 0,
) -> int:
    """Minimize discrete SAA expected Newsvendor loss over K unit quantiles."""
    q_arr = np.asarray(unit_quantiles, dtype=np.float64)
    lo = max(0, int(display_min))
    raw_hi = max(lo, int(math.ceil(float(np.max(q_arr)))))
    hi = max(lo, min(int(guardrail_max), raw_hi))
    if lo == hi:
        return lo
    candidates = np.arange(lo, hi + 1, dtype=np.float64)[:, None]
    under = np.maximum(q_arr[None, :] - candidates, 0.0)
    over = np.maximum(candidates - q_arr[None, :], 0.0)
    losses = cu_kopecks * np.sum(under, axis=1) + co_kopecks * np.sum(over, axis=1)
    best_idx = int(np.argmin(losses))
    return lo + best_idx


def _guardrail_for_row(
    frow: FeatureRow,
    display_min_qty: int,
    pack_size: int,
) -> int:
    proxy_max = math.expm1(max(frow.features.get("subcat_roll_mean_14d", 0.0), 0.0))
    return compute_guardrail_max_qty(
        frow.same_dow_max_4w,
        display_min_qty,
        pack_size,
        cold_start_mode=frow.cold_start_mode,
        fallback_proxy_max=proxy_max,
    )


def _unconstrained_orders_from_quantiles(
    feature_rows: Sequence[FeatureRow],
    unit_quantiles: np.ndarray,
    dataset: CanonicalDataset,
) -> dict[tuple[dt.date, str], int]:
    branch = dataset.branch
    orders: dict[tuple[dt.date, str], int] = {}
    for idx, frow in enumerate(feature_rows):
        cal = dataset.calendar.get(frow.date)
        if cal is not None and cal.op_override == "store_closed":
            orders[(frow.date, frow.sku_id)] = 0
            continue
        sku = dataset.skus[frow.sku_id]
        no_md = cal is not None and cal.op_override == "no_evening_discount"
        snap = compute_sku_economics(
            sku,
            mode=branch.markdown_policy_mode,
            alpha_md=branch.alpha_md,
            no_evening_discount_day=no_md,
            enforce_quantile_bounds=False,
        )
        ws = branch.workshops.get(sku.workshop_id)
        pack = ws.pack_size if ws is not None else 1
        guard_max = _guardrail_for_row(frow, sku.display_min_qty, pack)
        orders[(frow.date, frow.sku_id)] = _optimal_discrete_newsvendor_order(
            unit_quantiles[idx],
            snap.cu_kopecks,
            snap.co_kopecks,
            guard_max,
            sku.display_min_qty,
        )
    return orders


def _milp_orders_from_quantiles(
    feature_rows: Sequence[FeatureRow],
    unit_quantiles: np.ndarray,
    dataset: CanonicalDataset,
    solver: CascadingOrderSolver,
    balance_mods: Mapping[str, float],
) -> tuple[dict[tuple[dt.date, str], int], int, int]:
    """Run balance HighsMilpSolver per holdout day, tracking violations & L1."""
    by_day: dict[dt.date, list[tuple[FeatureRow, np.ndarray]]] = {}
    for idx, frow in enumerate(feature_rows):
        by_day.setdefault(frow.date, []).append((frow, unit_quantiles[idx]))

    branch = dataset.branch
    mov_map = {
        ws.workshop_id: ws.min_order_value_mov_kopecks
        for ws in branch.workshops.values()
    }
    cu_mult = float(balance_mods.get("cu_multiplier", 1.0))
    base_g = int(balance_mods.get("goodwill_kopecks", 0))
    pop_g = int(balance_mods.get("popular_goodwill_kopecks", 0))
    pop_bps = int(balance_mods.get("popular_goodwill_bps_of_price", 0))

    orders: dict[tuple[dt.date, str], int] = {}
    violations = 0
    l1_days = 0
    open_days = 0

    for day, entries in sorted(by_day.items()):
        cal = dataset.calendar.get(day)
        if cal is not None and cal.op_override == "store_closed":
            for frow, _ in entries:
                orders[(day, frow.sku_id)] = 0
            continue

        open_days += 1
        no_md = cal is not None and cal.op_override == "no_evening_discount"
        day_skus = [dataset.skus[frow.sku_id] for frow, _ in entries]
        day_feats = [frow for frow, _ in entries]
        opt_inputs: list[SkuOptimizationInput] = []

        for frow, q_row in entries:
            sku = dataset.skus[frow.sku_id]
            ws = branch.workshops.get(sku.workshop_id)
            pack = ws.pack_size if ws is not None else 1
            guard_max = _guardrail_for_row(frow, sku.display_min_qty, pack)
            extra_g = (
                pop_g + (sku.price_kopecks * pop_bps) // 10000
                if sku.popular
                else 0
            )
            snap = compute_sku_economics(
                sku,
                mode=branch.markdown_policy_mode,
                alpha_md=branch.alpha_md,
                no_evening_discount_day=no_md,
                goodwill_override_kopecks=base_g + extra_g,
                cu_multiplier=cu_mult,
                enforce_quantile_bounds=False,
            )
            opt_inputs.append(
                SkuOptimizationInput(
                    sku_id=sku.sku_id,
                    workshop_id=sku.workshop_id,
                    cu_kopecks=snap.cu_kopecks,
                    co_kopecks=snap.co_kopecks,
                    cost_kopecks=snap.cost_kopecks,
                    pack_size=pack,
                    display_min_qty=sku.display_min_qty,
                    guardrail_max_qty=guard_max,
                    unit_volume=sku.unit_volume,
                    quantile_demands=tuple(float(v) for v in q_row),
                    same_dow_mean_4w=frow.same_dow_mean_4w,
                )
            )

        bal = solver.solve_with_fallback(
            opt_inputs,
            shelf_capacity_vol=branch.shelf_capacity_vol,
            mov_kopecks_by_workshop=mov_map,
            ml_available=True,
            baseline_features=day_feats,
        )
        if bal.fallback_level == 1:
            l1_days += 1
        if (
            branch.shelf_capacity_vol is not None
            and bal.shelf_allocated_vol > branch.shelf_capacity_vol + 1e-6
        ):
            violations += 1
        if not all(bal.mov_satisfied_by_workshop.values()):
            violations += 1
        for s in day_skus:
            qty = bal.quantities_by_sku.get(s.sku_id, 0)
            orders[(day, s.sku_id)] = qty
            ws = branch.workshops.get(s.workshop_id)
            pack = ws.pack_size if ws is not None else 1
            if qty < s.display_min_qty or qty % pack != 0:
                violations += 1
    return orders, violations, int(round(100.0 * l1_days / max(1, open_days)))


def _mean_q_star(
    feature_rows: Sequence[FeatureRow], dataset: CanonicalDataset
) -> float:
    vals: list[float] = []
    branch = dataset.branch
    for frow in feature_rows:
        cal = dataset.calendar.get(frow.date)
        if cal is not None and cal.op_override == "store_closed":
            continue
        sku = dataset.skus[frow.sku_id]
        no_md = cal is not None and cal.op_override == "no_evening_discount"
        snap = compute_sku_economics(
            sku,
            mode=branch.markdown_policy_mode,
            alpha_md=branch.alpha_md,
            no_evening_discount_day=no_md,
            enforce_quantile_bounds=False,
        )
        vals.append(snap.critical_quantile)
    return sum(vals) / max(1, len(vals))


def _format_step_row(
    *,
    step_id: str,
    label: str,
    summary: EvaluationSummary,
    as_is_loss: int,
    base_loss: int,
    prev_loss: int | None,
    mean_q: float,
    pinball: float | None,
    violations: int = 0,
    l1_pct: int | None = None,
) -> dict[str, Any]:
    cur_loss = summary.total_nv_loss_kopecks
    fva_asis = round((cur_loss - as_is_loss) / max(1, as_is_loss) * 100.0, 2)
    fva_base = round((cur_loss - base_loss) / max(1, base_loss) * 100.0, 2)
    step_delta = (
        round((cur_loss - prev_loss) / max(1, prev_loss) * 100.0, 2)
        if prev_loss is not None
        else 0.0
    )
    return {
        "step_id": step_id,
        "label": label,
        "nv_loss_kopecks": cur_loss,
        "nv_loss_rub": summary.total_nv_loss_rub,
        "fva_vs_as_is_pct": fva_asis,
        "fva_vs_baseline_pct": fva_base,
        "step_delta_pct": step_delta,
        "osa_pct": round(summary.osa_rate * 100.0, 2),
        "mean_q_star_pct": round(mean_q * 100.0, 2),
        "osa_gap_pp": round(abs(summary.osa_rate - mean_q) * 100.0, 2),
        "fill_rate_pct": round(summary.fill_rate * 100.0, 2),
        "waste_rate_pct": round(summary.waste_rate * 100.0, 2),
        "pinball_loss": round(pinball, 5) if pinball is not None else None,
        "constraint_violations": violations,
        "l1_rate_pct": l1_pct,
    }


def _slice_dataset_up_to(
    dataset: CanonicalDataset, max_date: dt.date
) -> CanonicalDataset:
    return dataclasses.replace(
        dataset,
        calendar={d: c for d, c in dataset.calendar.items() if d <= max_date},
        facts=tuple(f for f in dataset.facts if f.date <= max_date),
    )


def _rolling_cqr_predict_test(
    model: QuantileGridModel,
    all_feats: Sequence[FeatureRow],
    tmap: Mapping[tuple[dt.date, str], Any],
    *,
    train_end: dt.date,
    test_start: dt.date,
    window_days: int,
    min_stratum_samples: int,
    stratify_by: str,
) -> tuple[np.ndarray, CQRCalibrator]:
    """Recalibrate CQR monthly on a rolling window of strictly closed <= m-2."""
    cal_pool = [
        f
        for f in all_feats
        if train_end < f.date
        and (f.date, f.sku_id) in tmap
        and tmap[(f.date, f.sku_id)].is_valid_target
    ]
    test_feats = [f for f in all_feats if f.date >= test_start]
    if not test_feats:
        return np.zeros((0, len(model.quantiles))), CQRCalibrator(
            model.quantiles, min_stratum_samples=min_stratum_samples
        )

    pred_pool = model.predict_log_quantiles(cal_pool)
    pred_test = model.predict_log_quantiles(test_feats)
    out_log = np.zeros_like(pred_test)

    pool_dates = np.array([f.date for f in cal_pool])
    y_pool = np.asarray(
        [tmap[(f.date, f.sku_id)].log_target for f in cal_pool], dtype=np.float64
    )
    w_pool = np.asarray(
        [tmap[(f.date, f.sku_id)].sample_weight for f in cal_pool], dtype=np.float64
    )
    strata_pool = [resolve_cqr_stratum(f, stratify_by) for f in cal_pool]

    months = sorted({(f.date.year, f.date.month) for f in test_feats})
    last_cqr = CQRCalibrator(
        model.quantiles, min_stratum_samples=min(min_stratum_samples, 60)
    )

    for yr, mo in months:
        m_start = dt.date(yr, mo, 1)
        # Strict LT_safe=2 gap before month start so CQR never peeks.
        cal_end = m_start - dt.timedelta(days=2)
        cal_start = max(
            train_end + dt.timedelta(days=1),
            cal_end - dt.timedelta(days=window_days - 1),
        )
        mask = (pool_dates >= cal_start) & (pool_dates <= cal_end)
        cqr = CQRCalibrator(
            model.quantiles, min_stratum_samples=min(min_stratum_samples, 60)
        )
        if int(np.sum(mask)) >= 30:
            sub_strata = [s for s, keep in zip(strata_pool, mask, strict=True) if keep]
            cqr.fit(
                pred_pool[mask],
                y_pool[mask],
                sample_weights=w_pool[mask],
                strata=sub_strata,
            )
            last_cqr = cqr

        t_idxs = [
            i
            for i, f in enumerate(test_feats)
            if f.date.year == yr and f.date.month == mo
        ]
        t_strata = [resolve_cqr_stratum(test_feats[i], stratify_by) for i in t_idxs]
        out_log[t_idxs] = last_cqr.apply_log_shifts(
            pred_test[t_idxs], strata=t_strata
        )

    return out_log, last_cqr


def run_scenario_backtest(
    scenario: str,
    *,
    data_root: Path,
    branch_cfg_path: Path,
    variants_cfg_path: Path,
    training_cfg_path: Path,
    backend: str = "auto",
    save_champion_dir: Path | None = None,
    run_cv: bool = True,
    allowed_features_override: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Run full L0..L8 FVA ladder with 20q + rolling 30d CQR + 2025 CV."""
    source_dir = data_root / scenario
    branch: BranchProfile = load_branch_profile(branch_cfg_path)
    variants_cfg = load_variants_config(variants_cfg_path)
    train_cfg = load_training_config(training_cfg_path)

    adapter = VzuhSynthAdapter()
    dataset = adapter.load(
        source_dir, branch, data_version=f"vzuh-synth-{scenario}"
    )
    dq_report = DataQualityGateEngine().validate(dataset)
    if dq_report.block_training:
        raise RuntimeError(f"[{scenario}] DQ-01/DQ-06 blocked training")

    gt_raw = load_ground_truth_for_eval_only(source_dir)
    demands_all = {k: v["true_full_price_demand"] for k, v in gt_raw.items()}

    quantiles = tuple(float(q) for q in train_cfg["quantiles_scenarios_20"])
    lgbm_presets = train_cfg["lgbm_presets"]
    body_params = {**lgbm_presets["body"], "n_estimators": 400}
    tail_params = {**lgbm_presets["tail"], "n_estimators": 400}
    cqr_win = int(train_cfg["cqr"]["window_days"])
    cqr_min_samples = int(train_cfg["cqr"]["min_stratum_samples"])
    stratify_by = str(train_cfg["cqr"]["default_stratification"])

    train_end = dt.date(2025, 11, 29)
    cal_end = dt.date(2025, 12, 29)
    test_start = dt.date(2026, 1, 1)
    warmup_start = dt.date(2024, 2, 1)

    profile = OrderStatProfileEstimator()
    profile.fit(
        _slice_dataset_up_to(dataset, train_end), train_end_date=train_end
    )
    targets = TargetBuilder().build(dataset, dq_report, profile)
    all_feats = LeakageSafeFeatureStore().build_matrix(dataset, targets)
    tmap = {(t.date, t.sku_id): t for t in targets}

    train_feats = [f for f in all_feats if warmup_start <= f.date <= train_end]
    cal_feats = [
        f
        for f in all_feats
        if train_end < f.date <= cal_end
        and (f.date, f.sku_id) in tmap
        and tmap[(f.date, f.sku_id)].is_valid_target
    ]
    test_feats = [f for f in all_feats if f.date >= test_start]
    test_dates = {f.date for f in test_feats}

    y_test = np.asarray(
        [math.log1p(demands_all[(f.date, f.sku_id)]) for f in test_feats],
        dtype=np.float64,
    )
    mean_q = _mean_q_star(test_feats, dataset)

    as_is_orders = {
        (f.date, f.sku_id): f.qty_ordered
        for f in dataset.facts
        if f.date in test_dates
    }
    as_is_sum = evaluate_decisions_kopecks(
        dataset.skus, dataset.calendar, demands_all, as_is_orders, branch
    )
    as_is_loss = as_is_sum.total_nv_loss_kopecks

    baseline_q = SeasonalDowBaseline().predict_quantiles(test_feats, quantiles)
    base_orders = _unconstrained_orders_from_quantiles(
        test_feats, baseline_q, dataset
    )
    base_sum = evaluate_decisions_kopecks(
        dataset.skus, dataset.calendar, demands_all, base_orders, branch
    )
    base_loss = base_sum.total_nv_loss_kopecks
    base_pb = mean_pinball_loss(y_test, np.log1p(baseline_q), quantiles)

    rows: list[dict[str, Any]] = [
        _format_step_row(
            step_id="L0_AS_IS",
            label="AS-IS Historical Orders",
            summary=as_is_sum,
            as_is_loss=as_is_loss,
            base_loss=base_loss,
            prev_loss=None,
            mean_q=mean_q,
            pinball=None,
        ),
        _format_step_row(
            step_id="L1_BASELINE",
            label="Seasonal DOW 4w Baseline",
            summary=base_sum,
            as_is_loss=as_is_loss,
            base_loss=base_loss,
            prev_loss=as_is_loss,
            mean_q=mean_q,
            pinball=base_pb,
        ),
    ]

    prev_loss = base_loss
    full_model: QuantileGridModel | None = None
    full_pred_test: np.ndarray | None = None
    final_allowed = allowed_features_override

    for step_id, label, allowed in LADDER_SPECS:
        model = QuantileGridModel(
            quantiles=quantiles,
            backend=backend,
            body_params=body_params,
            tail_params=tail_params,
            allowed_features=allowed,
            early_stopping_rounds=30,
        )
        model.fit(train_feats, targets)
        pred_test_log = model.predict_log_quantiles(test_feats)
        unit_test = np.maximum(np.expm1(pred_test_log), 0.0)
        pb = mean_pinball_loss(y_test, pred_test_log, quantiles)
        orders = _unconstrained_orders_from_quantiles(
            test_feats, unit_test, dataset
        )
        summary = evaluate_decisions_kopecks(
            dataset.skus, dataset.calendar, demands_all, orders, branch
        )
        rows.append(
            _format_step_row(
                step_id=step_id,
                label=label,
                summary=summary,
                as_is_loss=as_is_loss,
                base_loss=base_loss,
                prev_loss=prev_loss,
                mean_q=mean_q,
                pinball=pb,
            )
        )
        prev_loss = summary.total_nv_loss_kopecks
        if step_id == "L6_SMM_NOVELTY" and final_allowed is None:
            full_model = model
            full_pred_test = pred_test_log

    if final_allowed is not None:
        full_model = QuantileGridModel(
            quantiles=quantiles,
            backend=backend,
            body_params=body_params,
            tail_params=tail_params,
            allowed_features=final_allowed,
            early_stopping_rounds=30,
        )
        full_model.fit(train_feats, targets)
        full_pred_test = full_model.predict_log_quantiles(test_feats)

    assert full_model is not None and full_pred_test is not None

    # L7: Rolling 30-day CQR calibration across 2026 (strict <= m-2 cutoff).
    cqr_test_log, last_cqr = _rolling_cqr_predict_test(
        full_model,
        all_feats,
        tmap,
        train_end=train_end,
        test_start=test_start,
        window_days=cqr_win,
        min_stratum_samples=cqr_min_samples,
        stratify_by=stratify_by,
    )
    cqr_unit_test = np.maximum(np.expm1(cqr_test_log), 0.0)
    cqr_pb = mean_pinball_loss(y_test, cqr_test_log, quantiles)
    l7_orders = _unconstrained_orders_from_quantiles(
        test_feats, cqr_unit_test, dataset
    )
    l7_sum = evaluate_decisions_kopecks(
        dataset.skus, dataset.calendar, demands_all, l7_orders, branch
    )
    rows.append(
        _format_step_row(
            step_id="L7_CQR",
            label=f"+ Rolling {cqr_win}d CQR (workshop + cold_start)",
            summary=l7_sum,
            as_is_loss=as_is_loss,
            base_loss=base_loss,
            prev_loss=prev_loss,
            mean_q=mean_q,
            pinball=cqr_pb,
        )
    )

    # L8: + HiGHS MILP (Production Pipeline).
    solver = CascadingOrderSolver(HighsMilpSolver(), quantiles=quantiles)
    balance_mods = variants_cfg["balance"]
    l8_orders, violations, l1_rate = _milp_orders_from_quantiles(
        test_feats, cqr_unit_test, dataset, solver, balance_mods
    )
    l8_sum = evaluate_decisions_kopecks(
        dataset.skus, dataset.calendar, demands_all, l8_orders, branch
    )
    rows.append(
        _format_step_row(
            step_id="L8_HIGHS_MILP",
            label="+ HiGHS MILP (Full Production)",
            summary=l8_sum,
            as_is_loss=as_is_loss,
            base_loss=base_loss,
            prev_loss=l7_sum.total_nv_loss_kopecks,
            mean_q=mean_q,
            pinball=cqr_pb,
            violations=violations,
            l1_pct=l1_rate,
        )
    )

    seen_skus = {f.sku_id for f in train_feats}
    breakdown: dict[str, dict[str, Any]] = {}
    for seg_name, keep in (("SEEN_SKUS", True), ("NEW_2026_SKUS", False)):
        seg_keys = {
            (f.date, f.sku_id)
            for f in test_feats
            if (f.sku_id in seen_skus) == keep
        }
        if not seg_keys:
            continue
        seg_base = evaluate_decisions_kopecks(
            dataset.skus,
            dataset.calendar,
            demands_all,
            {k: v for k, v in base_orders.items() if k in seg_keys},
            branch,
        )
        seg_l8 = evaluate_decisions_kopecks(
            dataset.skus,
            dataset.calendar,
            demands_all,
            {k: v for k, v in l8_orders.items() if k in seg_keys},
            branch,
        )
        b_k = seg_base.total_nv_loss_kopecks
        m_k = seg_l8.total_nv_loss_kopecks
        breakdown[seg_name] = {
            "rows": seg_l8.n_rows,
            "baseline_rub": seg_base.total_nv_loss_rub,
            "l8_milp_rub": seg_l8.total_nv_loss_rub,
            "fva_vs_baseline_pct": round((m_k - b_k) / max(1, b_k) * 100.0, 2),
            "baseline_osa_pct": round(seg_base.osa_rate * 100.0, 2),
            "l8_osa_pct": round(seg_l8.osa_rate * 100.0, 2),
        }

    promo_ok, promo_reason = check_champion_vs_challenger(
        champion_nv_loss_kopecks=base_loss,
        challenger_nv_loss_kopecks=l8_sum.total_nv_loss_kopecks,
        baseline_nv_loss_kopecks=base_loss,
        osa_rate=l8_sum.osa_rate,
        mean_q_star=mean_q,
    )

    shap_samples: list[dict[str, Any]] = []
    sample_day = dt.date(2026, 2, 20)
    sample_rows = [f for f in test_feats if f.date == sample_day][:5]
    if not sample_rows:
        sample_rows = test_feats[:5]
    target_qs = [
        compute_sku_economics(
            dataset.skus[f.sku_id],
            mode=branch.markdown_policy_mode,
            alpha_md=branch.alpha_md,
            enforce_quantile_bounds=False,
        ).critical_quantile
        for f in sample_rows
    ]
    drivers = ForecastExplainer().explain_top_k(
        full_model, sample_rows, target_quantiles=target_qs, top_k=3
    )
    for frow, dlist, q_t in zip(sample_rows, drivers, target_qs, strict=True):
        shap_samples.append(
            {
                "date": frow.date.isoformat(),
                "sku_id": frow.sku_id,
                "sku_name": dataset.skus[frow.sku_id].name,
                "target_q_star": round(q_t, 3),
                "drivers": [
                    {
                        "feature": d.feature,
                        "label": d.label,
                        "impact_pct": d.impact_pct,
                    }
                    for d in dlist
                ],
            }
        )

    cv_results: list[dict[str, Any]] = []
    if run_cv:
        for fold_name, f_tr_end, f_cal_end, f_te_start, f_te_end in CV_FOLDS:
            sub_ds = _slice_dataset_up_to(dataset, f_te_end)
            f_prof = OrderStatProfileEstimator()
            f_prof.fit(
                _slice_dataset_up_to(sub_ds, f_tr_end), train_end_date=f_tr_end
            )
            f_targs = TargetBuilder().build(sub_ds, dq_report, f_prof)
            f_feats = LeakageSafeFeatureStore().build_matrix(sub_ds, f_targs)
            f_tmap = {(t.date, t.sku_id): t for t in f_targs}

            tr_f = [f for f in f_feats if warmup_start <= f.date <= f_tr_end]
            ca_f = [
                f
                for f in f_feats
                if f_tr_end < f.date <= f_cal_end
                and (f.date, f.sku_id) in f_tmap
                and f_tmap[(f.date, f.sku_id)].is_valid_target
            ]
            te_f = [f for f in f_feats if f_te_start <= f.date <= f_te_end]
            te_dates = {f.date for f in te_f}

            f_mod = QuantileGridModel(
                quantiles=quantiles,
                backend=backend,
                body_params=body_params,
                tail_params=tail_params,
                allowed_features=final_allowed,
                early_stopping_rounds=30,
            )
            f_mod.fit(tr_f, f_targs)
            f_cqr = CQRCalibrator(
                quantiles, min_stratum_samples=min(cqr_min_samples, 60)
            )
            f_cqr.fit(
                f_mod.predict_log_quantiles(ca_f),
                np.asarray(
                    [f_tmap[(f.date, f.sku_id)].log_target for f in ca_f],
                    dtype=np.float64,
                ),
                sample_weights=np.asarray(
                    [f_tmap[(f.date, f.sku_id)].sample_weight for f in ca_f],
                    dtype=np.float64,
                ),
                strata=[resolve_cqr_stratum(f, stratify_by) for f in ca_f],
            )
            te_unit = f_cqr.predict_units(
                f_mod.predict_log_quantiles(te_f),
                strata=[resolve_cqr_stratum(f, stratify_by) for f in te_f],
            )
            f_orders, f_viol, _ = _milp_orders_from_quantiles(
                te_f, te_unit, sub_ds, solver, balance_mods
            )
            f_ml_sum = evaluate_decisions_kopecks(
                sub_ds.skus, sub_ds.calendar, demands_all, f_orders, branch
            )

            f_asis_orders = {
                (f.date, f.sku_id): f.qty_ordered
                for f in sub_ds.facts
                if f.date in te_dates
            }
            f_asis_sum = evaluate_decisions_kopecks(
                sub_ds.skus, sub_ds.calendar, demands_all, f_asis_orders, branch
            )
            f_base_q = SeasonalDowBaseline().predict_quantiles(te_f, quantiles)
            f_base_orders = _unconstrained_orders_from_quantiles(
                te_f, f_base_q, sub_ds
            )
            f_base_sum = evaluate_decisions_kopecks(
                sub_ds.skus, sub_ds.calendar, demands_all, f_base_orders, branch
            )
            cv_results.append(
                {
                    "fold": fold_name,
                    "as_is_rub": f_asis_sum.total_nv_loss_rub,
                    "baseline_rub": f_base_sum.total_nv_loss_rub,
                    "l8_milp_rub": f_ml_sum.total_nv_loss_rub,
                    "fva_vs_as_is_pct": round(
                        (
                            f_ml_sum.total_nv_loss_kopecks
                            - f_asis_sum.total_nv_loss_kopecks
                        )
                        / max(1, f_asis_sum.total_nv_loss_kopecks)
                        * 100.0,
                        2,
                    ),
                    "fva_vs_baseline_pct": round(
                        (
                            f_ml_sum.total_nv_loss_kopecks
                            - f_base_sum.total_nv_loss_kopecks
                        )
                        / max(1, f_base_sum.total_nv_loss_kopecks)
                        * 100.0,
                        2,
                    ),
                    "osa_pct": round(f_ml_sum.osa_rate * 100.0, 2),
                    "violations": f_viol,
                }
            )

    saved_bundle_path: str | None = None
    fva_rub_str = kopecks_to_rub_str(base_loss - l8_sum.total_nv_loss_kopecks)
    if save_champion_dir is not None and scenario == "base":
        ver = f"qgrid-{full_model.backend}-{cal_end.isoformat()}-{scenario}"
        bundle = TrainedArtifactBundle(
            model_version=ver,
            cal_date=cal_end,
            train_start=warmup_start,
            train_end=train_end,
            model=full_model,
            cqr=last_cqr,
            profile_estimator=profile,
            metrics={
                "scenario": scenario,
                "l8_nv_loss_rub": l8_sum.total_nv_loss_rub,
                "fva_vs_baseline_rub": fva_rub_str,
                "fva_vs_as_is_pct": rows[-1]["fva_vs_as_is_pct"],
                "fva_vs_baseline_pct": rows[-1]["fva_vs_baseline_pct"],
                "osa_gap_pp": rows[-1]["osa_gap_pp"],
                "best_iterations": {
                    str(k): v for k, v in full_model.best_iterations.items()
                },
            },
        )
        store = LocalArtifactStore(save_champion_dir)
        saved_bundle_path = str(store.save_bundle(bundle))

    return {
        "scenario": scenario,
        "backend": full_model.backend,
        "quantiles_count": len(quantiles),
        "best_iterations": {
            str(k): v for k, v in full_model.best_iterations.items()
        },
        "dq_gates": [
            {"code": g.gate_code, "passed": g.passed, "failed": g.failed_rows_cnt}
            for g in dq_report.gates
        ],
        "n_train": len(train_feats),
        "n_cal": len(cal_feats),
        "n_test": len(test_feats),
        "champion_gate_passed": promo_ok,
        "champion_gate_reason": promo_reason,
        "fva_vs_baseline_rub": fva_rub_str,
        "saved_bundle_path": saved_bundle_path,
        "ladder": rows,
        "holdout_breakdown": breakdown,
        "cv_folds": cv_results,
        "shap_samples": shap_samples,
    }


def render_markdown_report(results: Sequence[dict[str, Any]]) -> str:
    """Render consolidated Markdown FVA ladder & Go/No-Go report."""
    lines: list[str] = [
        "# Отчёт офлайн-бэктеста и FVA-лестницы (vzuh-synth v1)",
        "",
        f"Дата генерации: `{dt.datetime.now(dt.UTC).strftime('%Y-%m-%d %H:%M UTC')}`",
        "",
        "> Примечание: все цифры ниже получены на синтетических данных "
        "`vzuh-synth` (`weak`, `base`, `strong`), не на фактических чеках филиала.",
        "",
        "## Сводка Go/No-Go (Holdout 2026: L8 HiGHS MILP, 20q + Rolling 30d CQR)",
        "",
        "| Сценарий | Бэкенд | L0 AS-IS (₽) | L1 Base (₽) | "
        "L8 MILP (₽) | FVA vs AS-IS | FVA vs Base | |OSA-q*| pp | Наруш. | Gate |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for res in results:
        l0 = res["ladder"][0]
        l1 = res["ladder"][1]
        l8 = res["ladder"][-1]
        gate = "PASS" if res["champion_gate_passed"] else res["champion_gate_reason"]
        lines.append(
            f"| `{res['scenario']}` | `{res['backend']}` | {l0['nv_loss_rub']} | "
            f"{l1['nv_loss_rub']} | {l8['nv_loss_rub']} | "
            f"{l8['fva_vs_as_is_pct']:+.2f}% | {l8['fva_vs_baseline_pct']:+.2f}% | "
            f"{l8['osa_gap_pp']:.2f} | {l8['constraint_violations']} | **{gate}** |"
        )

    for res in results:
        lines.extend(
            [
                "",
                f"## Сценарий `{res['scenario']}` (train={res['n_train']}, "
                f"cal={res['n_cal']}, test={res['n_test']})",
                "",
                "| Шаг | Описание | NV Loss (₽) | FVA vs AS-IS | FVA vs Base | "
                "Step Delta | Pinball | OSA % | Mean q* % | Fill % | Waste % |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | "
                "---: | ---: |",
            ]
        )
        for row in res["ladder"]:
            pb_str = (
                "-" if row["pinball_loss"] is None else f"{row['pinball_loss']:.5f}"
            )
            lines.append(
                f"| `{row['step_id']}` | {row['label']} | {row['nv_loss_rub']} | "
                f"{row['fva_vs_as_is_pct']:+.2f}% | "
                f"{row['fva_vs_baseline_pct']:+.2f}% | "
                f"{row['step_delta_pct']:+.2f}% | {pb_str} | "
                f"{row['osa_pct']:.2f}% | {row['mean_q_star_pct']:.2f}% | "
                f"{row['fill_rate_pct']:.2f}% | {row['waste_rate_pct']:.2f}% |"
            )

        if res.get("holdout_breakdown"):
            lines.extend(
                [
                    "",
                    "### Разбивка Holdout 2026: старые SKU vs новые SKU 2026",
                    "",
                    "| Сегмент | Строк | Baseline (₽) | L8 MILP (₽) | "
                    "FVA vs Base | Base OSA % | L8 OSA % |",
                    "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for seg_name, seg in res["holdout_breakdown"].items():
                lines.append(
                    f"| `{seg_name}` | {seg['rows']} | {seg['baseline_rub']} | "
                    f"{seg['l8_milp_rub']} | {seg['fva_vs_baseline_pct']:+.2f}% | "
                    f"{seg['baseline_osa_pct']:.2f}% | {seg['l8_osa_pct']:.2f}% |"
                )

        if res["cv_folds"]:
            lines.extend(
                [
                    "",
                    "### Rolling-Origin CV (2025)",
                    "",
                    "| Fold | AS-IS (₽) | Baseline (₽) | L8 MILP (₽) | "
                    "FVA vs AS-IS | FVA vs Base | OSA % | Нарушения |",
                    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for fold in res["cv_folds"]:
                lines.append(
                    f"| `{fold['fold']}` | {fold['as_is_rub']} | "
                    f"{fold['baseline_rub']} | {fold['l8_milp_rub']} | "
                    f"{fold['fva_vs_as_is_pct']:+.2f}% | "
                    f"{fold['fva_vs_baseline_pct']:+.2f}% | "
                    f"{fold['osa_pct']:.2f}% | {fold['violations']} |"
                )

        if res["shap_samples"]:
            lines.extend(
                ["", "### Примеры SHAP-факторов на квантиле q* (2026-02-20)", ""]
            )
            for smp in res["shap_samples"]:
                drv = ", ".join(
                    f"{d['label']} ({d['impact_pct']:+.1f}%)" for d in smp["drivers"]
                )
                lines.append(
                    f"- **{smp['sku_id']} ({smp['sku_name']}, "
                    f"q*={smp.get('target_q_star', 0.85)})**: {drv}"
                )

    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run FVA Ladder L0..L8 backtest.")
    parser.add_argument(
        "--scenarios",
        nargs="+",
        default=["base", "weak", "strong"],
        help="Scenarios under data-root to evaluate.",
    )
    parser.add_argument("--data-root", type=Path, default=Path("data/synthetic"))
    parser.add_argument(
        "--branch-config",
        type=Path,
        default=Path("fresh_autoorder/configs/branch_tukhachevskogo.yaml"),
    )
    parser.add_argument(
        "--variants-config",
        type=Path,
        default=Path("fresh_autoorder/configs/scenarios_variants.yaml"),
    )
    parser.add_argument(
        "--training-config",
        type=Path,
        default=Path("fresh_autoorder/configs/training_default.yaml"),
    )
    parser.add_argument("--backend", default="auto")
    parser.add_argument(
        "--save-champion-dir",
        type=Path,
        default=Path("fresh_autoorder/artifacts/models"),
    )
    parser.add_argument(
        "--report-out",
        type=Path,
        default=Path("fresh_autoorder/artifacts/fva_backtest_report.md"),
    )
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument(
        "--merge-json",
        nargs="+",
        type=Path,
        default=None,
        help="Merge precomputed scenario JSON files into one Markdown report.",
    )
    parser.add_argument("--skip-cv", action="store_true")
    args = parser.parse_args(argv)

    if args.merge_json:
        loaded = [
            json.loads(p.read_text(encoding="utf-8")) for p in args.merge_json
        ]
        report = render_markdown_report(loaded)
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(report, encoding="utf-8")
        print(f"Merged {len(loaded)} scenario reports into {args.report_out}")
        return 0

    results: list[dict[str, Any]] = []
    for scenario in args.scenarios:
        res = run_scenario_backtest(
            scenario,
            data_root=args.data_root,
            branch_cfg_path=args.branch_config,
            variants_cfg_path=args.variants_config,
            training_cfg_path=args.training_config,
            backend=args.backend,
            save_champion_dir=args.save_champion_dir,
            run_cv=not args.skip_cv,
        )
        results.append(res)
        l8 = res["ladder"][-1]
        print(
            f"[{scenario}] L8 NV_Loss={l8['nv_loss_rub']} RUB | "
            f"FVA vs AS-IS={l8['fva_vs_as_is_pct']:+.2f}% | "
            f"FVA vs Base={l8['fva_vs_baseline_pct']:+.2f}% | "
            f"|OSA-q*|={l8['osa_gap_pp']:.2f}pp"
        )

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        payload: Any = results[0] if len(results) == 1 else results
        args.json_out.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    if args.report_out is not None and not args.json_out:
        report = render_markdown_report(results)
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(report, encoding="utf-8")
        print(f"Report written to {args.report_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
