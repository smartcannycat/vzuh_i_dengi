"""Leakage isolation and vzuh-synth adapter integration tests."""

from __future__ import annotations

import csv
import datetime as dt
import tempfile
import unittest
from pathlib import Path

from app.core.errors import LeakageAttemptError
from app.domain.entities import CanonicalDataset
from app.dq.gates import FORBIDDEN_COLUMNS, DataQualityGateEngine
from app.infrastructure.adapters.vzuh_synth import (
    VzuhSynthAdapter,
    load_sku_catalog_csv,
)
from app.infrastructure.config_loader import (
    load_branch_profile,
    load_training_config,
    load_variants_config,
)

SERVICE_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = (
    SERVICE_ROOT / "data"
    if (SERVICE_ROOT / "data").exists()
    else SERVICE_ROOT.parent / "data"
)


def _write_csv(
    path: Path, fieldnames: list[str], rows: list[dict[str, object]]
) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _create_mini_synth_dir(root: Path, *, inject_fact_leak: bool = False) -> None:
    _write_csv(
        root / "dim_sku.csv",
        [
            "sku_id",
            "dept",
            "subcat",
            "name",
            "price_tier",
            "sku_thermal_profile",
            "evening_discount_50",
            "unit_price_rub",
            "unit_cost_rub",
            "cost_is_estimated",
            "launch_date",
        ],
        [
            {
                "sku_id": "SKU_051",
                "dept": "TO_GO",
                "subcat": "Роллы",
                "name": "Калифорния Классик",
                "price_tier": "mid_450_900",
                "sku_thermal_profile": "cold_fresh",
                "evening_discount_50": "True",
                "unit_price_rub": "498.36",
                "unit_cost_rub": "99.16",
                "cost_is_estimated": "False",
                "launch_date": "2024-01-01",
            },
            {
                "sku_id": "SKU_077",
                "dept": "FACTORY",
                "subcat": "Корейские закуски",
                "name": "Кимчи",
                "price_tier": "base_under_450",
                "sku_thermal_profile": "cold_fresh",
                "evening_discount_50": "False",
                "unit_price_rub": "198.92",
                "unit_cost_rub": "65.00",
                "cost_is_estimated": "True",
                "launch_date": "2026-11-10",
            },
        ],
    )
    _write_csv(
        root / "dim_calendar_features.csv",
        [
            "date",
            "dow",
            "is_weekend",
            "is_working_day_transfer",
            "holiday_tier",
            "holiday_phase",
            "op_override",
            "income_window",
            "payout_intensity_index",
            "is_shifted_payday_friday",
            "days_since_major_payout",
            "actual_apparent_temp_max",
            "actual_precip_sum",
            "actual_wind_max",
            "actual_ice_snow_flag",
            "forecast_apparent_temp_max",
            "forecast_temp_delta_7d",
            "forecast_precip_bucket",
            "forecast_wind_gust_alert",
            "forecast_ice_snow_flag",
        ],
        [
            {
                "date": "2026-11-20",
                "dow": "4",
                "is_weekend": "False",
                "is_working_day_transfer": "False",
                "holiday_tier": "none",
                "holiday_phase": "none",
                "op_override": "none",
                "income_window": "advance",
                "payout_intensity_index": "0.65",
                "is_shifted_payday_friday": "False",
                "days_since_major_payout": "0",
                "actual_apparent_temp_max": "-3.5",
                "actual_precip_sum": "12.0",
                "actual_wind_max": "16.0",
                "actual_ice_snow_flag": "True",
                "forecast_apparent_temp_max": "-2.0",
                "forecast_temp_delta_7d": "-1.5",
                "forecast_precip_bucket": "drizzle_light",
                "forecast_wind_gust_alert": "True",
                "forecast_ice_snow_flag": "True",
            }
        ],
    )
    fact_cols = [
        "date",
        "sku_id",
        "sku_age_days",
        "novelty_phase",
        "new_competitors_in_subcat",
        "promo_type",
        "promo_discount_pct",
        "promo_cooldown",
        "cannibalization_group_promo",
        "smm_event_type",
        "qty_ordered",
        "qty_received",
        "discrepancy",
        "delivery_delay_min",
        "qty_full_price",
        "qty_promo",
        "qty_markdown_50",
        "revenue_rub",
        "loyalty_discount_rub",
        "discount_rub",
        "qty_writeoff",
        "cost_writeoff_rub",
        "is_stockout",
        "last_sale_hour",
    ]
    fact_row: dict[str, object] = {
        "date": "2026-11-20",
        "sku_id": "SKU_051",
        "sku_age_days": "1055",
        "novelty_phase": "mature_22d+",
        "new_competitors_in_subcat": "0",
        "promo_type": "price_cut_sku",
        "promo_discount_pct": "0.20",
        "promo_cooldown": "False",
        "cannibalization_group_promo": "False",
        "smm_event_type": "none",
        "qty_ordered": "12",
        "qty_received": "11",
        "discrepancy": "-1",
        "delivery_delay_min": "0",
        "qty_full_price": "0",
        "qty_promo": "9",
        "qty_markdown_50": "1",
        "revenue_rub": "3837.37",
        "loyalty_discount_rub": "0.0",
        "discount_rub": "1146.23",
        "qty_writeoff": "1",
        "cost_writeoff_rub": "99.16",
        "is_stockout": "False",
        "last_sale_hour": "20.4",
    }
    if inject_fact_leak:
        fact_cols.append("true_full_price_demand")
        fact_row["true_full_price_demand"] = "9"
    _write_csv(root / "fact_daily_1c.csv", fact_cols, [fact_row])


class VzuhSynthAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.branch = load_branch_profile(
            SERVICE_ROOT / "configs" / "branch_tukhachevskogo.yaml"
        )

    def test_adapter_strips_actuals_resolves_routes_and_passes_dq(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            _create_mini_synth_dir(tmp_dir, inject_fact_leak=False)
            ds = VzuhSynthAdapter().load(
                tmp_dir,
                self.branch,
                dish_routes={"SKU_077": "DESSERTS"},
                delivery_date=dt.date(2026, 11, 20),
            )

            self.assertEqual(ds.branch.branch_id, "tukhachevskogo-31")
            self.assertEqual(ds.facts[0].qty_sold_daytime, 9)
            self.assertEqual(ds.facts[0].qty_full_price, 0)
            self.assertEqual(ds.facts[0].qty_promo, 9)
            self.assertTrue(ds.skus["SKU_051"].popular)
            self.assertTrue(ds.skus["SKU_051"].availability_known)
            self.assertEqual(ds.skus["SKU_051"].price_kopecks, 49836)
            self.assertFalse(ds.skus["SKU_077"].availability_known)
            self.assertEqual(ds.skus["SKU_077"].workshop_id, "DESSERTS")

            cal = ds.calendar[dt.date(2026, 11, 20)]
            self.assertEqual(cal.forecast_issued_date, dt.date(2026, 11, 19))
            for forbidden in FORBIDDEN_COLUMNS:
                self.assertFalse(hasattr(cal, forbidden))
                self.assertFalse(hasattr(ds.facts[0], forbidden))

            report = DataQualityGateEngine().validate(ds)
            self.assertTrue(report.all_passed)

    def test_adapter_rejects_latent_or_actual_leakage_in_facts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            _create_mini_synth_dir(tmp_dir, inject_fact_leak=True)
            with self.assertRaises(LeakageAttemptError):
                VzuhSynthAdapter().load(tmp_dir, self.branch)

    def test_real_77_sku_catalog_13_subcats_and_passes_all_dq_gates(self) -> None:
        skus = load_sku_catalog_csv(
            DATA_DIR / "sku_catalog_v1.csv", self.branch
        )
        self.assertEqual(len(skus), 77)
        self.assertEqual(skus["SKU_051"].name, "Калифорния Классик")
        self.assertEqual(skus["SKU_019"].name, "Тонкацу с картофельным пюре")
        subcats = {s.subcat for s in skus.values()}
        self.assertEqual(len(subcats), 13)
        to_go = [s for s in skus.values() if s.workshop_id == "TO_GO"]
        factory = [s for s in skus.values() if s.workshop_id == "FACTORY"]
        non_disc = [s for s in skus.values() if not s.evening_discount_50]
        popular = [s for s in skus.values() if s.popular]
        estimated = [s for s in skus.values() if s.cost_is_estimated]
        self.assertEqual(len(to_go), 31)
        self.assertEqual(len(factory), 46)
        self.assertEqual(len(non_disc), 8)
        self.assertEqual(len(popular), 10)
        self.assertEqual(len(estimated), 6)

        ds = CanonicalDataset(
            branch=self.branch,
            skus=skus,
            calendar={},
            facts=(),
            source_name="sku_catalog_v1",
            data_version="v1",
        )
        report = DataQualityGateEngine().validate(ds)
        self.assertTrue(report.all_passed)
        self.assertEqual(len(report.blocked_sku_ids), 0)

    def test_all_three_service_yaml_configs_load_completely(self) -> None:
        cfg_dir = SERVICE_ROOT / "configs"
        variants = load_variants_config(cfg_dir / "scenarios_variants.yaml")
        self.assertEqual(set(variants.keys()), {"lean", "balance", "stock"})

        training = load_training_config(cfg_dir / "training_default.yaml")
        self.assertEqual(len(training["quantiles_milp"]), 10)
        self.assertEqual(len(training["quantiles_scenarios_20"]), 20)
        self.assertIn("body", training["lgbm_presets"])
        self.assertIn("tail", training["lgbm_presets"])
