"""Quantile Grid GBDT models, non-crossing rearrangement, and DOW baseline."""

from __future__ import annotations

import datetime as dt
import math
import warnings
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.core.errors import InvalidConfigurationError
from app.ml.features import FeatureRow
from app.ml.target import TargetRow

DEFAULT_QUANTILES_10: tuple[float, ...] = (
    0.05,
    0.15,
    0.25,
    0.35,
    0.45,
    0.55,
    0.65,
    0.75,
    0.85,
    0.95,
)
DEFAULT_QUANTILES_20: tuple[float, ...] = tuple(
    round((s - 0.5) / 20.0, 4) for s in range(1, 21)
)


def enforce_non_crossing(quantile_matrix: np.ndarray) -> np.ndarray:
    """Apply isotonic rearrangement along quantile axis to prevent crossing."""
    return np.sort(quantile_matrix, axis=-1)


def norm_ppf(p: float) -> float:
    """Rational approximation of standard normal inverse CDF (Peter Acklam)."""
    p_c = min(max(p, 1e-6), 1.0 - 1e-6)
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    if p_c < 0.02425:
        q = math.sqrt(-2.0 * math.log(p_c))
        num = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q) + c[5]
        den = ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
        return num / den
    if p_c <= 1.0 - 0.02425:
        q = p_c - 0.5
        r = q * q
        num = (
            ((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]
        ) * q
        den = (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r) + 1.0
        return num / den
    q = math.sqrt(-2.0 * math.log(1.0 - p_c))
    num = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q) + c[5]
    den = ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
    return -(num / den)


class SeasonalDowBaseline:
    """4-week same-weekday mean/std statistical baseline for Fallback Level 3."""

    def predict_quantiles(
        self,
        feature_rows: Sequence[FeatureRow],
        quantiles: Sequence[float] = DEFAULT_QUANTILES_10,
    ) -> np.ndarray:
        """Return non-negative unit quantiles of shape (N, K)."""
        z_scores = np.array([norm_ppf(float(q)) for q in quantiles], dtype=np.float64)
        out = np.zeros((len(feature_rows), len(quantiles)), dtype=np.float64)
        for idx, row in enumerate(feature_rows):
            mu = row.same_dow_mean_4w
            sigma = max(row.same_dow_std_4w, math.sqrt(max(mu, 0.25)))
            out[idx] = np.maximum(0.0, mu + z_scores * sigma)
        return enforce_non_crossing(out)


@dataclass
class _FeatureEncoder:
    """Deterministic numeric + categorical encoder for FeatureRow sequences."""

    allowed_features: frozenset[str] | None = None
    excluded_features: frozenset[str] = frozenset()
    numeric_cols: list[str] = field(default_factory=list)
    cat_cols: list[str] = field(default_factory=list)
    cat_maps: dict[str, dict[str, int]] = field(default_factory=dict)

    def fit(self, rows: Sequence[FeatureRow]) -> None:
        if not rows:
            raise InvalidConfigurationError("Cannot fit encoder on empty feature rows")
        all_num = sorted(rows[0].features.keys())
        all_cat = sorted(rows[0].categorical.keys())
        if self.allowed_features is None:
            self.numeric_cols = [c for c in all_num if c not in self.excluded_features]
            self.cat_cols = [c for c in all_cat if c not in self.excluded_features]
        else:
            self.numeric_cols = [
                c
                for c in all_num
                if c in self.allowed_features and c not in self.excluded_features
            ]
            self.cat_cols = [
                c
                for c in all_cat
                if c in self.allowed_features and c not in self.excluded_features
            ]
        if not self.numeric_cols and not self.cat_cols:
            raise InvalidConfigurationError(
                "allowed_features left no usable numeric or categorical columns"
            )
        # Reserve 0 for unknown/unseen categories; known values get 1..K.
        self.cat_maps = {}
        for col in self.cat_cols:
            vals = sorted({r.categorical[col] for r in rows})
            self.cat_maps[col] = {val: i for i, val in enumerate(vals, start=1)}

    @property
    def feature_names(self) -> list[str]:
        return [*self.numeric_cols, *self.cat_cols]

    @property
    def cat_feature_indices(self) -> list[int]:
        offset = len(self.numeric_cols)
        return list(range(offset, offset + len(self.cat_cols)))

    def transform(self, rows: Sequence[FeatureRow]) -> np.ndarray:
        n = len(rows)
        n_num = len(self.numeric_cols)
        m = n_num + len(self.cat_cols)
        mat = np.zeros((n, m), dtype=np.float64)
        for i, row in enumerate(rows):
            for j, col in enumerate(self.numeric_cols):
                mat[i, j] = row.features[col]
            for k, col in enumerate(self.cat_cols):
                mapping = self.cat_maps[col]
                mat[i, n_num + k] = float(mapping.get(row.categorical[col], 0))
        return mat

    def transform_for_catboost(self, rows: Sequence[FeatureRow]) -> np.ndarray:
        """Build object array with float numerics and integer categorical codes."""
        mat = self.transform(rows).astype(object)
        for col_idx in self.cat_feature_indices:
            for row_idx in range(len(rows)):
                mat[row_idx, col_idx] = int(mat[row_idx, col_idx])
        return mat


@dataclass(frozen=True)
class _StumpSplit:
    feature_idx: int
    threshold: float
    left_val: float
    right_val: float


class _NumpyPinballBoost:
    """Lightweight pure-NumPy boosted stumps minimizing weighted Pinball Loss."""

    def __init__(
        self,
        tau: float,
        *,
        n_estimators: int = 40,
        learning_rate: float = 0.08,
        min_child_samples: int = 20,
        reg_lambda: float = 2.0,
    ) -> None:
        self.tau = tau
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.min_child_samples = min_child_samples
        self.reg_lambda = reg_lambda
        self.base_value: float = 0.0
        self.stumps: list[_StumpSplit] = []

    @staticmethod
    def _weighted_quantile(
        values: np.ndarray, weights: np.ndarray, q: float
    ) -> float:
        if len(values) == 0:
            return 0.0
        order = np.argsort(values)
        s_vals = values[order]
        s_w = weights[order]
        cum_w = np.cumsum(s_w)
        total = cum_w[-1]
        if total <= 0.0:
            return float(np.quantile(values, q))
        idx = int(np.searchsorted(cum_w, q * total, side="left"))
        return float(s_vals[min(idx, len(s_vals) - 1)])

    def fit(self, x: np.ndarray, y: np.ndarray, sample_weight: np.ndarray) -> None:
        self.base_value = self._weighted_quantile(y, sample_weight, self.tau)
        preds = np.full(len(y), self.base_value, dtype=np.float64)
        self.stumps = []
        n_rows, n_cols = x.shape

        q_grid = np.linspace(0.15, 0.85, 7)
        candidates = [np.unique(np.quantile(x[:, j], q_grid)) for j in range(n_cols)]

        for _ in range(self.n_estimators):
            residual = y - preds
            grad = (
                np.where(residual > 0.0, self.tau, -(1.0 - self.tau)) * sample_weight
            )
            best_gain = 0.0
            best_split: _StumpSplit | None = None
            total_g = float(np.sum(grad))
            total_w = float(np.sum(sample_weight)) + self.reg_lambda

            for j in range(n_cols):
                col = x[:, j]
                for thr in candidates[j]:
                    left_mask = col <= thr
                    n_left = int(np.sum(left_mask))
                    if (
                        n_left < self.min_child_samples
                        or (n_rows - n_left) < self.min_child_samples
                    ):
                        continue
                    w_l = float(np.sum(sample_weight[left_mask])) + self.reg_lambda
                    w_r = total_w - w_l + self.reg_lambda
                    g_l = float(np.sum(grad[left_mask]))
                    g_r = total_g - g_l
                    gain = (
                        (g_l * g_l) / w_l + (g_r * g_r) / w_r - (total_g**2) / total_w
                    )
                    if gain > best_gain:
                        best_gain = gain
                        res_l = residual[left_mask]
                        res_r = residual[~left_mask]
                        val_l = self._weighted_quantile(
                            res_l, sample_weight[left_mask], self.tau
                        )
                        val_r = self._weighted_quantile(
                            res_r, sample_weight[~left_mask], self.tau
                        )
                        best_split = _StumpSplit(
                            feature_idx=j,
                            threshold=float(thr),
                            left_val=float(np.clip(val_l, -1.5, 1.5)),
                            right_val=float(np.clip(val_r, -1.5, 1.5)),
                        )
            if best_split is None:
                break
            self.stumps.append(best_split)
            left_m = x[:, best_split.feature_idx] <= best_split.threshold
            step = np.where(left_m, best_split.left_val, best_split.right_val)
            preds += self.learning_rate * step

    def predict(self, x: np.ndarray) -> np.ndarray:
        preds = np.full(x.shape[0], self.base_value, dtype=np.float64)
        for stump in self.stumps:
            left_m = x[:, stump.feature_idx] <= stump.threshold
            step = np.where(left_m, stump.left_val, stump.right_val)
            preds += self.learning_rate * step
        return preds

    def feature_contributions(self, x: np.ndarray) -> np.ndarray:
        """Return exact additive feature contributions of shape (N, F)."""
        contribs = np.zeros(x.shape, dtype=np.float64)
        for stump in self.stumps:
            left_m = x[:, stump.feature_idx] <= stump.threshold
            step = np.where(left_m, stump.left_val, stump.right_val)
            mean_step = 0.5 * (stump.left_val + stump.right_val)
            contribs[:, stump.feature_idx] += self.learning_rate * (step - mean_step)
        return contribs


def _resolve_backend(requested: str) -> str:
    if requested == "numpy_gbdt":
        return "numpy_gbdt"
    if requested in {"auto", "lightgbm"}:
        try:
            import lightgbm  # type: ignore[import-not-found]  # noqa: F401

            return "lightgbm"
        except ImportError:
            if requested == "lightgbm":
                raise
    if requested == "catboost":
        import catboost  # type: ignore[import-not-found]  # noqa: F401

        return "catboost"
    return "numpy_gbdt"


def _split_chronological(
    rows: Sequence[FeatureRow],
    y: np.ndarray,
    w: np.ndarray,
    high_cens: np.ndarray,
    *,
    val_fraction: float,
    min_val_dates: int,
) -> tuple[
    list[FeatureRow],
    np.ndarray,
    np.ndarray,
    np.ndarray,
    list[FeatureRow] | None,
    np.ndarray | None,
    np.ndarray | None,
]:
    unique_dates: list[dt.date] = sorted({r.date for r in rows})
    if len(unique_dates) < min_val_dates or val_fraction <= 0.0:
        return list(rows), y, w, high_cens, None, None, None
    split_idx = max(
        1,
        min(len(unique_dates) - 1, int(len(unique_dates) * (1.0 - val_fraction))),
    )
    val_start = unique_dates[split_idx]
    fit_rows: list[FeatureRow] = []
    fit_idx: list[int] = []
    val_rows: list[FeatureRow] = []
    val_idx: list[int] = []
    for idx, row in enumerate(rows):
        if row.date < val_start:
            fit_rows.append(row)
            fit_idx.append(idx)
        else:
            val_rows.append(row)
            val_idx.append(idx)
    if not fit_rows or not val_rows:
        return list(rows), y, w, high_cens, None, None, None
    return (
        fit_rows,
        y[fit_idx],
        w[fit_idx],
        high_cens[fit_idx],
        val_rows,
        y[val_idx],
        w[val_idx],
    )


class QuantileGridModel:
    """Global Quantile Grid GBDT ensemble with monotonic rearrangement."""

    def __init__(
        self,
        quantiles: Sequence[float] = DEFAULT_QUANTILES_10,
        *,
        backend: str = "auto",
        body_params: dict[str, Any] | None = None,
        tail_params: dict[str, Any] | None = None,
        allowed_features: Collection[str] | None = None,
        excluded_features: Collection[str] | None = None,
        use_residual_anchor: bool = True,
        anchor_feature: str = "same_dow_log_mean_4w",
        early_stopping_rounds: int = 30,
        val_fraction: float = 0.15,
        min_val_dates: int = 30,
        seed: int = 202611,
    ) -> None:
        self.quantiles = tuple(float(q) for q in quantiles)
        self.backend = _resolve_backend(backend)
        default_n = 40 if self.backend == "numpy_gbdt" else 400
        self.body_params = body_params or {
            "num_leaves": 31,
            "max_depth": 6,
            "min_child_samples": 40,
            "colsample_bytree": 0.80,
            "subsample": 0.80,
            "reg_lambda": 2.0,
            "learning_rate": 0.03,
            "n_estimators": default_n,
        }
        self.tail_params = tail_params or {
            "num_leaves": 15,
            "max_depth": 5,
            "min_child_samples": 80,
            "colsample_bytree": 0.75,
            "subsample": 0.80,
            "reg_lambda": 5.0,
            "learning_rate": 0.03,
            "n_estimators": default_n,
        }
        self.allowed_features = (
            frozenset(allowed_features) if allowed_features is not None else None
        )
        self.use_residual_anchor = use_residual_anchor
        self.anchor_feature = anchor_feature
        if excluded_features is not None:
            self.excluded_features = frozenset(excluded_features)
        elif use_residual_anchor:
            excl = {"sku_id"}
            # Keep anchor feature if explicitly passed via allowed_features for small
            # ablation tests; otherwise remove to prevent SHAP anchor-lag cancel.
            if self.allowed_features is None or (
                anchor_feature not in self.allowed_features
            ):
                excl.add(anchor_feature)
            self.excluded_features = frozenset(excl)
        else:
            self.excluded_features = frozenset()
        self.early_stopping_rounds = early_stopping_rounds
        self.val_fraction = val_fraction
        self.min_val_dates = min_val_dates
        self.seed = seed
        self.encoder = _FeatureEncoder(
            allowed_features=self.allowed_features,
            excluded_features=self.excluded_features,
        )
        self.models: dict[float, Any] = {}
        self.best_iterations: dict[float, int] = {}

    def _params_for(self, tau: float) -> dict[str, Any]:
        is_tail = tau <= 0.15 or tau >= 0.85
        return dict(self.tail_params if is_tail else self.body_params)

    def fit(
        self,
        feature_rows: Sequence[FeatureRow],
        target_rows: Sequence[TargetRow],
    ) -> None:
        """Train one global quantile model per tau with chronological early stop."""
        target_map = {(t.date, t.sku_id): t for t in target_rows}
        train_f: list[FeatureRow] = []
        y_list: list[float] = []
        w_list: list[float] = []
        cens_list: list[bool] = []
        for frow in feature_rows:
            trow = target_map.get((frow.date, frow.sku_id))
            if trow is not None and trow.is_valid_target and trow.sample_weight > 0.0:
                train_f.append(frow)
                y_list.append(trow.log_target)
                w_list.append(trow.sample_weight)
                cens_list.append(trow.high_censoring)

        if not train_f:
            raise InvalidConfigurationError("No valid training rows found for GBDT")

        y_all = np.asarray(y_list, dtype=np.float64)
        if self.use_residual_anchor:
            anchors = np.asarray(
                [r.features.get(self.anchor_feature, 0.0) for r in train_f],
                dtype=np.float64,
            )
            y_all = y_all - anchors
        w_all = np.asarray(w_list, dtype=np.float64)
        hc_all = np.asarray(cens_list, dtype=bool)

        use_val = self.backend in {"lightgbm", "catboost"} and (
            self.early_stopping_rounds > 0
        )
        if use_val:
            fit_rows, y_fit, w_fit, hc_fit, val_rows, y_val, w_val = (
                _split_chronological(
                    train_f,
                    y_all,
                    w_all,
                    hc_all,
                    val_fraction=self.val_fraction,
                    min_val_dates=self.min_val_dates,
                )
            )
        else:
            fit_rows, y_fit, w_fit, hc_fit = train_f, y_all, w_all, hc_all
            val_rows, y_val, w_val = None, None, None

        self.encoder = _FeatureEncoder(
            allowed_features=self.allowed_features,
            excluded_features=self.excluded_features,
        )
        self.encoder.fit(fit_rows)
        x_fit = self.encoder.transform(fit_rows)
        x_val = self.encoder.transform(val_rows) if val_rows is not None else None
        cat_idx = self.encoder.cat_feature_indices

        self.models = {}
        self.best_iterations = {}

        for tau in self.quantiles:
            params = self._params_for(tau)
            # Slightly up-weight high-censoring (>35% stockout) SKUs on upper tail.
            w_tau = np.where(hc_fit & (tau >= 0.75), w_fit * 1.25, w_fit)
            if self.backend == "lightgbm":
                import lightgbm as lgb  # type: ignore[import-not-found]

                subsample = float(params.get("subsample", 0.8))
                n_est = int(params.get("n_estimators", 400))
                model = lgb.LGBMRegressor(
                    objective="quantile",
                    alpha=tau,
                    random_state=self.seed,
                    verbose=-1,
                    n_jobs=4,
                    n_estimators=n_est,
                    num_leaves=int(params.get("num_leaves", 31)),
                    max_depth=int(params.get("max_depth", 6)),
                    min_child_samples=int(params.get("min_child_samples", 40)),
                    colsample_bytree=float(params.get("colsample_bytree", 0.8)),
                    subsample=subsample,
                    subsample_freq=1 if subsample < 1.0 else 0,
                    reg_lambda=float(params.get("reg_lambda", 2.0)),
                    learning_rate=float(params.get("learning_rate", 0.03)),
                )
                fit_kw: dict[str, Any] = {
                    "sample_weight": w_tau,
                    "categorical_feature": cat_idx if cat_idx else "auto",
                }
                if x_val is not None and y_val is not None and w_val is not None:
                    # eval_set works cleanly across LightGBM 4.5..4.7+.
                    fit_kw["eval_set"] = [(x_val, y_val)]
                    fit_kw["eval_sample_weight"] = [w_val]
                    fit_kw["callbacks"] = [
                        lgb.early_stopping(self.early_stopping_rounds, verbose=False)
                    ]
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    model.fit(x_fit, y_fit, **fit_kw)
                best_it = getattr(model, "best_iteration_", None)
                self.best_iterations[tau] = int(best_it) if best_it else n_est
            elif self.backend == "catboost":
                from catboost import (  # type: ignore[import-not-found]
                    CatBoostRegressor,
                    Pool,
                )

                n_est = int(params.get("n_estimators", 400))
                x_cb = self.encoder.transform_for_catboost(fit_rows)
                train_pool = Pool(x_cb, y_fit, weight=w_tau, cat_features=cat_idx)
                cb_kw: dict[str, Any] = {}
                if val_rows is not None and y_val is not None and w_val is not None:
                    x_val_cb = self.encoder.transform_for_catboost(val_rows)
                    cb_kw["eval_set"] = Pool(
                        x_val_cb, y_val, weight=w_val, cat_features=cat_idx
                    )
                    cb_kw["early_stopping_rounds"] = self.early_stopping_rounds
                model = CatBoostRegressor(
                    loss_function=f"Quantile:alpha={tau}",
                    random_seed=self.seed,
                    verbose=False,
                    iterations=n_est,
                    depth=int(params.get("max_depth", 6)),
                    l2_leaf_reg=float(params.get("reg_lambda", 3.0)),
                    learning_rate=float(params.get("learning_rate", 0.05)),
                )
                model.fit(train_pool, **cb_kw)
                best_cb = getattr(model, "get_best_iteration", lambda: None)()
                self.best_iterations[tau] = (
                    int(best_cb) + 1 if best_cb is not None and best_cb >= 0 else n_est
                )
            else:
                n_est = int(params.get("n_estimators", 40))
                model = _NumpyPinballBoost(
                    tau=tau,
                    n_estimators=n_est,
                    learning_rate=float(params.get("learning_rate", 0.08)),
                    min_child_samples=min(
                        int(params.get("min_child_samples", 20)),
                        max(2, len(y_fit) // 5),
                    ),
                    reg_lambda=float(params.get("reg_lambda", 2.0)),
                )
                model.fit(x_fit, y_fit, w_tau)
                self.best_iterations[tau] = len(model.stumps)
            self.models[tau] = model

    def predict_log_quantiles(self, feature_rows: Sequence[FeatureRow]) -> np.ndarray:
        """Predict non-crossing log-demand quantiles z_hat of shape (N, K)."""
        if not feature_rows:
            return np.zeros((0, len(self.quantiles)), dtype=np.float64)
        if self.backend == "catboost":
            x: np.ndarray = self.encoder.transform_for_catboost(feature_rows)
        else:
            x = self.encoder.transform(feature_rows)
        cols = [self.models[tau].predict(x) for tau in self.quantiles]
        mat = np.column_stack(cols)
        if self.use_residual_anchor:
            anchors = np.asarray(
                [r.features.get(self.anchor_feature, 0.0) for r in feature_rows],
                dtype=np.float64,
            )
            mat = mat + anchors[:, None]
        return enforce_non_crossing(mat)

    def predict_units(self, feature_rows: Sequence[FeatureRow]) -> np.ndarray:
        """Predict non-negative unit quantiles exp(z_hat) - 1 of shape (N, K)."""
        log_q = self.predict_log_quantiles(feature_rows)
        return np.maximum(np.expm1(log_q), 0.0)
