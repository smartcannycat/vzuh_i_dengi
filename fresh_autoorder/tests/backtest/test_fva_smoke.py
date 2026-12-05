"""Smoke test for FVA Ladder & rolling 30d CQR backtest helpers."""

from __future__ import annotations

import datetime as dt
import unittest

import numpy as np
from app.domain.entities import DQReport
from app.ml.backtest_fva import (
    _optimal_discrete_newsvendor_order,
    _rolling_cqr_predict_test,
)
from app.ml.features import LeakageSafeFeatureStore
from app.ml.profile_wh import OrderStatProfileEstimator
from app.ml.quantile_gbdt import DEFAULT_QUANTILES_10, QuantileGridModel
from app.ml.target import TargetBuilder

from tests.unit.test_target_and_profile_wh import _build_synthetic_panel


class FvaBacktestSmokeTests(unittest.TestCase):
    def test_rolling_30d_cqr_and_discrete_nv_argmin(self) -> None:
        q = np.array([2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 11.0, 14.0])
        order = _optimal_discrete_newsvendor_order(q, 39920, 3471, guardrail_max=20)
        self.assertGreaterEqual(order, 9)
        self.assertLessEqual(order, 14)

        ds = _build_synthetic_panel(110)
        train_end = dt.date(2025, 1, 25)
        est = OrderStatProfileEstimator(min_subcat_samples=5, min_workshop_samples=5)
        est.fit(ds, train_end_date=train_end)
        dq = DQReport((), frozenset(), frozenset(), False, False)
        targets = TargetBuilder().build(ds, dq, est)
        feats = LeakageSafeFeatureStore().build_matrix(ds, targets)
        tmap = {(t.date, t.sku_id): t for t in targets}

        model = QuantileGridModel(
            quantiles=DEFAULT_QUANTILES_10,
            backend="numpy_gbdt",
            body_params={"n_estimators": 8, "min_child_samples": 3},
            tail_params={"n_estimators": 8, "min_child_samples": 3},
        )
        model.fit([f for f in feats if f.date <= train_end], targets)
        out_log, last_cqr = _rolling_cqr_predict_test(
            model,
            feats,
            tmap,
            train_end=train_end,
            test_start=dt.date(2025, 4, 1),
            window_days=35,
            min_stratum_samples=5,
            stratify_by="workshop_id",
        )
        self.assertEqual(out_log.shape[1], 10)
        self.assertIsNotNone(last_cqr.state)
