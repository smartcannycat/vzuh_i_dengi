"""Use case for training W(h), Quantile Grid GBDT, CQR, and Champion gate."""

from __future__ import annotations

import asyncio
import datetime as dt
import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from app.core.errors import DataQualityBlockedError
from app.domain.economics import compute_sku_economics, kopecks_to_rub_str
from app.domain.entities import CanonicalDataset, DQReport
from app.domain.ports import StateRepositoryPort
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle
from app.ml.cqr import CQRCalibrator, resolve_cqr_stratum
from app.ml.evaluation import (
    check_champion_vs_challenger,
    empirical_coverage,
    evaluate_decisions_kopecks,
    mean_pinball_loss,
)
from app.ml.features import FeatureRow, LeakageSafeFeatureStore
from app.ml.profile_wh import OrderStatProfileEstimator
from app.ml.quantile_gbdt import (
    DEFAULT_QUANTILES_20,
    QuantileGridModel,
    SeasonalDowBaseline,
)
from app.ml.target import TargetBuilder


def _pick_nv_orders(
    feats: Sequence[FeatureRow],
    unit_quantiles: np.ndarray,
    dataset: CanonicalDataset,
) -> tuple[dict[tuple[dt.date, str], int], float]:
    orders: dict[tuple[dt.date, str], int] = {}
    q_stars: list[float] = []
    branch = dataset.branch
    for idx, frow in enumerate(feats):
        sku = dataset.skus[frow.sku_id]
        cal = dataset.calendar.get(frow.date)
        no_md = cal is not None and cal.op_override == "no_evening_discount"
        snap = compute_sku_economics(
            sku,
            mode=branch.markdown_policy_mode,
            alpha_md=branch.alpha_md,
            no_evening_discount_day=no_md,
            enforce_quantile_bounds=False,
        )
        q_stars.append(snap.critical_quantile)
        q_arr = np.asarray(unit_quantiles[idx], dtype=np.float64)
        lo = max(0, sku.display_min_qty)
        hi = max(lo, int(math.ceil(float(np.max(q_arr)))))
        if lo == hi:
            orders[(frow.date, frow.sku_id)] = lo
        else:
            cands = np.arange(lo, hi + 1, dtype=np.float64)[:, None]
            losses = snap.cu_kopecks * np.sum(
                np.maximum(q_arr[None, :] - cands, 0.0), axis=1
            ) + snap.co_kopecks * np.sum(
                np.maximum(cands - q_arr[None, :], 0.0), axis=1
            )
            orders[(frow.date, frow.sku_id)] = lo + int(np.argmin(losses))
    mean_q = sum(q_stars) / max(1, len(q_stars))
    return orders, mean_q


class TrainingService:
    """Orchestrates W(h) fitting, GBDT training, CQR, and Challenger gate."""

    def __init__(
        self,
        *,
        target_builder: TargetBuilder,
        feature_store: LeakageSafeFeatureStore,
        artifact_store: LocalArtifactStore,
        state_repo: StateRepositoryPort,
        training_config: dict[str, Any] | None = None,
    ) -> None:
        self.target_builder = target_builder
        self.feature_store = feature_store
        self.artifact_store = artifact_store
        self.state_repo = state_repo
        self.training_config = training_config or {}

    def _train_cpu(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        *,
        train_end_date: dt.date,
        cal_end_date: dt.date,
        model_version: str | None,
        quantiles: Sequence[float] | None,
        backend: str,
        stratify_cqr_by: str | None,
        warmup_days: int,
        champion_version: str | None,
    ) -> tuple[
        TrainedArtifactBundle,
        str,
        str,
        str,
        str,
        list[dict[str, Any]],
        list[dict[str, Any]],
        dict[str, object],
    ]:
        cfg = self.training_config
        active_q = tuple(
            float(q)
            for q in (
                quantiles
                or cfg.get("quantiles_scenarios_20")
                or DEFAULT_QUANTILES_20
            )
        )
        cqr_cfg = cfg.get("cqr", {})
        strat_key = stratify_cqr_by or str(
            cqr_cfg.get("default_stratification", "workshop_id")
        )
        min_strata = max(1, int(cqr_cfg.get("min_stratum_samples", 60)))
        presets = cfg.get("lgbm_presets", {})
        body_params = dict(presets["body"]) if "body" in presets else None
        tail_params = dict(presets["tail"]) if "tail" in presets else None

        profile = OrderStatProfileEstimator()
        profile.fit(dataset, train_end_date=train_end_date)

        targets = self.target_builder.build(dataset, dq_report, profile)
        features = self.feature_store.build_matrix(dataset, targets)
        target_map = {(t.date, t.sku_id): t for t in targets}

        all_dates = sorted({f.date for f in features if f.date <= train_end_date})
        min_train = (
            all_dates[0] + dt.timedelta(days=warmup_days)
            if len(all_dates) > warmup_days + 14
            else (all_dates[0] if all_dates else train_end_date)
        )
        train_feats = [
            f for f in features if min_train <= f.date <= train_end_date
        ]
        cal_feats = [
            f
            for f in features
            if train_end_date < f.date <= cal_end_date
            and (f.date, f.sku_id) in target_map
            and target_map[(f.date, f.sku_id)].is_valid_target
        ]

        model = QuantileGridModel(
            quantiles=active_q,
            backend=backend,
            body_params=body_params if backend != "numpy_gbdt" else None,
            tail_params=tail_params if backend != "numpy_gbdt" else None,
        )
        model.fit(train_feats, targets)

        cqr = CQRCalibrator(quantiles=active_q, min_stratum_samples=min_strata)
        cal_metrics: dict[str, object] = {}
        ml_nv_rub = "0.00"
        fva_rub = "0.00"
        status = "CHAMPION" if champion_version is None else "CHALLENGER"
        gate_reason = "BOOTSTRAP_NO_CAL"
        cqr_db_rows: list[dict[str, Any]] = []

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
            strata = [resolve_cqr_stratum(f, strat_key) for f in cal_feats]
            state = cqr.fit(pred_cal, y_cal, sample_weights=w_cal, strata=strata)
            cal_shifted = cqr.apply_log_shifts(pred_cal, strata=strata)
            cal_units = np.maximum(np.expm1(cal_shifted), 0.0)
            covs = empirical_coverage(y_cal, cal_shifted)

            demands = {
                (f.date, f.sku_id): max(
                    0, int(round(target_map[(f.date, f.sku_id)].uncensored_demand))
                )
                for f in cal_feats
            }
            ml_orders, mean_q = _pick_nv_orders(cal_feats, cal_units, dataset)
            ml_sum = evaluate_decisions_kopecks(
                dataset.skus, dataset.calendar, demands, ml_orders, dataset.branch
            )
            base_q = SeasonalDowBaseline().predict_quantiles(cal_feats, active_q)
            base_orders, _ = _pick_nv_orders(cal_feats, base_q, dataset)
            base_sum = evaluate_decisions_kopecks(
                dataset.skus, dataset.calendar, demands, base_orders, dataset.branch
            )

            ml_loss = ml_sum.total_nv_loss_kopecks
            base_loss = base_sum.total_nv_loss_kopecks
            ml_nv_rub = ml_sum.total_nv_loss_rub
            fva_rub = kopecks_to_rub_str(base_loss - ml_loss)

            if champion_version is None:
                ok, gate_reason = check_champion_vs_challenger(
                    champion_nv_loss_kopecks=base_loss + 1,
                    challenger_nv_loss_kopecks=ml_loss,
                    baseline_nv_loss_kopecks=base_loss,
                    osa_rate=ml_sum.osa_rate,
                    mean_q_star=mean_q,
                )
                if not ok and len(cal_feats) < 100:
                    status, gate_reason = "CHAMPION", "BOOTSTRAP_SMALL_CAL"
                else:
                    status = "CHAMPION" if ok else "CHALLENGER"
            else:
                ok, gate_reason = check_champion_vs_challenger(
                    champion_nv_loss_kopecks=base_loss,
                    challenger_nv_loss_kopecks=ml_loss,
                    baseline_nv_loss_kopecks=base_loss,
                    osa_rate=ml_sum.osa_rate,
                    mean_q_star=mean_q,
                )
                status = "CHAMPION" if ok else "CHALLENGER"

            cal_metrics = {
                "cal_samples": len(cal_feats),
                "mean_pinball_loss": round(
                    mean_pinball_loss(y_cal, cal_shifted, active_q, w_cal), 5
                ),
                "cal_nv_loss_rub": ml_nv_rub,
                "cal_baseline_nv_loss_rub": base_sum.total_nv_loss_rub,
                "cal_fva_vs_baseline_rub": fva_rub,
                "cal_osa_rate": ml_sum.osa_rate,
                "cal_mean_q_star": round(mean_q, 4),
                "gate_reason": gate_reason,
                "empirical_coverage": [round(c, 4) for c in covs],
            }
            strata_arr = np.asarray(strata)
            stratum_covs: dict[str, tuple[int, list[float]]] = {}
            for skey in state.stratum_shifts:
                mask = strata_arr == skey
                stratum_covs[skey] = (
                    int(np.sum(mask)),
                    empirical_coverage(y_cal[mask], cal_shifted[mask]),
                )
            for idx, tau in enumerate(state.quantiles):
                cqr_db_rows.append(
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
                    cqr_db_rows.append(
                        {
                            "stratum_key": skey,
                            "quantile_tau": tau,
                            "delta_cqr_log": s_shifts[idx],
                            "n_cal_samples": n_s,
                            "empirical_coverage": s_cov[idx],
                        }
                    )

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
        wh_rows = profile.export_db_rows(
            profile_version=ver,
            estimator_type="order_stat",
            window_start=train_start,
            window_end=train_end_date,
        )
        return (
            bundle,
            uri,
            status,
            ml_nv_rub,
            fva_rub,
            wh_rows,
            cqr_db_rows,
            cal_metrics,
        )

    async def train_and_register(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        *,
        train_end_date: dt.date,
        cal_end_date: dt.date,
        model_version: str | None = None,
        quantiles: Sequence[float] | None = None,
        backend: str = "auto",
        stratify_cqr_by: str | None = None,
        warmup_days: int = 31,
    ) -> TrainedArtifactBundle:
        """Fit W(h), train Quantile Grid GBDT, calibrate CQR, check gate."""
        if dq_report.block_training:
            raise DataQualityBlockedError(
                "Training blocked by DQ-01/DQ-06 integrity failure"
            )

        (
            bundle,
            uri,
            status,
            ml_nv_rub,
            fva_rub,
            wh_rows,
            cqr_db_rows,
            cal_metrics,
        ) = await asyncio.to_thread(
            self._train_cpu,
            dataset,
            dq_report,
            train_end_date=train_end_date,
            cal_end_date=cal_end_date,
            model_version=model_version,
            quantiles=quantiles,
            backend=backend,
            stratify_cqr_by=stratify_cqr_by,
            warmup_days=warmup_days,
            champion_version=self.state_repo.champion_version,
        )
        await self.state_repo.save_profile_wh(wh_rows)
        if cqr_db_rows:
            await self.state_repo.save_cqr_state(
                cal_date=cal_end_date,
                model_version=bundle.model_version,
                rows=cqr_db_rows,
            )
        await self.state_repo.register_model(
            model_version=bundle.model_version,
            backend=bundle.model.backend,
            status=status,
            train_start=bundle.train_start,
            train_end=train_end_date,
            backtest_nv_loss_rub=ml_nv_rub,
            fva_vs_baseline_rub=fva_rub,
            artifact_uri=uri,
        )
        await self.state_repo.save_monitoring_metrics(cal_metrics)
        return bundle
