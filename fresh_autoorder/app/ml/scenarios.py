"""Bridge from CQR quantile grid + W(h) to 20 hourly scenarios for backend/orders."""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from app.domain.entities import BranchProfile, SkuEconomics
from app.ml.profile_wh import _BaseProfileMixin

SCENARIO_PROBS_20: tuple[float, ...] = tuple((s - 0.5) / 20.0 for s in range(1, 21))
INTERVAL_STARTS_12: list[str] = [f"{h:02d}:00" for h in range(10, 22)]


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
        # Deterministic phase rotation across scenarios preserves diversity and sum.
        fracs = sorted(
            range(n_slots),
            key=lambda i: (raw[i] - counts[i], -((i - scenario_idx) % n_slots)),
            reverse=True,
        )
        for idx in fracs[:remainder]:
            counts[idx] += 1
    return counts


class HourlyScenarioBuilder:
    """Builds 20 hourly scenarios and 3 options matching backend/orders contract."""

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
        include_availability_known: bool = True,
        evening_demand_by_sku: Mapping[str, int] | None = None,
    ) -> dict[str, Any]:
        """Build Request dict compatible with backend/orders/evaluate_orders."""
        dishes: list[dict[str, Any]] = []
        sku_hourly_weights: dict[str, list[float]] = {}

        for sku in sorted(skus, key=lambda s: s.sku_id):
            discountable = sku.evening_discount_50 and not is_no_markdown_day
            dish_row: dict[str, Any] = {
                "sku": sku.sku_id,
                "workshop": sku.workshop_id,
                "price_kopecks": sku.price_kopecks,
                "cost_kopecks": sku.cost_kopecks,
                "popular": sku.popular,
                "discountable": discountable,
                "expires_at": branch.closes_at,
            }
            if include_availability_known:
                dish_row["availability_known"] = sku.availability_known
            dishes.append(dish_row)
            sku_hourly_weights[sku.sku_id] = profile_estimator.daytime_hourly_weights(
                sku.sku_id, opens_hour=10, markdown_hour=21
            )

        sku_idx_map = {sku.sku_id: i for i, sku in enumerate(skus)}
        scenarios: list[dict[str, Any]] = []
        for s_idx, prob in enumerate(SCENARIO_PROBS_20, start=1):
            demand_map: dict[str, list[int]] = {}
            for sku in sorted(skus, key=lambda s: s.sku_id):
                row_i = sku_idx_map[sku.sku_id]
                day_val = float(
                    np.interp(prob, input_quantiles, calibrated_unit_quantiles[row_i])
                )
                day_units = max(0, int(round(day_val)))
                daytime_hours = _allocate_integer_hours(
                    day_units, sku_hourly_weights[sku.sku_id], s_idx
                )
                eve_units = (
                    int(evening_demand_by_sku.get(sku.sku_id, 0))
                    if evening_demand_by_sku
                    else 0
                )
                demand_map[sku.sku_id] = [*daytime_hours, max(0, eve_units)]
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
            "interval_starts": list(INTERVAL_STARTS_12),
            "dishes": dishes,
            "options": options,
            "scenarios": scenarios,
        }
