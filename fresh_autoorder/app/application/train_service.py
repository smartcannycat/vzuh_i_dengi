"""Use case for training W(h), Quantile Grid GBDT, CQR, and Champion promotion."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

import numpy as np

from app.core.errors import DataQualityBlockedError
from app.domain.entities import CanonicalDataset, DQReport
from app.infrastructure.db.repositories import InMemoryStateRepository
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle
from app.ml.cqr import CQRCalibrator
from app.ml.evaluation import empirical_coverage, mean_pinball_loss
from app.ml.features import LeakageSafeFeatureStore
from app.ml.profile_wh import OrderStatProfileEstimator
from app.ml.quantile_gbdt import DEFAULT_QUANTILES_10, QuantileGridModel
from app.ml.target import TargetBuilder


class TrainingService:
    """Orchestrates W(h) fitting, GBDT training, CQR calibration, and registry."""

    def __init__(
        self,
        *,
        target_builder: TargetBuilder,
        feature_store: LeakageSafeFeatureStore,
        artifact_store: LocalArtifactStore,
        state_repo: InMemoryStateRepository,
    ) -> None:
        self.target_builder = target_builder
        self.feature_store = feature_store
        self.artifact_store = artifact_store
        self.state_repo = state_repo

    async def train_and_register(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        *,
        train_end_date: dt.date,
        cal_end_date: dt.date,
        model_version: str | None = None,
        quantiles: Sequence[float] = DEFAULT_QUANTILES_10,
        backend: str = "auto",
        stratify_cqr_by: str = "workshop_id",
    ) -> TrainedArtifactBundle:
        """Fit W(h), train Quantile Grid GBDT, fit CQR on calibration window."""
        if dq_report.block_training:
            raise DataQualityBlockedError(
                "Training blocked by DQ-01 material balance failure"
            )

        profile = OrderStatProfileEstimator()
        profile.fit(dataset, train_end_date=train_end_date)

        targets = self.target_builder.build(dataset, dq_report, profile)
        features = self.feature_store.build_matrix(dataset, targets)
        target_map = {(t.date, t.sku_id): t for t in targets}

        train_feats = [f for f in features if f.date <= train_end_date]
        cal_feats = [
            f
            for f in features
            if train_end_date < f.date <= cal_end_date
            and (f.date, f.sku_id) in target_map
            and target_map[(f.date, f.sku_id)].is_valid_target
        ]

        model = QuantileGridModel(quantiles=quantiles, backend=backend)
        model.fit(train_feats, targets)

        cqr = CQRCalibrator(quantiles=quantiles)
        cal_metrics: dict[str, object] = {}
        if cal_feats:
            pred_cal = model.predict_log_quantiles(cal_feats)
            y_cal = np.asarray(
                [target_map[(f.date, f.sku_id)].log_target for f in cal_feats],
                dtype=np.float64,
            )
            w_cal = np.asarray(
                [target_map[(f.date, f.sku_id)].sample_weight for f in cal_feats],
                dtype=np.float64,
            )
            strata = [
                f.categorical.get(stratify_cqr_by, "global") for f in cal_feats
            ]
            cqr.fit(pred_cal, y_cal, sample_weights=w_cal, strata=strata)
            cal_shifted = cqr.apply_log_shifts(pred_cal, strata=strata)
            cal_metrics = {
                "cal_samples": len(cal_feats),
                "mean_pinball_loss": round(
                    mean_pinball_loss(y_cal, cal_shifted, quantiles, w_cal), 5
                ),
                "empirical_coverage": [
                    round(c, 4) for c in empirical_coverage(y_cal, cal_shifted)
                ],
            }

        train_dates = [f.date for f in train_feats]
        train_start = min(train_dates, default=train_end_date)
        ver = model_version or f"qgrid-{model.backend}-{cal_end_date.isoformat()}"
        bundle = TrainedArtifactBundle(
            model_version=ver,
            cal_date=cal_end_date,
            train_start=train_start,
            train_end=train_end_date,
            model=model,
            cqr=cqr,
            profile_estimator=profile,
            metrics=cal_metrics,
        )
        uri = str(self.artifact_store.save_bundle(bundle))
        await self.state_repo.register_model(
            model_version=ver,
            backend=model.backend,
            status="CHAMPION",
            train_start=train_start,
            train_end=train_end_date,
            backtest_nv_loss_rub="0.00",
            fva_vs_baseline_rub="0.00",
            artifact_uri=uri,
        )
        await self.state_repo.save_monitoring_metrics(cal_metrics)
        return bundle
