"""500+ property-based tests for MILP, 3-level Fallback, and 3 strategies."""

from __future__ import annotations

import datetime as dt
import math
import random
import unittest

from app.domain.entities import (
    BranchProfile,
    MarkdownPolicyMode,
    SkuEconomics,
    WorkshopConstraint,
)
from app.ml.features import FeatureRow
from app.optimizer.fallback import CascadingOrderSolver
from app.optimizer.highs_milp import HighsMilpSolver, SkuOptimizationInput
from app.optimizer.shelf_reserve import ShelfReservation, ShelfReservationManager
from app.optimizer.variants import ThreeVariantPlanner


class MilpPropertyTests(unittest.TestCase):
    def test_500_random_store_configs_never_fail_and_respect_constraints(self) -> None:
        rng = random.Random(202612)
        solver = CascadingOrderSolver(HighsMilpSolver(use_scipy_if_available=False))

        for case_idx in range(500):
            n_skus = rng.randint(2, 12)
            items: list[SkuOptimizationInput] = []
            for j in range(n_skus):
                pack = rng.choice([1, 2, 4])
                disp = rng.choice([0, 1, 2, 3])
                dow_mean = rng.uniform(1.0, 20.0)
                guard = max(int(math.floor(2.5 * dow_mean * 1.3)), disp + 2 * pack)
                base_q = sorted(rng.uniform(0.0, dow_mean * 1.5) for _ in range(10))
                items.append(
                    SkuOptimizationInput(
                        sku_id=f"SKU_{j:03d}",
                        workshop_id="TO_GO" if j % 2 == 0 else "FACTORY",
                        cu_kopecks=rng.randint(15000, 50000),
                        co_kopecks=rng.randint(2000, 12000),
                        cost_kopecks=rng.randint(6000, 20000),
                        pack_size=pack,
                        display_min_qty=disp,
                        guardrail_max_qty=guard,
                        unit_volume=round(rng.uniform(0.4, 2.0), 2),
                        quantile_demands=tuple(base_q),
                        same_dow_mean_4w=dow_mean,
                    )
                )

            tight_shelf = (
                round(rng.uniform(5.0, 120.0), 2) if case_idx % 3 != 0 else None
            )
            mov_map = (
                {"TO_GO": rng.randint(50000, 300000), "FACTORY": 0}
                if case_idx % 4 == 0
                else {}
            )
            ml_ok = (case_idx % 10 != 0)
            feats = [
                FeatureRow(
                    date=dt.date(2026, 11, 20),
                    sku_id=it.sku_id,
                    cold_start_mode=False,
                    availability_known=True,
                    features={},
                    categorical={"workshop_id": it.workshop_id},
                    same_dow_mean_4w=it.same_dow_mean_4w,
                    same_dow_std_4w=max(1.0, it.same_dow_mean_4w * 0.3),
                    same_dow_max_4w=it.same_dow_mean_4w * 1.4,
                )
                for it in items
            ]

            res = solver.solve_with_fallback(
                items,
                shelf_capacity_vol=tight_shelf,
                mov_kopecks_by_workshop=mov_map,
                ml_available=ml_ok,
                baseline_features=feats,
            )
            self.assertIn(
                res.status,
                {
                    "OPTIMAL_MILP",
                    "RELAXED_MILP",
                    "QUANTILE_ROUND",
                    "BASELINE_FALLBACK",
                },
            )
            for it in items:
                qty = res.quantities_by_sku[it.sku_id]
                self.assertEqual(qty % it.pack_size, 0)
                self.assertLessEqual(qty, it.guardrail_max_qty)
                if res.status == "OPTIMAL_MILP":
                    self.assertGreaterEqual(qty, it.display_min_qty)

            if res.status == "OPTIMAL_MILP" and tight_shelf is not None:
                self.assertLessEqual(res.shelf_allocated_vol, tight_shelf + 1e-6)

    def test_three_variant_planner_has_monotonic_totals_and_no_winner_override(
        self,
    ) -> None:
        branch = BranchProfile(
            branch_id="tukhachevskogo-31",
            city_id="vladivostok",
            timezone="Asia/Vladivostok",
            store_format="market_hub",
            opens_at="10:00",
            markdown_at="21:00",
            closes_at="22:00",
            shelf_capacity_vol=None,
            markdown_policy_mode=MarkdownPolicyMode.EFFECTIVE_MARKDOWN_PENALTY,
            alpha_md=0.35,
            workshops={
                "TO_GO": WorkshopConstraint("TO_GO", 1, "14:00"),
                "FACTORY": WorkshopConstraint("FACTORY", 1, "14:00"),
            },
            popular_sku_names=frozenset({"Калифорния Классик"}),
        )
        skus = [
            SkuEconomics(
                sku_id="SKU_051",
                workshop_id="TO_GO",
                subcat="Роллы",
                name="Калифорния Классик",
                price_tier="mid_450_900",
                sku_thermal_profile="cold_fresh",
                evening_discount_50=True,
                price_kopecks=49836,
                cost_kopecks=9916,
                cost_is_estimated=False,
                launch_date=dt.date(2024, 1, 1),
                popular=True,
            )
        ]
        feats = [
            FeatureRow(
                date=dt.date(2026, 12, 1),
                sku_id="SKU_051",
                cold_start_mode=False,
                availability_known=True,
                features={},
                categorical={"workshop_id": "TO_GO"},
                same_dow_mean_4w=9.0,
                same_dow_std_4w=2.0,
                same_dow_max_4w=12.0,
            )
        ]
        q_demands = [[4.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 14.0, 16.0]]
        plan = ThreeVariantPlanner().build_three_variants(
            branch=branch,
            skus=skus,
            feature_rows=feats,
            quantile_demands=q_demands,
        )
        self.assertFalse(hasattr(plan, "recommended_variant"))
        self.assertEqual(set(plan.variants.keys()), {"lean", "balance", "stock"})
        q_lean = plan.variants["lean"].quantities_by_sku["SKU_051"]
        q_bal = plan.variants["balance"].quantities_by_sku["SKU_051"]
        q_stk = plan.variants["stock"].quantities_by_sku["SKU_051"]
        self.assertLessEqual(q_lean, q_bal)
        self.assertLessEqual(q_bal, q_stk)

    def test_post_mvp_shelf_reservation_subtracts_lt2(self) -> None:
        mgr = ShelfReservationManager()
        free = mgr.compute_free_capacity(
            100.0,
            [
                ShelfReservation(
                    "tukhachevskogo-31", dt.date(2026, 12, 1), "FACTORY", 2, 35.0, "r1"
                )
            ],
            branch_id="tukhachevskogo-31",
            delivery_date=dt.date(2026, 12, 1),
        )
        self.assertAlmostEqual(free or 0.0, 65.0, places=4)
