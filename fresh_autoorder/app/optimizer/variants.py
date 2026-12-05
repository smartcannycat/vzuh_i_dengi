"""Three-variant planner (lean / balance / stock) without overriding evaluate_orders."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain.economics import compute_guardrail_max_qty, compute_sku_economics
from app.domain.entities import BranchProfile, SkuEconomics
from app.ml.features import FeatureRow
from app.optimizer.fallback import CascadingOrderSolver
from app.optimizer.highs_milp import SkuOptimizationInput, SolverOutcome


@dataclass(frozen=True)
class ThreeVariantPlan:
    """Three candidate order options without ML-side recommended_variant override."""

    variants: dict[str, SolverOutcome]


class ThreeVariantPlanner:
    """Generates lean, balance, and stock variants via Cu parameterization."""

    def __init__(
        self,
        solver: CascadingOrderSolver | None = None,
        variant_modifiers: Mapping[str, Mapping[str, float]] | None = None,
    ) -> None:
        self.solver = solver or CascadingOrderSolver()
        self.variant_modifiers = dict(
            variant_modifiers
            or {
                "lean": {
                    "cu_multiplier": 0.60,
                    "goodwill_kopecks": 0,
                    "popular_goodwill_kopecks": 0,
                    "popular_goodwill_bps_of_price": 0,
                },
                "balance": {
                    "cu_multiplier": 1.00,
                    "goodwill_kopecks": 0,
                    "popular_goodwill_kopecks": 0,
                    "popular_goodwill_bps_of_price": 0,
                },
                "stock": {
                    "cu_multiplier": 1.00,
                    "goodwill_kopecks": 2500,
                    "popular_goodwill_kopecks": 0,
                    "popular_goodwill_bps_of_price": 5000,
                },
            }
        )

    def build_three_variants(
        self,
        *,
        branch: BranchProfile,
        skus: Sequence[SkuEconomics],
        feature_rows: Sequence[FeatureRow],
        quantile_demands: Sequence[Sequence[float]],
        no_evening_discount_day: bool = False,
        ml_available: bool = True,
        free_shelf_capacity_vol: float | None = None,
    ) -> ThreeVariantPlan:
        """Compute lean, balance, and stock plans using the same demand grid."""
        feat_by_sku = {f.sku_id: f for f in feature_rows}
        mov_map = {
            ws.workshop_id: ws.min_order_value_mov_kopecks
            for ws in branch.workshops.values()
        }
        shelf_cap = (
            free_shelf_capacity_vol
            if free_shelf_capacity_vol is not None
            else branch.shelf_capacity_vol
        )

        results: dict[str, SolverOutcome] = {}
        for variant_id in ("lean", "balance", "stock"):
            mods = self.variant_modifiers[variant_id]
            cu_mult = float(mods.get("cu_multiplier", 1.0))
            base_g = int(mods.get("goodwill_kopecks", 0))
            pop_g = int(mods.get("popular_goodwill_kopecks", 0))
            pop_bps = int(mods.get("popular_goodwill_bps_of_price", 0))

            opt_inputs: list[SkuOptimizationInput] = []
            for idx, sku in enumerate(skus):
                ws = branch.workshops.get(sku.workshop_id)
                pack = ws.pack_size if ws is not None else 1
                frow = feat_by_sku.get(sku.sku_id)
                dow_mean = frow.same_dow_mean_4w if frow is not None else 0.0
                dow_max = frow.same_dow_max_4w if frow is not None else 0.0
                is_cs = frow.cold_start_mode if frow is not None else False
                proxy_max = (
                    math.expm1(max(frow.features.get("subcat_roll_mean_14d", 0.0), 0.0))
                    if frow is not None
                    else 0.0
                )
                guardrail_max = compute_guardrail_max_qty(
                    dow_max,
                    sku.display_min_qty,
                    pack,
                    cold_start_mode=is_cs,
                    fallback_proxy_max=proxy_max,
                )

                extra_g = (
                    pop_g + (sku.price_kopecks * pop_bps) // 10000
                    if sku.popular
                    else 0
                )
                snap = compute_sku_economics(
                    sku,
                    mode=branch.markdown_policy_mode,
                    alpha_md=branch.alpha_md,
                    no_evening_discount_day=no_evening_discount_day,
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
                        guardrail_max_qty=guardrail_max,
                        unit_volume=sku.unit_volume,
                        quantile_demands=tuple(float(v) for v in quantile_demands[idx]),
                        same_dow_mean_4w=dow_mean,
                    )
                )

            results[variant_id] = self.solver.solve_with_fallback(
                opt_inputs,
                shelf_capacity_vol=shelf_cap,
                mov_kopecks_by_workshop=mov_map,
                ml_available=ml_available,
                baseline_features=feature_rows,
            )

        return ThreeVariantPlan(variants=results)
