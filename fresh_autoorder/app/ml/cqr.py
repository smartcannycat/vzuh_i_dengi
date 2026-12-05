"""Conformalized Quantile Regression (CQR) in logarithmic demand space."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from app.ml.features import FeatureRow
from app.ml.quantile_gbdt import enforce_non_crossing


def resolve_cqr_stratum(
    row: FeatureRow,
    base_key: str = "workshop_id",
    *,
    cold_start_age_days: int = 28,
) -> str:
    """Assign COLD_START stratum to recently launched SKUs, else categorical key."""
    if row.cold_start_mode or row.features.get("sku_age_days", 90.0) < float(
        cold_start_age_days
    ):
        return "COLD_START"
    return row.categorical.get(base_key, "global")


def _weighted_quantile(values: np.ndarray, weights: np.ndarray, tau: float) -> float:
    if len(values) == 0:
        return 0.0
    order = np.argsort(values)
    s_vals = values[order]
    s_w = weights[order]
    cum_w = np.cumsum(s_w)
    total = float(cum_w[-1])
    if total <= 0.0:
        return float(np.quantile(values, tau))
    # Symmetric finite-sample conformal adjustment scaled by effective samples.
    n_eff = max(1.0, (total**2) / max(1e-12, float(np.sum(s_w**2))))
    if tau >= 0.5:
        adj_tau = min(1.0, max(0.0, tau * (n_eff + 1.0) / n_eff))
    else:
        adj_tau = max(0.0, (tau * (n_eff + 1.0) - 1.0) / n_eff)
    idx = int(np.searchsorted(cum_w, adj_tau * total, side="left"))
    return float(s_vals[min(idx, len(s_vals) - 1)])


@dataclass(frozen=True)
class CQRCalibrationState:
    """Stored logarithmic CQR shifts per stratum and quantile."""

    quantiles: tuple[float, ...]
    global_shifts: tuple[float, ...]
    stratum_shifts: dict[str, tuple[float, ...]] = field(default_factory=dict)
    n_samples: int = 0


class CQRCalibrator:
    """Computes and applies logarithmic CQR shifts on a rolling window."""

    def __init__(
        self,
        quantiles: Sequence[float],
        *,
        min_stratum_samples: int = 60,
    ) -> None:
        self.quantiles = tuple(float(q) for q in quantiles)
        self.min_stratum_samples = min_stratum_samples
        self.state: CQRCalibrationState | None = None

    def fit(
        self,
        pred_log_quantiles: np.ndarray,
        y_log: np.ndarray,
        sample_weights: np.ndarray | None = None,
        strata: Sequence[str] | None = None,
    ) -> CQRCalibrationState:
        """Fit logarithmic non-conformity quantile shifts on calibration window."""
        n_rows, n_q = pred_log_quantiles.shape
        if n_q != len(self.quantiles):
            raise ValueError(f"Expected {len(self.quantiles)} quantiles, got {n_q}")
        weights = (
            np.ones(n_rows, dtype=np.float64)
            if sample_weights is None
            else np.asarray(sample_weights, dtype=np.float64)
        )
        residuals = y_log[:, None] - pred_log_quantiles

        global_shifts = tuple(
            _weighted_quantile(residuals[:, k], weights, tau)
            for k, tau in enumerate(self.quantiles)
        )

        stratum_shifts: dict[str, tuple[float, ...]] = {}
        if strata is not None and len(strata) == n_rows:
            strata_arr = np.asarray(list(strata))
            for key in sorted(set(strata_arr)):
                mask = strata_arr == key
                if int(np.sum(mask)) >= self.min_stratum_samples:
                    stratum_shifts[str(key)] = tuple(
                        _weighted_quantile(residuals[mask, k], weights[mask], tau)
                        for k, tau in enumerate(self.quantiles)
                    )

        self.state = CQRCalibrationState(
            quantiles=self.quantiles,
            global_shifts=global_shifts,
            stratum_shifts=stratum_shifts,
            n_samples=n_rows,
        )
        return self.state

    def apply_log_shifts(
        self,
        pred_log_quantiles: np.ndarray,
        strata: Sequence[str] | None = None,
    ) -> np.ndarray:
        """Apply calibrated log shifts and enforce non-crossing quantiles."""
        if self.state is None:
            return enforce_non_crossing(pred_log_quantiles)
        out = pred_log_quantiles.copy()
        global_vec = np.asarray(self.state.global_shifts, dtype=np.float64)
        if strata is None:
            out += global_vec[None, :]
        else:
            for idx, key in enumerate(strata):
                shifts = self.state.stratum_shifts.get(key)
                vec = (
                    global_vec
                    if shifts is None
                    else np.asarray(shifts, dtype=np.float64)
                )
                out[idx] += vec
        return enforce_non_crossing(out)

    def predict_units(
        self,
        pred_log_quantiles: np.ndarray,
        strata: Sequence[str] | None = None,
    ) -> np.ndarray:
        """Transform calibrated log quantiles back to non-negative unit demand."""
        shifted = self.apply_log_shifts(pred_log_quantiles, strata=strata)
        return np.maximum(np.expm1(shifted), 0.0)
