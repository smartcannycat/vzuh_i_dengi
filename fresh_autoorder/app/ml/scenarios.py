"""Bridge from CQR quantile grid + W(h) to 20 hourly scenarios."""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from app.domain.economics import half_price_kopecks_round_up
from app.domain.entities import BranchProfile, SkuEconomics
from app.ml.profile_wh import _BaseProfileMixin

SCENARIO_PROBS_20: tuple[float, ...] = tuple((s - 0.5) / 20.0 for s in range(1, 21))
INTERVAL_STARTS_12: list[str] = [f"{h:02d}:00" for h in range(10, 22)]


def _interp_or_extrapolate(
    probs: Sequence[float], values: Sequence[float], target_q: float
) -> float:
    """Interpolate quantiles or linearly extrapolate extreme tails [0.025, 0.975]."""
    p_arr = np.asarray(probs, dtype=np.float64)
    v_arr = np.asarray(values, dtype=np.float64)
    if len(p_arr) == 0:
        return 0.0
    if len(p_arr) == 1:
        return float(v_arr[0])
    if target_q < p_arr[0]:
        slope = (v_arr[1] - v_arr[0]) / max(1e-6, p_arr[1] - p_arr[0])
        return max(0.0, float(v_arr[0] + slope * (target_q - p_arr[0])))
    if target_q > p_arr[-1]:
        slope = (v_arr[-1] - v_arr[-2]) / max(1e-6, p_arr[-1] - p_arr[-2])
        return max(0.0, float(v_arr[-1] + slope * (target_q - p_arr[-1])))
    return max(0.0, float(np.interp(target_q, p_arr, v_arr)))


def _allocate_integer_hours(
    total_units: int, weights: Sequence[float], scenario_idx: int
) -> list[int]:
    """Allocate integer daily demand across hourly weights preserving exact sum."""
    n_slots = len(weights)
    if total_units <= 0:
        return [0] * n_slots
    raw = [total_units * w for w in weights]
    counts = [int(math.floor(x)) for x in raw]
    remainder = total_units - sum(counts)
    if remainder > 0:
        fracs = sorted(
            range(n_slots),
            key=lambda i: (raw[i] - counts[i], -((i - scenario_idx) % n_slots)),
            reverse=True,
        )
        for idx in fracs[:remainder]:
            counts[idx] += 1
    return counts


def _evening_slot_units(
    mean_evening: float, scenario_prob: float, discountable: bool
) -> int:
    """Generate integer markdown-slot demand scaling gently across scenario rank."""
    if not discountable or mean_evening <= 0.0:
        return 0
    scale = 0.55 + 0.90 * scenario_prob
    return max(0, int(round(mean_evening * scale)))


class HourlyScenarioBuilder:
    """Builds 20 hourly scenarios and 3 options matching backend/orders."""

    def build_evaluate_request(
        self,
        *,
        branch: BranchProfile,
        delivery_date: dt.date,
        data_version: str,
        skus: Sequence[SkuEconomics],
        input_quantiles: Sequence[float],
        calibrated_unit_quantiles: np.ndarray,
        profile_estimator: _BaseProfileMixin,
        options_quantities: Mapping[str, Mapping[str, int]],
        is_no_markdown_day: bool = False,
        include_availability_known: bool | None = None,
        backend_contract: str = "v2_target",
        evening_demand_by_sku: Mapping[str, float | int] | None = None,
    ) -> dict[str, Any]:
        """Build Request dict compatible with backend/orders/evaluate_orders."""
        if include_availability_known is None:
            emit_avail = backend_contract == "v2_target"
        else:
            emit_avail = include_availability_known

        use_legacy_even_price = (
            backend_contract == "v1_legacy" and not emit_avail
        )
        is_wk = delivery_date.weekday() >= 5
        opens_hr = int(branch.opens_at.split(":", 1)[0])
        md_hr = int(branch.markdown_at.split(":", 1)[0])
        starts = [f"{h:02d}:00" for h in range(opens_hr, md_hr + 1)]

        dishes: list[dict[str, Any]] = []
        sku_hourly_weights: dict[str, list[float]] = {}
        discountable_map: dict[str, bool] = {}

        for sku in sorted(skus, key=lambda s: s.sku_id):
            discountable = sku.evening_discount_50 and not is_no_markdown_day
            discountable_map[sku.sku_id] = discountable
            price_out = sku.price_kopecks
            if use_legacy_even_price and discountable and price_out % 2 == 1:
                # Preserve exact half_price = (p + 1) // 2 under price // 2 check.
                price_out = 2 * half_price_kopecks_round_up(price_out)

            dish_row: dict[str, Any] = {
                "sku": sku.sku_id,
                "workshop": sku.workshop_id,
                "price_kopecks": price_out,
                "cost_kopecks": sku.cost_kopecks,
                "popular": sku.popular,
                "discountable": discountable,
                "expires_at": branch.closes_at,
            }
            if emit_avail:
                dish_row["availability_known"] = sku.availability_known
            dishes.append(dish_row)
            sku_hourly_weights[sku.sku_id] = profile_estimator.daytime_hourly_weights(
                sku.sku_id,
                opens_hour=opens_hr,
                markdown_hour=md_hr,
                is_weekend=is_wk,
            )

        sku_idx_map = {sku.sku_id: i for i, sku in enumerate(skus)}
        scenarios: list[dict[str, Any]] = []
        for s_idx, prob in enumerate(SCENARIO_PROBS_20, start=1):
            demand_map: dict[str, list[int]] = {}
            for sku in sorted(skus, key=lambda s: s.sku_id):
                row_i = sku_idx_map[sku.sku_id]
                day_val = _interp_or_extrapolate(
                    input_quantiles, calibrated_unit_quantiles[row_i], prob
                )
                day_units = max(0, int(round(day_val)))
                daytime_hours = _allocate_integer_hours(
                    day_units, sku_hourly_weights[sku.sku_id], s_idx
                )
                mean_eve = (
                    float(evening_demand_by_sku.get(sku.sku_id, 0.0))
                    if evening_demand_by_sku
                    else 0.0
                )
                eve_units = _evening_slot_units(
                    mean_eve, prob, discountable_map[sku.sku_id]
                )
                demand_map[sku.sku_id] = [*daytime_hours, eve_units]
            scenarios.append({"id": f"s{s_idx:02d}", "demand": demand_map})

        options = [
            {
                "id": opt_id,
                "quantities": {
                    sku.sku_id: int(options_quantities[opt_id][sku.sku_id])
                    for sku in sorted(skus, key=lambda s: s.sku_id)
                },
            }
            for opt_id in ("lean", "balance", "stock")
        ]

        return {
            "branch_id": branch.branch_id,
            "delivery_date": delivery_date.isoformat(),
            "timezone": branch.timezone,
            "data_version": data_version,
            "opens_at": branch.opens_at,
            "markdown_at": branch.markdown_at,
            "closes_at": branch.closes_at,
            "interval_starts": starts,
            "dishes": dishes,
            "options": options,
            "scenarios": scenarios,
        }
