"""Critical Data Leakage tests for Feature Store, W(h), and ground_truth."""

from __future__ import annotations

import datetime as dt
import unittest
from dataclasses import replace
from pathlib import Path

from app.domain.entities import DQReport
from app.ml.features import (
    LeakageSafeFeatureStore,
    compute_orthodox_easter,
    is_maslenitsa,
)
from app.ml.profile_wh import OrderStatProfileEstimator
from app.ml.target import TargetBuilder

from tests.unit.test_target_and_profile_wh import _build_synthetic_panel

SERVICE_ROOT = Path(__file__).resolve().parents[2]


class FeatureLeakageTests(unittest.TestCase):
    def test_changing_t_and_t_minus_1_never_alters_features_at_t(self) -> None:
        ds = _build_synthetic_panel(45)
        est = OrderStatProfileEstimator(min_subcat_samples=5, min_workshop_samples=5)
        est.fit(ds, train_end_date=dt.date(2025, 2, 15))
        dq = DQReport((), frozenset(), frozenset(), False, False)
        targets = TargetBuilder().build(ds, dq, est)

        target_day = dt.date(2025, 2, 20)
        fs = LeakageSafeFeatureStore()
        base_rows = fs.build_matrix(ds, targets, target_dates={target_day})
        self.assertEqual(len(base_rows), 1)
        base_feat = base_rows[0].features

        # Mutate sales at t (2025-02-20) and t-1 (2025-02-19) AND forecast temp at t-1.
        mutated_facts = []
        for f in ds.facts:
            if f.date in {target_day, target_day - dt.timedelta(days=1)}:
                mutated_facts.append(
                    replace(f, qty_full_price=999, qty_sold_daytime=999)
                )
            else:
                mutated_facts.append(f)
        mutated_cal = dict(ds.calendar)
        t_minus_1 = target_day - dt.timedelta(days=1)
        mutated_cal[t_minus_1] = replace(
            mutated_cal[t_minus_1], forecast_apparent_temp_max=42.0
        )
        mutated_ds = replace(ds, facts=tuple(mutated_facts), calendar=mutated_cal)
        mutated_targets = TargetBuilder().build(mutated_ds, dq, est)
        mutated_rows = fs.build_matrix(
            mutated_ds, mutated_targets, target_dates={target_day}
        )
        self.assertEqual(base_feat, mutated_rows[0].features)

    def test_maslenitsa_dates_and_cold_start_proxy(self) -> None:
        self.assertEqual(compute_orthodox_easter(2024), dt.date(2024, 5, 5))
        self.assertEqual(compute_orthodox_easter(2025), dt.date(2025, 4, 20))
        self.assertEqual(compute_orthodox_easter(2026), dt.date(2026, 4, 12))
        self.assertTrue(is_maslenitsa(dt.date(2026, 2, 16)))
        self.assertTrue(is_maslenitsa(dt.date(2026, 2, 22)))
        self.assertFalse(is_maslenitsa(dt.date(2026, 2, 23)))

        ds = _build_synthetic_panel(10)
        # New SKU age < 14d -> cold_start_mode=True, availability_known=False.
        new_facts = tuple(replace(f, sku_age_days=3) for f in ds.facts)
        new_ds = replace(ds, facts=new_facts)
        est = OrderStatProfileEstimator(min_subcat_samples=3, min_workshop_samples=3)
        est.fit(new_ds, train_end_date=dt.date(2025, 1, 19))
        dq = DQReport((), frozenset(), frozenset(), False, False)
        targets = TargetBuilder().build(new_ds, dq, est)
        rows = LeakageSafeFeatureStore().build_matrix(new_ds, targets)
        self.assertTrue(all(r.cold_start_mode for r in rows))
        self.assertTrue(all(not r.availability_known for r in rows))

    def test_ml_and_api_modules_never_reference_ground_truth_latent(self) -> None:
        forbidden_paths = [
            SERVICE_ROOT / "app" / "ml" / "features.py",
            SERVICE_ROOT / "app" / "ml" / "target.py",
            SERVICE_ROOT / "app" / "ml" / "profile_wh.py",
            SERVICE_ROOT / "app" / "ml" / "quantile_gbdt.py",
            SERVICE_ROOT / "app" / "ml" / "cqr.py",
            SERVICE_ROOT / "app" / "ml" / "scenarios.py",
            SERVICE_ROOT / "app" / "api" / "v1" / "router.py",
        ]
        for path in forbidden_paths:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("ground_truth_latent", text, msg=str(path))
