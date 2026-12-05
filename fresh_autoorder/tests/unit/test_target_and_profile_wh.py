"""Unit tests for OrderStat & Hourly W(h) estimators and TargetBuilder."""

from __future__ import annotations

import datetime as dt
import math
import unittest

from app.domain.entities import (
    BranchProfile,
    CalendarRecord,
    CanonicalDataset,
    DailyFactRecord,
    DQGateResult,
    DQReport,
    MarkdownPolicyMode,
    SkuEconomics,
    WorkshopConstraint,
)
from app.ml.profile_wh import (
    HourlyReceiptsProfileEstimator,
    OrderStatProfileEstimator,
)
from app.ml.target import TargetBuilder


def _build_synthetic_panel(n_days: int = 40) -> CanonicalDataset:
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
            "TO_GO": WorkshopConstraint(
                workshop_id="TO_GO", lead_time_days=1, cut_off_time="14:00"
            )
        },
        popular_sku_names=frozenset({"Калифорния Классик"}),
    )
    sku = SkuEconomics(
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
    start = dt.date(2025, 1, 10)
    calendar: dict[dt.date, CalendarRecord] = {}
    facts: list[DailyFactRecord] = []
    for i in range(n_days):
        day = start + dt.timedelta(days=i)
        calendar[day] = CalendarRecord(
            date=day,
            dow=day.weekday(),
            is_weekend=(day.weekday() >= 5),
            is_working_day_transfer=False,
            holiday_tier="none",
            holiday_phase="none",
            op_override="none",
            income_window="neutral",
            payout_intensity_index=0.3,
            is_shifted_payday_friday=False,
            days_since_major_payout=5,
            forecast_apparent_temp_max=0.0,
            forecast_precip_bucket="dry",
            forecast_wind_gust_alert=False,
            forecast_ice_snow_flag=False,
            forecast_issued_date=day - dt.timedelta(days=1),
        )
        is_so = i == n_days - 2
        is_delayed = i == n_days - 1
        facts.append(
            DailyFactRecord(
                date=day,
                sku_id="SKU_051",
                branch_id="tukhachevskogo-31",
                store_open=True,
                op_override="none",
                sku_age_days=300 + i,
                novelty_phase="mature_22d+",
                new_competitors_in_subcat=0,
                promo_type="price_cut_sku" if i % 5 == 0 else "none",
                promo_discount_pct=0.20 if i % 5 == 0 else 0.0,
                promo_cooldown=False,
                cannibalization_group_promo=False,
                smm_event_type="none",
                qty_ordered=12,
                qty_received=12,
                discrepancy=0,
                delivery_delay_min=135 if is_delayed else 0,
                qty_full_price=0 if i % 5 == 0 else 8,
                qty_promo=8 if i % 5 == 0 else 0,
                qty_sold_daytime=8,
                qty_markdown_50=2 if not is_so else 0,
                revenue_kopecks=350000,
                loyalty_discount_kopecks=0,
                discount_kopecks=20000,
                qty_writeoff=2 if not is_so else 4,
                cost_writeoff_kopecks=20000,
                is_stockout=is_so,
                last_sale_hour=16.0 if is_so else (19.0 + (i % 2) * 0.8),
            )
        )
    return CanonicalDataset(
        branch=branch,
        skus={"SKU_051": sku},
        calendar=calendar,
        facts=tuple(facts),
        source_name="test",
        data_version="v1",
    )


class TargetAndProfileWhTests(unittest.TestCase):
    def test_order_stat_estimator_monotone_and_respects_train_end_date(self) -> None:
        ds = _build_synthetic_panel(40)
        train_end = dt.date(2025, 2, 10)
        est = OrderStatProfileEstimator(min_subcat_samples=5, min_workshop_samples=5)
        est.fit(ds, train_end_date=train_end)

        self.assertEqual(est.share_at("SKU_051", 10.0), 0.0)
        self.assertEqual(est.share_at("SKU_051", 21.0), 1.0)
        shares = [est.share_at("SKU_051", float(h)) for h in range(10, 22)]
        self.assertEqual(shares, sorted(shares))
        weights = est.daytime_hourly_weights("SKU_051")
        self.assertEqual(len(weights), 11)
        self.assertAlmostEqual(sum(weights), 1.0, places=6)

    def test_hourly_receipts_estimator_builds_exact_cdf(self) -> None:
        ds = _build_synthetic_panel(5)
        day0 = dt.date(2025, 1, 10)
        records = [
            (day0, 12, "SKU_051", 2),
            (day0, 18, "SKU_051", 6),
        ]
        est = HourlyReceiptsProfileEstimator(records, min_cell_samples=1)
        est.fit(ds, train_end_date=dt.date(2025, 1, 14))
        self.assertAlmostEqual(est.share_at("SKU_051", 13.0), 0.25, places=4)
        self.assertAlmostEqual(est.share_at("SKU_051", 19.0), 1.0, places=4)

    def test_target_builder_uncensors_stockout_and_filters_late_delivery(self) -> None:
        ds = _build_synthetic_panel(10)
        est = OrderStatProfileEstimator(min_subcat_samples=3, min_workshop_samples=3)
        est.fit(ds, train_end_date=dt.date(2025, 1, 17))
        dq = DQReport(
            gates=(
                DQGateResult("DQ-01", True, "PASS", 0, 0.0, "NONE"),
            ),
            invalid_target_keys=frozenset(),
            blocked_sku_ids=frozenset(),
            requires_relaxed_milp=False,
            block_training=False,
        )
        targets = TargetBuilder(m_cap=2.0).build(ds, dq, est)
        self.assertEqual(len(targets), 10)
        # Day -2 is stockout -> uncensored_demand > 8 and <= 16 (m_cap=2.0).
        so_row = targets[-2]
        self.assertTrue(so_row.is_stockout)
        self.assertGreater(so_row.uncensored_demand, 8.0)
        self.assertLessEqual(so_row.uncensored_demand, 16.0)
        self.assertAlmostEqual(
            so_row.log_target, math.log1p(so_row.uncensored_demand), places=6
        )
        # Day -1 has delivery_delay_min=135 > 120 -> invalid target, weight=0.0.
        delayed_row = targets[-1]
        self.assertFalse(delayed_row.is_valid_target)
        self.assertEqual(delayed_row.sample_weight, 0.0)
