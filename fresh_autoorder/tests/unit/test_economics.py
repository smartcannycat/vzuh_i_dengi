"""Unit tests for integer-kopeck Newsvendor economics, rounding, and LT_safe."""

from __future__ import annotations

import datetime as dt
import unittest
from pathlib import Path

from app.core.errors import EconomicsValidationError
from app.domain.economics import (
    compute_lt_safe,
    compute_newsvendor_loss_kopecks,
    compute_sku_economics,
    half_price_kopecks_round_up,
    kopecks_to_rub_str,
    rub_to_kopecks,
)
from app.domain.entities import MarkdownPolicyMode, SkuEconomics
from app.infrastructure.adapters.vzuh_synth import load_sku_catalog_csv
from app.infrastructure.config_loader import load_branch_profile

SERVICE_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = (
    SERVICE_ROOT / "data"
    if (SERVICE_ROOT / "data").exists()
    else SERVICE_ROOT.parent / "data"
)


def _sample_sku(*, evening_discount_50: bool = True) -> SkuEconomics:
    return SkuEconomics(
        sku_id="SKU_051",
        workshop_id="TO_GO",
        subcat="Роллы",
        name="Калифорния Классик",
        price_tier="mid_450_900",
        sku_thermal_profile="cold_fresh",
        evening_discount_50=evening_discount_50,
        price_kopecks=49836,
        cost_kopecks=9916,
        cost_is_estimated=False,
        launch_date=dt.date(2024, 1, 1),
        popular=True,
    )


class EconomicsTests(unittest.TestCase):
    def test_effective_markdown_uses_integer_kopecks_for_p2_gt_cost(self) -> None:
        sku = _sample_sku(evening_discount_50=True)
        snap = compute_sku_economics(
            sku,
            mode=MarkdownPolicyMode.EFFECTIVE_MARKDOWN_PENALTY,
            alpha_md=0.35,
        )
        self.assertEqual(snap.cu_kopecks, 39920)
        self.assertEqual(snap.co_kopecks, 3471)
        self.assertEqual(snap.cu_rub, "399.20")
        self.assertEqual(snap.co_rub, "34.71")
        self.assertTrue(snap.discountable)
        self.assertTrue(0.05 <= snap.critical_quantile <= 0.98)

    def test_single_stage_salvage_rejects_negative_overage(self) -> None:
        sku = _sample_sku(evening_discount_50=True)
        with self.assertRaisesRegex(EconomicsValidationError, "non-positive"):
            compute_sku_economics(sku, mode=MarkdownPolicyMode.SINGLE_STAGE_SALVAGE)

    def test_two_stage_clearance_caps_effective_markdown_price(self) -> None:
        sku = _sample_sku(evening_discount_50=True)
        snap = compute_sku_economics(
            sku,
            mode=MarkdownPolicyMode.TWO_STAGE_CLEARANCE,
            cap_ratio=0.65,
        )
        self.assertGreater(snap.co_kopecks, 0)
        # round(9916 * 0.65 * 0.78) = 5027 kopecks
        self.assertEqual(snap.salvage_kopecks, 5027)
        self.assertEqual(snap.co_kopecks, 9916 - 5027)

    def test_non_discountable_or_dec31_disables_markdown_and_uses_full_cost(
        self,
    ) -> None:
        tube = _sample_sku(evening_discount_50=False)
        snap_tube = compute_sku_economics(tube)
        self.assertFalse(snap_tube.discountable)
        self.assertEqual(snap_tube.co_kopecks, tube.cost_kopecks)
        self.assertEqual(snap_tube.salvage_kopecks, 0)

        regular = _sample_sku(evening_discount_50=True)
        snap_dec31 = compute_sku_economics(regular, no_evening_discount_day=True)
        self.assertFalse(snap_dec31.discountable)
        self.assertEqual(snap_dec31.co_kopecks, regular.cost_kopecks)
        self.assertEqual(snap_dec31.markdown_price_kopecks, snap_dec31.price_kopecks)

    def test_half_kopeck_round_up_rule_on_all_25_odd_catalog_skus(self) -> None:
        self.assertEqual(half_price_kopecks_round_up(51429), 25715)
        self.assertEqual(kopecks_to_rub_str(25715), "257.15")
        branch = load_branch_profile(
            SERVICE_ROOT / "configs" / "branch_tukhachevskogo.yaml"
        )
        skus = load_sku_catalog_csv(DATA_DIR / "sku_catalog_v1.csv", branch)
        odd_discountable = [
            s
            for s in skus.values()
            if s.evening_discount_50 and s.price_kopecks % 2 == 1
        ]
        self.assertEqual(len(odd_discountable), 25)
        for sku in odd_discountable:
            snap = compute_sku_economics(sku)
            self.assertEqual(
                snap.markdown_price_kopecks,
                (snap.price_kopecks + 1) // 2,
            )

    def test_compute_lt_safe_and_newsvendor_loss_kopecks(self) -> None:
        self.assertEqual(compute_lt_safe(1, "14:00", "22:00"), 2)
        self.assertEqual(compute_lt_safe(1, "23:00", "22:00"), 1)
        self.assertEqual(compute_lt_safe(2, "14:00", "22:00"), 3)
        self.assertEqual(compute_newsvendor_loss_kopecks(10, 8, 30000, 5000), 60000)
        self.assertEqual(compute_newsvendor_loss_kopecks(6, 8, 30000, 5000), 10000)
        self.assertEqual(rub_to_kopecks("498.36"), 49836)
