"""Evaluation metrics, Champion/Challenger gate, drift, and isolated FVA."""

from __future__ import annotations

import csv
import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.domain.economics import (
    compute_newsvendor_loss_kopecks,
    compute_sku_economics,
    kopecks_to_rub_str,
)
from app.domain.entities import BranchProfile, CalendarRecord, SkuEconomics


def mean_pinball_loss(
    y_true: np.ndarray,
    pred_quantiles: np.ndarray,
    quantiles: Sequence[float],
    sample_weights: np.ndarray | None = None,
) -> float:
    """Compute weighted mean Pinball Loss across all quantiles."""
    taus = np.asarray(quantiles, dtype=np.float64)[None, :]
    err = y_true[:, None] - pred_quantiles
    loss = np.maximum(taus * err, (taus - 1.0) * err)
    if sample_weights is None:
        return float(np.mean(loss))
    w = np.asarray(sample_weights, dtype=np.float64)[:, None]
    return float(np.sum(loss * w) / max(1e-12, float(np.sum(w)) * len(quantiles)))


def empirical_coverage(y_true: np.ndarray, pred_quantiles: np.ndarray) -> list[float]:
    """Return empirical P(y <= q_hat_k) coverage rate for each quantile."""
    if len(y_true) == 0:
        return [0.0] * pred_quantiles.shape[1]
    return [
        float(np.mean(y_true <= pred_quantiles[:, k]))
        for k in range(pred_quantiles.shape[1])
    ]


@dataclass(frozen=True)
class EvaluationSummary:
    """Aggregated business and calibration metrics in integer kopecks & RUB str."""

    total_nv_loss_kopecks: int
    total_nv_loss_rub: str
    osa_rate: float
    fill_rate: float
    waste_rate: float
    n_rows: int


def evaluate_decisions_kopecks(
    skus: Mapping[str, SkuEconomics],
    calendar: Mapping[dt.date, CalendarRecord],
    demands_by_key: Mapping[tuple[dt.date, str], int],
    orders_by_key: Mapping[tuple[dt.date, str], int],
    branch: BranchProfile,
) -> EvaluationSummary:
    """Evaluate realized orders against actual/latent demands in exact kopecks."""
    total_loss = 0
    total_demand = 0
    total_sales = 0
    total_ordered = 0
    total_waste = 0
    osa_hits = 0
    n_rows = 0

    for key, order_qty in orders_by_key.items():
        day, sku_id = key
        sku = skus.get(sku_id)
        if sku is None or key not in demands_by_key:
            continue
        cal = calendar.get(day)
        no_md = cal is not None and cal.op_override == "no_evening_discount"
        snap = compute_sku_economics(
            sku,
            mode=branch.markdown_policy_mode,
            alpha_md=branch.alpha_md,
            no_evening_discount_day=no_md,
            enforce_quantile_bounds=False,
        )
        demand = max(0, int(demands_by_key[key]))
        qty = max(0, int(order_qty))
        total_loss += compute_newsvendor_loss_kopecks(
            demand, qty, snap.cu_kopecks, snap.co_kopecks
        )
        sold = min(demand, qty)
        total_demand += demand
        total_sales += sold
        total_ordered += qty
        total_waste += max(qty - demand, 0)
        if demand <= qty:
            osa_hits += 1
        n_rows += 1

    return EvaluationSummary(
        total_nv_loss_kopecks=total_loss,
        total_nv_loss_rub=kopecks_to_rub_str(total_loss),
        osa_rate=round(osa_hits / max(1, n_rows), 4),
        fill_rate=round(total_sales / max(1, total_demand), 4),
        waste_rate=round(total_waste / max(1, total_ordered), 4),
        n_rows=n_rows,
    )


def check_champion_vs_challenger(
    *,
    champion_nv_loss_kopecks: int,
    challenger_nv_loss_kopecks: int,
    baseline_nv_loss_kopecks: int,
    osa_rate: float,
    mean_q_star: float,
    max_osa_gap: float = 0.04,
) -> tuple[bool, str]:
    """Promote challenger only if it beats baseline, champion, and aligns OSA."""
    if challenger_nv_loss_kopecks >= baseline_nv_loss_kopecks:
        return False, "FVA_VS_BASELINE_NON_POSITIVE"
    if challenger_nv_loss_kopecks > champion_nv_loss_kopecks:
        return False, "WORSE_THAN_CHAMPION"
    if abs(osa_rate - mean_q_star) > max_osa_gap:
        return False, "OSA_CALIBRATION_DRIFT"
    return True, "PROMOTED"


def compute_psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Compute Population Stability Index (PSI) between reference and current arrays."""
    if len(expected) == 0 or len(actual) == 0:
        return 0.0
    edges = np.unique(np.quantile(expected, np.linspace(0.0, 1.0, bins + 1)))
    if len(edges) < 2:
        return 0.0
    exp_cnt, _ = np.histogram(expected, bins=edges)
    act_cnt, _ = np.histogram(actual, bins=edges)
    exp_pct = np.clip(exp_cnt / max(1, len(expected)), 1e-4, None)
    act_pct = np.clip(act_cnt / max(1, len(actual)), 1e-4, None)
    return float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))


def detect_drift(
    *,
    expected_features: np.ndarray,
    actual_features: np.ndarray,
    osa_7d: float,
    mean_q_star_7d: float,
    recent_nv_loss_14d: int,
    baseline_nv_loss_14d: int,
    psi_threshold: float = 0.25,
) -> dict[str, bool]:
    """Detect Data Drift (PSI), Calibration Drift (±4pp), and Concept Drift."""
    n_cols = expected_features.shape[1] if expected_features.ndim == 2 else 0
    max_psi = max(
        (
            compute_psi(expected_features[:, j], actual_features[:, j])
            for j in range(n_cols)
        ),
        default=0.0,
    )
    return {
        "DATA_DRIFT": max_psi > psi_threshold,
        "CALIBRATION_DRIFT": abs(osa_7d - mean_q_star_7d) > 0.04,
        "CONCEPT_DRIFT": recent_nv_loss_14d > baseline_nv_loss_14d,
    }


def load_ground_truth_for_eval_only(
    source_dir: Path,
) -> dict[tuple[dt.date, str], dict[str, Any]]:
    """Load ground_truth_latent STRICTLY for offline backtest evaluation & FVA."""
    parquet_path = source_dir / "ground_truth_latent.parquet"
    csv_path = source_dir / "ground_truth_latent.csv"
    rows: list[dict[str, Any]] = []
    if parquet_path.exists():
        try:
            import polars as pl  # type: ignore[import-not-found]

            rows = pl.read_parquet(parquet_path).to_dicts()
        except ImportError:
            pass
    if not rows and csv_path.exists():
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
    out: dict[tuple[dt.date, str], dict[str, Any]] = {}
    for row in rows:
        day_raw = row["date"]
        day = (
            day_raw
            if isinstance(day_raw, dt.date)
            else dt.date.fromisoformat(str(day_raw))
        )
        out[(day, str(row["sku_id"]))] = {
            "true_full_price_demand": int(row["true_full_price_demand"]),
            "total_newsvendor_loss_rub": float(row["total_newsvendor_loss_rub"]),
            "oracle_newsvendor_loss_rub": float(row["oracle_newsvendor_loss_rub"]),
        }
    return out
