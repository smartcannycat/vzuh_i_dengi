"""Three-level cascading Fallback guaranteeing a valid executable order."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np

from app.domain.economics import kopecks_to_rub_str
from app.ml.features import FeatureRow
from app.ml.quantile_gbdt import DEFAULT_QUANTILES_10, SeasonalDowBaseline
from app.optimizer.highs_milp import (
    HighsMilpSolver,
    SkuOptimizationInput,
    SolverOutcome,
    _build_guardrail_flags,
    _expected_loss_kopecks,
)


def _interpolate_quantile(
    probs: Sequence[float], values: Sequence[float], target_q: float
) -> float:
    return float(np.interp(target_q, probs, values))


class CascadingOrderSolver:
    """Level 1 (MILP) -> Level 2 (Relaxed / Quantile Round) -> Level 3 (Baseline)."""

    def __init__(
        self,
        milp_solver: HighsMilpSolver | None = None,
        *,
        quantiles: Sequence[float] = DEFAULT_QUANTILES_10,
    ) -> None:
        self.milp_solver = milp_solver or HighsMilpSolver()
        self.quantiles = tuple(float(q) for q in quantiles)
        self.baseline = SeasonalDowBaseline()

    def solve_with_fallback(
        self,
        items: Sequence[SkuOptimizationInput],
        *,
        shelf_capacity_vol: float | None = None,
        mov_kopecks_by_workshop: Mapping[str, int] | None = None,
        ml_available: bool = True,
        baseline_features: Sequence[FeatureRow] | None = None,
    ) -> SolverOutcome:
        """Execute 3-level fallback cascade with zero unhandled failures."""
        if not ml_available:
            return self._level_3_baseline(
                items,
                shelf_capacity_vol=shelf_capacity_vol,
                baseline_features=baseline_features,
            )

        res1 = self.milp_solver.solve(
            items,
            shelf_capacity_vol=shelf_capacity_vol,
            mov_kopecks_by_workshop=mov_kopecks_by_workshop,
            relax_soft_constraints=False,
        )
        if res1.status == "OPTIMAL_MILP":
            return res1

        res2 = self.milp_solver.solve(
            items,
            shelf_capacity_vol=shelf_capacity_vol,
            mov_kopecks_by_workshop=mov_kopecks_by_workshop,
            relax_soft_constraints=True,
        )
        if res2.status == "RELAXED_MILP":
            return res2

        return self._level_2_quantile_round(
            items, shelf_capacity_vol=shelf_capacity_vol
        )

    def _level_2_quantile_round(
        self,
        items: Sequence[SkuOptimizationInput],
        *,
        shelf_capacity_vol: float | None,
    ) -> SolverOutcome:
        return self._round_from_quantiles(
            items,
            shelf_capacity_vol=shelf_capacity_vol,
            status="QUANTILE_ROUND",
            fallback_level=2,
        )

    def _level_3_baseline(
        self,
        items: Sequence[SkuOptimizationInput],
        *,
        shelf_capacity_vol: float | None,
        baseline_features: Sequence[FeatureRow] | None,
    ) -> SolverOutcome:
        if baseline_features is not None and len(baseline_features) == len(items):
            b_q = self.baseline.predict_quantiles(baseline_features, self.quantiles)
            patched = [
                SkuOptimizationInput(
                    sku_id=it.sku_id,
                    workshop_id=it.workshop_id,
                    cu_kopecks=it.cu_kopecks,
                    co_kopecks=it.co_kopecks,
                    cost_kopecks=it.cost_kopecks,
                    pack_size=it.pack_size,
                    display_min_qty=it.display_min_qty,
                    guardrail_max_qty=it.guardrail_max_qty,
                    unit_volume=it.unit_volume,
                    quantile_demands=tuple(float(v) for v in b_q[idx]),
                    same_dow_mean_4w=it.same_dow_mean_4w,
                )
                for idx, it in enumerate(items)
            ]
        else:
            patched = list(items)
        return self._round_from_quantiles(
            patched,
            shelf_capacity_vol=shelf_capacity_vol,
            status="BASELINE_FALLBACK",
            fallback_level=3,
        )

    def _round_from_quantiles(
        self,
        items: Sequence[SkuOptimizationInput],
        *,
        shelf_capacity_vol: float | None,
        status: str,
        fallback_level: int,
    ) -> SolverOutcome:
        packs: dict[str, int] = {}
        for item in items:
            pack = max(1, item.pack_size)
            lo = math.ceil(max(0, item.display_min_qty) / pack)
            hi = max(lo, max(0, item.guardrail_max_qty) // pack)
            q_star = item.cu_kopecks / max(1, item.cu_kopecks + item.co_kopecks)
            if len(item.quantile_demands) == len(self.quantiles):
                target_u = _interpolate_quantile(
                    self.quantiles, item.quantile_demands, q_star
                )
            else:
                target_u = item.same_dow_mean_4w
            m = int(round(target_u / pack))
            packs[item.sku_id] = min(hi, max(lo, m))

        if shelf_capacity_vol is not None:
            item_by_id = {it.sku_id: it for it in items}
            cur_vol = sum(
                packs[it.sku_id] * max(1, it.pack_size) * it.unit_volume for it in items
            )
            ranked = sorted(
                items,
                key=lambda it: it.cu_kopecks / max(1e-6, it.unit_volume),
            )
            for it in ranked:
                if cur_vol <= shelf_capacity_vol:
                    break
                pack = max(1, it.pack_size)
                while packs[it.sku_id] > 0 and cur_vol > shelf_capacity_vol:
                    packs[it.sku_id] -= 1
                    cur_vol -= pack * it.unit_volume
            _ = item_by_id

        quantities = {
            it.sku_id: packs[it.sku_id] * max(1, it.pack_size) for it in items
        }
        loss_kop = int(
            round(
                sum(
                    _expected_loss_kopecks(it, quantities[it.sku_id]) for it in items
                )
            )
        )
        shelf_vol = round(
            sum(quantities[it.sku_id] * it.unit_volume for it in items), 4
        )
        return SolverOutcome(
            status=status,
            fallback_level=fallback_level,
            packs_by_sku=packs,
            quantities_by_sku=quantities,
            expected_nv_loss_kopecks=loss_kop,
            expected_nv_loss_rub=kopecks_to_rub_str(loss_kop),
            guardrail_flags=_build_guardrail_flags(items, quantities),
            shelf_allocated_vol=shelf_vol,
            mov_satisfied_by_workshop={},
        )
