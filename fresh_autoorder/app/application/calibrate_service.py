"""Use case for refreshing rolling 30-day CQR calibration shifts."""

from __future__ import annotations

import datetime as dt

import numpy as np

from app.domain.entities import CanonicalDataset, DQReport
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle
from app.ml.evaluation import empirical_coverage, mean_pinball_loss
from app.ml.features import LeakageSafeFeatureStore
from app.ml.target import TargetBuilder


class CalibrationService:
    """Recomputes CQR logarithmic shifts without retraining GBDT trees."""

    def __init__(
        self,
        *,
        target_builder: TargetBuilder,
        feature_store: LeakageSafeFeatureStore,
        artifact_store: LocalArtifactStore,
    ) -> None:
        self.target_builder = target_builder
        self.feature_store = feature_store
        self.artifact_store = artifact_store

    async def refresh_calibration(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        bundle: TrainedArtifactBundle,
        *,
        cal_end_date: dt.date,
        window_days: int = 30,
        stratify_by: str = "workshop_id",
    ) -> TrainedArtifactBundle:
        """Recalibrate CQR on valid days strictly after bundle.train_end."""
        cal_start = max(
            bundle.train_end + dt.timedelta(days=1),
            cal_end_date - dt.timedelta(days=window_days - 1),
        )
        targets = self.target_builder.build(
            dataset, dq_report, bundle.profile_estimator
        )
        features = self.feature_store.build_matrix(dataset, targets)
        target_map = {(t.date, t.sku_id): t for t in targets}

        cal_feats = [
            f
            for f in features
            if cal_start <= f.date <= cal_end_date
            and (f.date, f.sku_id) in target_map
            and target_map[(f.date, f.sku_id)].is_valid_target
        ]
        if cal_feats:
            pred_cal = bundle.model.predict_log_quantiles(cal_feats)
            y_cal = np.asarray(
                [target_map[(f.date, f.sku_id)].log_target for f in cal_feats],
                dtype=np.float64,
            )
            w_cal = np.asarray(
                [target_map[(f.date, f.sku_id)].sample_weight for f in cal_feats],
                dtype=np.float64,
            )
            strata = [f.categorical.get(stratify_by, "global") for f in cal_feats]
            bundle.cqr.fit(pred_cal, y_cal, sample_weights=w_cal, strata=strata)
            shifted = bundle.cqr.apply_log_shifts(pred_cal, strata=strata)
            bundle.metrics["cal_samples"] = len(cal_feats)
            bundle.metrics["mean_pinball_loss"] = round(
                mean_pinball_loss(y_cal, shifted, bundle.model.quantiles, w_cal), 5
            )
            bundle.metrics["empirical_coverage"] = [
                round(c, 4) for c in empirical_coverage(y_cal, shifted)
            ]

        bundle.cal_date = cal_end_date
        self.artifact_store.save_bundle(bundle)
        return bundle
