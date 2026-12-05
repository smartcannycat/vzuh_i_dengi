"""Unit tests for QuantileGridModel, CQR, SHAP explainer, Champion gate, drift."""

from __future__ import annotations

import datetime as dt
import importlib.util
import math
import unittest

import numpy as np

from app.domain.entities import DQReport
from app.ml.cqr import CQRCalibrator
from app.ml.evaluation import (
    check_champion_vs_challenger,
    detect_drift,
    empirical_coverage,
    evaluate_decisions_kopecks,
    mean_pinball_loss,
)
from app.ml.explain import ForecastExplainer
from app.ml.features import LeakageSafeFeatureStore
from app.ml.profile_wh import OrderStatProfileEstimator
from app.ml.quantile_gbdt import (
    DEFAULT_QUANTILES_10,
    QuantileGridModel,
    _FeatureEncoder,
)
from app.ml.target import TargetBuilder
from tests.unit.test_target_and_profile_wh import _build_synthetic_panel


class GbdtCqrEvaluationTests(unittest.TestCase):
    def test_feature_encoder_categorical_indices_and_filtering(self) -> None:
        ds = _build_synthetic_panel(10)
        est = OrderStatProfileEstimator(min_subcat_samples=5, min_workshop_samples=5)
        est.fit(ds, train_end_date=dt.date(2025, 1, 5))
        dq = DQReport((), frozenset(), frozenset(), False, False)
        targets = TargetBuilder().build(ds, dq, est)
        feats = LeakageSafeFeatureStore().build_matrix(ds, targets)

        allowed = {"dow", "lag_7", "sku_id", "workshop_id"}
        enc = _FeatureEncoder(allowed_features=frozenset(allowed))
        enc.fit(feats)
        self.assertEqual(enc.numeric_cols, ["dow", "lag_7"])
        self.assertEqual(enc.cat_cols, ["sku_id", "workshop_id"])
        self.assertEqual(enc.cat_feature_indices, [2, 3])
        # Known categorical values start at 1 (0 is reserved for unknown).
        self.assertTrue(all(v >= 1 for v in enc.cat_maps["sku_id"].values()))

        mat = enc.transform(feats[:2])
        self.assertEqual(mat.shape, (2, 4))

    def test_gbdt_cqr_shap_and_evaluation_pipeline(self) -> None:
        ds = _build_synthetic_panel(60)
        est = OrderStatProfileEstimator(min_subcat_samples=5, min_workshop_samples=5)
        train_end = dt.date(2025, 2, 15)
        est.fit(ds, train_end_date=train_end)
        dq = DQReport((), frozenset(), frozenset(), False, False)
        targets = TargetBuilder().build(ds, dq, est)
        feats = LeakageSafeFeatureStore().build_matrix(ds, targets)

        train_feats = [f for f in feats if f.date <= train_end]
        cal_feats = [f for f in feats if f.date > train_end]
        tmap = {(t.date, t.sku_id): t for t in targets}

        model = QuantileGridModel(
            quantiles=DEFAULT_QUANTILES_10,
            backend="numpy_gbdt",
            body_params={"n_estimators": 10, "min_child_samples": 3},
            tail_params={"n_estimators": 10, "min_child_samples": 3},
        )
        model.fit(train_feats, targets)
        pred_log = model.predict_log_quantiles(cal_feats)
        self.assertEqual(pred_log.shape, (len(cal_feats), 10))
        for row in pred_log:
            self.assertTrue(np.all(np.diff(row) >= -1e-12))

        valid_cal = [f for f in cal_feats if tmap[(f.date, f.sku_id)].is_valid_target]
        pred_cal = model.predict_log_quantiles(valid_cal)
        y_cal = np.asarray([tmap[(f.date, f.sku_id)].log_target for f in valid_cal])
        w_cal = np.asarray([tmap[(f.date, f.sku_id)].sample_weight for f in valid_cal])
        strata = [f.categorical["workshop_id"] for f in valid_cal]

        cqr = CQRCalibrator(DEFAULT_QUANTILES_10, min_stratum_samples=5)
        cqr.fit(pred_cal, y_cal, sample_weights=w_cal, strata=strata)
        shifted = cqr.apply_log_shifts(pred_cal, strata=strata)
        units = cqr.predict_units(pred_cal, strata=strata)
        self.assertTrue(np.all(units >= 0.0))
        loss = mean_pinball_loss(y_cal, shifted, DEFAULT_QUANTILES_10)
        self.assertGreaterEqual(loss, 0.0)
        self.assertEqual(len(empirical_coverage(y_cal, shifted)), 10)

        drivers = ForecastExplainer().explain_top_k(model, valid_cal[:2], top_k=3)
        self.assertEqual(len(drivers), 2)
        self.assertEqual(len(drivers[0]), 3)
        self.assertTrue(all(d.label for d in drivers[0]))

        demands = {(f.date, f.sku_id): 8 for f in valid_cal}
        orders = {
            (f.date, f.sku_id): int(round(units[i, 8]))
            for i, f in enumerate(valid_cal)
        }
        summary = evaluate_decisions_kopecks(
            ds.skus, ds.calendar, demands, orders, ds.branch
        )
        self.assertGreaterEqual(summary.total_nv_loss_kopecks, 0)
        self.assertIn(".", summary.total_nv_loss_rub)

    def test_lightgbm_native_categoricals_early_stop_and_shap(self) -> None:
        if importlib.util.find_spec("lightgbm") is None:
            self.skipTest("lightgbm not installed in this environment")

        import dataclasses

        base_ds = _build_synthetic_panel(60)
        varied_facts = tuple(
            dataclasses.replace(
                f,
                qty_full_price=0 if idx % 5 == 0 else (14 if idx % 7 >= 5 else 6),
                qty_promo=14 if idx % 5 == 0 else 0,
                qty_sold_daytime=14 if (idx % 5 == 0 or idx % 7 >= 5) else 6,
                qty_ordered=18,
                qty_received=18,
                qty_writeoff=2 if idx % 5 != 0 else 2,
                qty_markdown_50=18 - (14 if (idx % 5 == 0 or idx % 7 >= 5) else 6) - 2,
            )
            for idx, f in enumerate(base_ds.facts)
        )
        ds = dataclasses.replace(base_ds, facts=varied_facts)
        est = OrderStatProfileEstimator(min_subcat_samples=5, min_workshop_samples=5)
        train_end = dt.date(2025, 2, 15)
        est.fit(ds, train_end_date=train_end)
        dq = DQReport((), frozenset(), frozenset(), False, False)
        targets = TargetBuilder().build(ds, dq, est)
        feats = LeakageSafeFeatureStore().build_matrix(ds, targets)

        train_feats = [f for f in feats if f.date <= train_end]
        cal_feats = [f for f in feats if f.date > train_end]

        model = QuantileGridModel(
            quantiles=(0.25, 0.55, 0.85),
            backend="auto",
            body_params={"n_estimators": 30, "min_child_samples": 3},
            tail_params={"n_estimators": 30, "min_child_samples": 3},
            early_stopping_rounds=5,
            min_val_dates=20,
        )
        self.assertEqual(model.backend, "lightgbm")
        model.fit(train_feats, targets)
        self.assertTrue(all(it >= 1 for it in model.best_iterations.values()))
        self.assertEqual(
            len(model.encoder.cat_feature_indices),
            len(model.encoder.cat_cols),
        )
        pred_log = model.predict_log_quantiles(cal_feats)
        self.assertEqual(pred_log.shape, (len(cal_feats), 3))

        drivers = ForecastExplainer().explain_top_k(model, cal_feats[:3], top_k=3)
        self.assertEqual(len(drivers), 3)
        self.assertEqual(len(drivers[0]), 3)
        self.assertTrue(any(abs(d.impact_pct) > 0.0 for d in drivers[0]))

    def test_residual_anchor_generalizes_to_unseen_sku_and_scale(self) -> None:
        import dataclasses

        ds = _build_synthetic_panel(60)
        est = OrderStatProfileEstimator(min_subcat_samples=5, min_workshop_samples=5)
        train_end = dt.date(2025, 2, 15)
        est.fit(ds, train_end_date=train_end)
        dq = DQReport((), frozenset(), frozenset(), False, False)
        targets = TargetBuilder().build(ds, dq, est)
        feats = LeakageSafeFeatureStore().build_matrix(ds, targets)
        train_feats = [f for f in feats if f.date <= train_end]

        model = QuantileGridModel(
            quantiles=(0.15, 0.55, 0.85),
            backend="numpy_gbdt",
            body_params={"n_estimators": 8, "min_child_samples": 3},
            tail_params={"n_estimators": 8, "min_child_samples": 3},
            use_residual_anchor=True,
        )
        model.fit(train_feats, targets)
        self.assertNotIn("sku_id", model.encoder.cat_cols)
        self.assertNotIn("same_dow_log_mean_4w", model.encoder.numeric_cols)

        drivers = ForecastExplainer().explain_top_k(
            model, train_feats[:2], target_quantiles=[0.85, 0.55], top_k=2
        )
        self.assertEqual(len(drivers), 2)
        self.assertEqual(len(drivers[0]), 2)

        probe = feats[-1]
        base_anchor = math.log1p(6.0)
        high_anchor = math.log1p(24.0)
        f_low = dataclasses.replace(
            probe,
            sku_id="SKU_UNSEEN_NEW",
            features={**probe.features, "same_dow_log_mean_4w": base_anchor},
            categorical={**probe.categorical, "sku_id": "SKU_UNSEEN_NEW"},
        )
        f_high = dataclasses.replace(
            f_low,
            features={**probe.features, "same_dow_log_mean_4w": high_anchor},
        )
        units = model.predict_units([f_low, f_high])
        # Unseen SKU with 4x anchor demand scales proportionally instead of 0-collapse.
        self.assertGreater(float(units[1, 1]), float(units[0, 1]) * 2.5)

    def test_champion_gate_and_drift_detection(self) -> None:
        ok, reason = check_champion_vs_challenger(
            champion_nv_loss_kopecks=100000,
            challenger_nv_loss_kopecks=92000,
            baseline_nv_loss_kopecks=110000,
            osa_rate=0.84,
            mean_q_star=0.85,
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "PROMOTED")

        bad, bad_reason = check_champion_vs_challenger(
            champion_nv_loss_kopecks=100000,
            challenger_nv_loss_kopecks=95000,
            baseline_nv_loss_kopecks=110000,
            osa_rate=0.70,
            mean_q_star=0.85,
        )
        self.assertFalse(bad)
        self.assertEqual(bad_reason, "OSA_CALIBRATION_DRIFT")

        rng = np.random.default_rng(42)
        exp_f = rng.normal(0.0, 1.0, size=(200, 3))
        act_f = rng.normal(3.0, 1.0, size=(200, 3))
        drift = detect_drift(
            expected_features=exp_f,
            actual_features=act_f,
            osa_7d=0.75,
            mean_q_star_7d=0.85,
            recent_nv_loss_14d=120000,
            baseline_nv_loss_14d=100000,
        )
        self.assertTrue(drift["DATA_DRIFT"])
        self.assertTrue(drift["CALIBRATION_DRIFT"])
        self.assertTrue(drift["CONCEPT_DRIFT"])
