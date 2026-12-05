"""Unit tests for all 6 Data Quality Gates (DQ-01 .. DQ-06)."""

from __future__ import annotations

import datetime as dt
import unittest
from dataclasses import replace

from app.core.errors import LeakageAttemptError
from app.domain.entities import (
    BranchProfile,
    CalendarRecord,
    CanonicalDataset,
    DailyFactRecord,
    MarkdownPolicyMode,
    SkuEconomics,
    WorkshopConstraint,
)
from app.dq.gates import DataQualityGateEngine


def _make_dataset(
    *,
    shelf_capacity_vol: float | None = 20.0,
    display_min_qty: int = 2,
    pack_size: int = 1,
    qty_full_price: int = 0,
    qty_promo: int = 7,
    qty_markdown_50: int = 2,
    qty_writeoff: int = 1,
    qty_received: int = 10,
    cost_kopecks: int = 10000,
    forecast_issued_date: dt.date = dt.date(2026, 11, 14),
    writeoff_reason_code: str = "EXPIRED",
    store_open: bool = True,
    op_override: str = "none",
    promo_type: str = "price_cut_sku",
    promo_discount_pct: float = 0.20,
) -> CanonicalDataset:
    day = dt.date(2026, 11, 15)
    branch = BranchProfile(
        branch_id="tukhachevskogo-31",
        city_id="vladivostok",
        timezone="Asia/Vladivostok",
        store_format="market_hub",
        opens_at="10:00",
        markdown_at="21:00",
        closes_at="22:00",
        shelf_capacity_vol=shelf_capacity_vol,
        markdown_policy_mode=MarkdownPolicyMode.EFFECTIVE_MARKDOWN_PENALTY,
        alpha_md=0.35,
        workshops={
            "TO_GO": WorkshopConstraint(
                workshop_id="TO_GO",
                lead_time_days=1,
                cut_off_time="14:00",
                pack_size=pack_size,
            )
        },
        popular_sku_names=frozenset({"Ролл"}),
    )
    sku = SkuEconomics(
        sku_id="SKU_001",
        workshop_id="TO_GO",
        subcat="Роллы",
        name="Ролл",
        price_tier="mid_450_900",
        sku_thermal_profile="cold_fresh",
        evening_discount_50=True,
        price_kopecks=40000,
        cost_kopecks=cost_kopecks,
        cost_is_estimated=False,
        launch_date=dt.date(2024, 1, 1),
        popular=True,
        unit_volume=1.0,
        display_min_qty=display_min_qty,
    )
    cal = CalendarRecord(
        date=day,
        dow=6,
        is_weekend=True,
        is_working_day_transfer=False,
        holiday_tier="none",
        holiday_phase="none",
        op_override=op_override,
        income_window="mid_lull",
        payout_intensity_index=0.2,
        is_shifted_payday_friday=False,
        days_since_major_payout=5,
        forecast_apparent_temp_max=4.0,
        forecast_precip_bucket="dry",
        forecast_wind_gust_alert=False,
        forecast_ice_snow_flag=False,
        forecast_issued_date=forecast_issued_date,
    )
    fact = DailyFactRecord(
        date=day,
        sku_id="SKU_001",
        branch_id="tukhachevskogo-31",
        store_open=store_open,
        op_override=op_override,
        sku_age_days=100,
        novelty_phase="mature_22d+",
        new_competitors_in_subcat=0,
        promo_type=promo_type,
        promo_discount_pct=promo_discount_pct,
        promo_cooldown=False,
        cannibalization_group_promo=False,
        smm_event_type="none",
        qty_ordered=qty_received,
        qty_received=qty_received,
        discrepancy=0,
        delivery_delay_min=0,
        qty_full_price=qty_full_price,
        qty_promo=qty_promo,
        qty_sold_daytime=qty_full_price + qty_promo,
        qty_markdown_50=qty_markdown_50,
        revenue_kopecks=250000,
        loyalty_discount_kopecks=0,
        discount_kopecks=50000,
        qty_writeoff=qty_writeoff,
        cost_writeoff_kopecks=10000,
        is_stockout=False,
        last_sale_hour=20.1,
        writeoff_reason_code=writeoff_reason_code,
    )
    return CanonicalDataset(
        branch=branch,
        skus={"SKU_001": sku},
        calendar={day: cal},
        facts=(fact,),
        source_name="test",
        data_version="v1",
    )


class DQGatesTests(unittest.TestCase):
    def test_clean_promo_and_basket_gift_batches_pass_all_six_gates(self) -> None:
        ds_promo = _make_dataset(
            qty_full_price=0, qty_promo=7, qty_markdown_50=2, qty_writeoff=1
        )
        report = DataQualityGateEngine().validate(ds_promo)
        self.assertTrue(report.all_passed)
        self.assertFalse(report.block_training)
        self.assertFalse(report.requires_relaxed_milp)
        self.assertEqual(len(report.invalid_target_keys), 0)

        ds_gift = _make_dataset(
            qty_full_price=7,
            qty_promo=0,
            promo_type="basket_threshold_gift",
            promo_discount_pct=0.0,
        )
        self.assertTrue(DataQualityGateEngine().validate(ds_gift).all_passed)

    def test_dq01_isolates_imbalanced_row_and_blocks_if_over_threshold(self) -> None:
        ds = _make_dataset(
            qty_promo=4, qty_markdown_50=2, qty_writeoff=1, qty_received=10
        )
        report = DataQualityGateEngine().validate(ds)
        self.assertFalse(report.gates[0].passed)
        self.assertTrue(report.block_training)
        self.assertIn((dt.date(2026, 11, 15), "SKU_001"), report.invalid_target_keys)
        self.assertEqual(
            report.gates[0].details.get("sample_keys"), ["2026-11-15:SKU_001"]
        )

    def test_dq01_isolates_single_row_without_blocking_under_10_pct(self) -> None:
        base_ds = _make_dataset(
            qty_full_price=5, qty_promo=2, qty_markdown_50=2, qty_writeoff=1
        )
        valid_facts = [
            replace(base_ds.facts[0], sku_id=f"SKU_{idx:03d}") for idx in range(1, 11)
        ]
        bad_fact = replace(
            base_ds.facts[0],
            sku_id="SKU_011",
            qty_full_price=1,
            qty_sold_daytime=3,
        )
        skus = {
            f.sku_id: replace(base_ds.skus["SKU_001"], sku_id=f.sku_id)
            for f in valid_facts
        }
        skus["SKU_011"] = replace(base_ds.skus["SKU_001"], sku_id="SKU_011")
        ds = replace(base_ds, skus=skus, facts=tuple([*valid_facts, bad_fact]))
        report = DataQualityGateEngine().validate(ds)
        self.assertFalse(report.gates[0].passed)
        self.assertFalse(report.block_training)
        self.assertEqual(
            report.invalid_target_keys,
            frozenset({(dt.date(2026, 11, 15), "SKU_011")}),
        )

    def test_dq02_blocks_invalid_sku_economics(self) -> None:
        ds = _make_dataset(cost_kopecks=50000)  # c > p
        report = DataQualityGateEngine().validate(ds)
        self.assertFalse(report.gates[1].passed)
        self.assertIn("SKU_001", report.blocked_sku_ids)

    def test_dq03_raises_on_future_forecast_or_forbidden_column(self) -> None:
        ds = _make_dataset(forecast_issued_date=dt.date(2026, 11, 15))
        with self.assertRaises(LeakageAttemptError):
            DataQualityGateEngine().validate(ds)

        clean_ds = _make_dataset()
        with self.assertRaises(LeakageAttemptError):
            DataQualityGateEngine().validate(
                clean_ds, extra_columns=["actual_precip_sum"]
            )

    def test_dq04_flags_non_expired_writeoff_reason(self) -> None:
        ds = _make_dataset(writeoff_reason_code="11 TO GO брак кухни")
        report = DataQualityGateEngine().validate(ds)
        self.assertFalse(report.gates[3].passed)
        self.assertIn((dt.date(2026, 11, 15), "SKU_001"), report.invalid_target_keys)

    def test_dq05_flags_tight_shelf_and_invalid_pack_size(self) -> None:
        ds = _make_dataset(shelf_capacity_vol=3.0, display_min_qty=3, pack_size=2)
        report = DataQualityGateEngine().validate(ds)
        self.assertFalse(report.gates[4].passed)
        self.assertTrue(report.requires_relaxed_milp)

        zero_pack_ds = _make_dataset(pack_size=0)
        zero_report = DataQualityGateEngine().validate(zero_pack_ds)
        self.assertFalse(zero_report.gates[4].passed)
        self.assertTrue(zero_report.requires_relaxed_milp)

    def test_dq06_detects_nonzero_sales_on_closed_day(self) -> None:
        ds = _make_dataset(store_open=False, op_override="store_closed")
        report = DataQualityGateEngine().validate(ds)
        self.assertFalse(report.gates[5].passed)

        closed_zero = replace(
            ds.facts[0],
            qty_ordered=0,
            qty_received=0,
            qty_full_price=0,
            qty_promo=0,
            qty_sold_daytime=0,
            qty_markdown_50=0,
            qty_writeoff=0,
        )
        ok_ds = replace(ds, facts=(closed_zero,))
        self.assertTrue(DataQualityGateEngine().validate(ok_ds).all_passed)

    def test_dq06_detects_negative_quantities_and_calendar_gap(self) -> None:
        ds_neg = _make_dataset(qty_writeoff=-1)
        rep_neg = DataQualityGateEngine().validate(ds_neg)
        self.assertFalse(rep_neg.gates[5].passed)
        self.assertIn((dt.date(2026, 11, 15), "SKU_001"), rep_neg.invalid_target_keys)

        cal_gap = replace(ds_neg, calendar={})
        rep_gap = DataQualityGateEngine().validate(cal_gap)
        self.assertFalse(rep_gap.gates[5].passed)
        self.assertGreaterEqual(rep_gap.gates[5].failed_rows_cnt, 1)
