"""SHAP feature attribution and human-readable Russian driver explanations."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from app.ml.features import FeatureRow
from app.ml.quantile_gbdt import QuantileGridModel

FEATURE_LABELS_RU: dict[str, str] = {
    "dow": "День недели",
    "is_weekend": "Выходной / нерабочий день",
    "is_working_day_transfer": "Перенос рабочего дня",
    "doy_sin": "Годовая сезонность",
    "doy_cos": "Годовая сезонность",
    "week_of_month": "Неделя месяца",
    "is_maslenitsa": "Масленичная неделя",
    "is_no_evening_discount": "День без вечерней уценки (31.12)",
    "payout_intensity_index": "Период выплат (ЗП / аванс)",
    "is_shifted_payday_friday": "Пятничный перенос выплаты",
    "days_since_major_payout": "Дней после крупной выплаты",
    "forecast_apparent_temp_max": "Прогноз ощущаемой температуры",
    "temp_delta_7d": "Резкое изменение температуры (7 дн.)",
    "forecast_heavy_rain": "Прогноз сильных осадков",
    "forecast_drizzle": "Прогноз небольших осадков",
    "forecast_wind_gust_alert": "Штормовой ветер",
    "forecast_ice_snow_flag": "Прогноз снега и гололёда",
    "heavy_rain_x_walk": "Ливень для формата с собой",
    "promo_discount_pct": "Промо-скидка",
    "promo_cooldown": "Постпромо-спад",
    "cannibalization_group_promo": "Акция на аналог в подкатегории",
    "log_price": "Ценовой сегмент",
    "evening_discount_50": "Участие в вечерней уценке -50%",
    "sku_age_days": "Возраст блюда в меню",
    "new_competitors_in_subcat": "Новые конкуренты в подкатегории",
    "is_cold_start": "Новинка (холодный старт)",
    "lag_safe": "Недавние продажи (безопасный лаг)",
    "lag_safe_plus_1": "Продажи на предыдущем закрытом дне",
    "lag_7": "Спрос неделю назад",
    "lag_14": "Спрос 2 недели назад",
    "lag_21": "Спрос 3 недели назад",
    "lag_28": "Спрос 4 недели назад",
    "same_dow_log_mean_4w": "Средний спрос этого дня недели (4 нед.)",
    "same_dow_log_std_4w": "Волатильность дня недели",
    "same_dow_log_max_4w": "Максимум этого дня недели",
    "same_dow_log_iqr_4w": "Разброс спроса дня недели",
    "roll_mean_14d": "Скользящий спрос за 14 дней",
    "roll_std_14d": "Колебания спроса за 14 дней",
    "trend_7_28": "Тренд спроса (7 дн. к 28 дн.)",
    "trend_vs_anchor": "Тренд за 14 дн. к базе дня недели",
    "roll_stockout_rate_28d": "Частота дефицита за 28 дней",
    "subcat_roll_mean_14d": "Спрос подкатегории (14 дн.)",
    "workshop_roll_mean_14d": "Общий спрос цеха (14 дн.)",
    "sku_id": "Профиль конкретного блюда",
    "workshop_id": "Цех производства",
    "subcat": "Подкатегория блюда",
    "price_tier": "Ценовой эшелон",
    "sku_thermal_profile": "Температурный профиль блюда",
    "holiday_tier": "Категория праздника",
    "holiday_phase": "Фаза праздничной волны",
    "income_window": "Окно доходов населения",
    "promo_type": "Механика промо-акции",
    "smm_event_type": "Упоминание в Telegram SMM",
    "novelty_phase": "Фаза жизненного цикла новинки",
}


@dataclass(frozen=True)
class ShapDriver:
    """Single top-k driver explaining forecast deviation."""

    feature: str
    impact_pct: float
    label: str


def _tree_shap_values(
    model: QuantileGridModel, estimator: object, x: np.ndarray
) -> np.ndarray:
    """Compute exact TreeSHAP matrix (N, F) via LightGBM native path or shap."""
    if model.backend == "lightgbm":
        booster = getattr(estimator, "booster_", None)
        if booster is not None:
            contrib = np.asarray(
                booster.predict(x, pred_contrib=True), dtype=np.float64
            )
            if contrib.ndim == 2 and contrib.shape[1] == x.shape[1] + 1:
                return contrib[:, :-1]
    try:
        import shap  # type: ignore[import-not-found]

        explainer = shap.TreeExplainer(estimator)
        return np.asarray(explainer.shap_values(x), dtype=np.float64)
    except Exception:
        return np.zeros_like(x, dtype=np.float64)


class ForecastExplainer:
    """Computes top-k drivers at each SKU's target quantile q* (or default)."""

    def explain_top_k(
        self,
        model: QuantileGridModel,
        feature_rows: Sequence[FeatureRow],
        *,
        quantile: float = 0.85,
        target_quantiles: Sequence[float] | None = None,
        top_k: int = 3,
    ) -> list[list[ShapDriver]]:
        """Return top-k additive drivers in percentage impact for each row."""
        if not feature_rows:
            return []
        names = model.encoder.feature_names
        n_rows = len(feature_rows)
        sv = np.zeros((n_rows, len(names)), dtype=np.float64)

        by_tau: dict[float, list[int]] = defaultdict(list)
        for idx in range(n_rows):
            q_val = (
                float(target_quantiles[idx])
                if target_quantiles is not None and idx < len(target_quantiles)
                else quantile
            )
            nearest = min(model.quantiles, key=lambda q: abs(q - q_val))
            by_tau[nearest].append(idx)

        for tau, indices in by_tau.items():
            sub_rows = [feature_rows[i] for i in indices]
            estimator = model.models[tau]
            if model.backend in {"lightgbm", "catboost"}:
                x = (
                    model.encoder.transform_for_catboost(sub_rows)
                    if model.backend == "catboost"
                    else model.encoder.transform(sub_rows)
                )
                sub_sv = _tree_shap_values(model, estimator, x)
            else:
                x = model.encoder.transform(sub_rows)
                sub_sv = estimator.feature_contributions(x)
            for local_i, orig_idx in enumerate(indices):
                sv[orig_idx] = sub_sv[local_i]

        out: list[list[ShapDriver]] = []
        for row_idx in range(n_rows):
            vals = sv[row_idx]
            ranked = sorted(
                range(len(names)), key=lambda j: abs(vals[j]), reverse=True
            )[:top_k]
            drivers: list[ShapDriver] = []
            for j in ranked:
                fname = names[j]
                pct = round((math.exp(float(vals[j])) - 1.0) * 100.0, 2)
                drivers.append(
                    ShapDriver(
                        feature=fname,
                        impact_pct=pct,
                        label=FEATURE_LABELS_RU.get(fname, fname),
                    )
                )
            out.append(drivers)
        return out
