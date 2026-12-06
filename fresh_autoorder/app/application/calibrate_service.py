"""Use case for refreshing rolling 30-day CQR calibration shifts."""

from __future__ import annotations

import asyncio
import copy
import datetime as dt
from typing import Any

import numpy as np

from app.domain.entities import CanonicalDataset, DQReport
from app.domain.ports import StateRepositoryPort
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle
from app.ml.cqr import resolve_cqr_stratum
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
        state_repo: StateRepositoryPort | None = None,
        cqr_window_days: int = 30,
    ) -> None:
        self.target_builder = target_builder
        self.feature_store = feature_store
        self.artifact_store = artifact_store
        self.state_repo = state_repo
        self.cqr_window_days = cqr_window_days

    def _refresh_cpu(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        bundle: TrainedArtifactBundle,
        *,
        cal_end_date: dt.date,
        window_days: int | None,
        stratify_by: str,
    ) -> list[dict[str, Any]]:
        win = window_days or self.cqr_window_days
        cal_start = max(
            bundle.train_end + dt.timedelta(days=1),
            cal_end_date - dt.timedelta(days=win - 1),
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
        cqr_rows: list[dict[str, Any]] = []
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
            strata = [resolve_cqr_stratum(f, stratify_by) for f in cal_feats]
            state = bundle.cqr.fit(pred_cal, y_cal, sample_weights=w_cal, strata=strata)
            shifted = bundle.cqr.apply_log_shifts(pred_cal, strata=strata)
            covs = empirical_coverage(y_cal, shifted)
            bundle.metrics["cal_samples"] = len(cal_feats)
            bundle.metrics["mean_pinball_loss"] = round(
                mean_pinball_loss(y_cal, shifted, bundle.model.quantiles, w_cal), 5
            )
            bundle.metrics["empirical_coverage"] = [round(c, 4) for c in covs]

            strata_arr = np.asarray(strata)
            stratum_covs: dict[str, tuple[int, list[float]]] = {}
            for skey in state.stratum_shifts:
                mask = strata_arr == skey
                stratum_covs[skey] = (
                    int(np.sum(mask)),
                    empirical_coverage(y_cal[mask], shifted[mask]),
                )
            for idx, tau in enumerate(state.quantiles):
                cqr_rows.append(
                    {
                        "stratum_key": "GLOBAL",
                        "quantile_tau": tau,
                        "delta_cqr_log": state.global_shifts[idx],
                        "n_cal_samples": state.n_samples,
                        "empirical_coverage": covs[idx],
                    }
                )
                for skey, s_shifts in state.stratum_shifts.items():
                    n_s, s_cov = stratum_covs[skey]
                    cqr_rows.append(
                        {
                            "stratum_key": skey,
                            "quantile_tau": tau,
                            "delta_cqr_log": s_shifts[idx],
                            "n_cal_samples": n_s,
                            "empirical_coverage": s_cov[idx],
                        }
                    )

        bundle.cal_date = cal_end_date
        self.artifact_store.save_bundle(bundle)
        return cqr_rows

    async def refresh_calibration(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        bundle: TrainedArtifactBundle,
        *,
        cal_end_date: dt.date,
        window_days: int | None = None,
        stratify_by: str = "workshop_id",
    ) -> TrainedArtifactBundle:
        """Recalibrate CQR on valid days strictly after bundle.train_end."""
        working = copy.deepcopy(bundle)
        cqr_rows = await asyncio.to_thread(
            self._refresh_cpu,
            dataset,
            dq_report,
            working,
            cal_end_date=cal_end_date,
            window_days=window_days,
            stratify_by=stratify_by,
        )
        if cqr_rows and self.state_repo is not None:
            await self.state_repo.save_cqr_state(
                cal_date=cal_end_date,
                model_version=working.model_version,
                rows=cqr_rows,
            )
        return working
