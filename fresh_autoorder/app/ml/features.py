"""Leakage-safe LT-aware feature store with online T+1 and cold start."""

from __future__ import annotations

import datetime as dt
import math
import statistics
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.domain.economics import compute_lt_safe
from app.domain.entities import CanonicalDataset
from app.ml.target import TargetRow

COLD_START_MIN_DAYS = 14


def compute_orthodox_easter(year: int) -> dt.date:
    """Compute Gregorian date of Orthodox Easter using Julian Gauss + 13d."""
    a = year % 4
    b = year % 7
    c = year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = ((d + e + 114) % 31) + 1
    return dt.date(year, month, day) + dt.timedelta(days=13)


def is_maslenitsa(day: dt.date) -> bool:
    """Return True if day falls inside the 7-day Orthodox Maslenitsa week."""
    easter = compute_orthodox_easter(day.year)
    start = easter - dt.timedelta(days=55)
    end = easter - dt.timedelta(days=49)
    return start <= day <= end


def _infer_novelty_phase(sku_age_days: int) -> str:
    if sku_age_days <= 7:
        return "launch_1_7d"
    if sku_age_days <= 21:
        return "decay_check_8_21d"
    return "mature_22d+"


@dataclass(frozen=True)
class FeatureRow:
    """Leakage-safe feature vector for one (date, sku_id)."""

    date: dt.date
    sku_id: str
    cold_start_mode: bool
    availability_known: bool
    features: dict[str, float]
    categorical: dict[str, str]
    same_dow_mean_4w: float
    same_dow_std_4w: float
    same_dow_max_4w: float


def _safe_mean(vals: list[float], default: float = 0.0) -> float:
    return sum(vals) / len(vals) if vals else default


def _safe_std(vals: list[float], default: float = 0.0) -> float:
    return statistics.pstdev(vals) if len(vals) >= 2 else default


def _iqr(vals: list[float]) -> float:
    if len(vals) < 2:
        return 0.0
    s = sorted(vals)
    q1 = s[len(s) // 4]
    q3 = s[(3 * len(s)) // 4]
    return q3 - q1


class LeakageSafeFeatureStore:
    """Builds LT-safe features from observations <= date - LT_safe."""

    def build_matrix(
        self,
        dataset: CanonicalDataset,
        target_rows: list[TargetRow],
        *,
        target_dates: set[dt.date] | None = None,
        planned_events: Mapping[tuple[dt.date, str], Mapping[str, Any]] | None = None,
    ) -> list[FeatureRow]:
        """Compute V1/V2 features for historical panels or future target_dates."""
        branch = dataset.branch
        fact_map = {(f.date, f.sku_id): f for f in dataset.facts}

        sku_hist: dict[str, dict[dt.date, TargetRow]] = defaultdict(dict)
        cluster_dow_hist: dict[
            tuple[str, str, str, int], dict[dt.date, list[float]]
        ] = defaultdict(lambda: defaultdict(list))
        subcat_hist: dict[str, dict[dt.date, list[float]]] = defaultdict(
            lambda: defaultdict(list)
        )
        ws_hist: dict[str, dict[dt.date, list[float]]] = defaultdict(
            lambda: defaultdict(list)
        )

        for trow in target_rows:
            if not trow.is_valid_target:
                continue
            sku = dataset.skus.get(trow.sku_id)
            if sku is None:
                continue
            sku_hist[trow.sku_id][trow.date] = trow
            cluster_key = (
                sku.workshop_id,
                sku.subcat,
                sku.price_tier,
                trow.date.weekday(),
            )
            cluster_dow_hist[cluster_key][trow.date].append(trow.log_target)
            subcat_hist[sku.subcat][trow.date].append(trow.log_target)
            ws_hist[sku.workshop_id][trow.date].append(trow.log_target)

        cluster_means = {
            k: {d: _safe_mean(vals) for d, vals in dmap.items()}
            for k, dmap in cluster_dow_hist.items()
        }
        subcat_means = {
            k: {d: _safe_mean(vals) for d, vals in dmap.items()}
            for k, dmap in subcat_hist.items()
        }
        ws_means = {
            k: {d: _safe_mean(vals) for d, vals in dmap.items()}
            for k, dmap in ws_hist.items()
        }

        lt_safe_by_ws = {
            ws_id: compute_lt_safe(ws.lead_time_days, ws.cut_off_time, branch.closes_at)
            for ws_id, ws in branch.workshops.items()
        }

        if target_dates is not None:
            # Online T+1 or targeted-day mode: do not require future fact rows.
            keys = sorted(
                (day, sku_id)
                for day in target_dates
                if day in dataset.calendar
                for sku_id, sku in dataset.skus.items()
                if day >= sku.launch_date
            )
        else:
            keys = sorted(fact_map.keys())

        out: list[FeatureRow] = []
        for day, sku_id in keys:
            sku = dataset.skus.get(sku_id)
            cal = dataset.calendar.get(day)
            if sku is None or cal is None:
                continue
            fact = fact_map.get((day, sku_id))
            planned = planned_events.get((day, sku_id)) if planned_events else None

            lt_safe = lt_safe_by_ws.get(sku.workshop_id, 2)
            cutoff = day - dt.timedelta(days=lt_safe)

            prev_temps = [
                dataset.calendar[d].forecast_apparent_temp_max
                for offset in range(7)
                for d in [cutoff - dt.timedelta(days=offset)]
                if d in dataset.calendar
            ]
            temp_delta_7d = (
                cal.forecast_apparent_temp_max - _safe_mean(prev_temps)
                if prev_temps
                else 0.0
            )

            hist = sku_hist.get(sku_id, {})

            def _lag(
                days_back: int,
                _lt: int = lt_safe,
                _hist: dict[dt.date, TargetRow] = hist,
                _day: dt.date = day,
            ) -> float | None:
                if days_back < _lt:
                    return None
                row = _hist.get(_day - dt.timedelta(days=days_back))
                return None if row is None else row.log_target

            lag_s = _lag(lt_safe)
            lag_s1 = _lag(lt_safe + 1)
            lag_7 = _lag(7)
            lag_14 = _lag(14)
            lag_21 = _lag(21)
            lag_28 = _lag(28)

            dow_logs: list[float] = []
            dow_units: list[float] = []
            for w in range(1, 5):
                d_prev = day - dt.timedelta(days=7 * w)
                if d_prev <= cutoff and d_prev in hist:
                    dow_logs.append(hist[d_prev].log_target)
                    dow_units.append(hist[d_prev].uncensored_demand)

            cluster_key = (
                sku.workshop_id,
                sku.subcat,
                sku.price_tier,
                day.weekday(),
            )
            c_map = cluster_means.get(cluster_key, {})
            proxy_logs = [
                c_map[d_p]
                for off in range(29)
                for d_p in [cutoff - dt.timedelta(days=off)]
                if d_p in c_map
            ]
            proxy_mean = _safe_mean(proxy_logs, 0.0)

            raw_age = (
                fact.sku_age_days
                if fact is not None
                else max(0, (day - sku.launch_date).days)
            )
            cold_start = raw_age < COLD_START_MIN_DAYS or len(dow_logs) == 0

            if not dow_logs:
                dow_logs = [proxy_mean] if proxy_logs else [0.0]
            if not dow_units:
                dow_units = [max(0.0, math.expm1(proxy_mean))]

            roll14_logs = [
                hist[d_p].log_target
                for off in range(14)
                for d_p in [cutoff - dt.timedelta(days=off)]
                if d_p in hist
            ]
            roll7_logs = [
                hist[d_p].log_target
                for off in range(7)
                for d_p in [cutoff - dt.timedelta(days=off)]
                if d_p in hist
            ]
            roll28_rows = [
                hist[d_p]
                for off in range(28)
                for d_p in [cutoff - dt.timedelta(days=off)]
                if d_p in hist
            ]
            roll28_logs = [r.log_target for r in roll28_rows]
            so_rate_28 = _safe_mean(
                [1.0 if r.is_stockout else 0.0 for r in roll28_rows], 0.0
            )

            sc_map = subcat_means.get(sku.subcat, {})
            subcat_14 = [
                sc_map[d_p]
                for off in range(14)
                for d_p in [cutoff - dt.timedelta(days=off)]
                if d_p in sc_map
            ]
            ws_map = ws_means.get(sku.workshop_id, {})
            ws_14 = [
                ws_map[d_p]
                for off in range(14)
                for d_p in [cutoff - dt.timedelta(days=off)]
                if d_p in ws_map
            ]

            roll14_mean = _safe_mean(roll14_logs, proxy_mean)
            roll28_mean = _safe_mean(roll28_logs, proxy_mean)
            roll7_mean = _safe_mean(roll7_logs, roll14_mean)
            anchor_mean = _safe_mean(dow_logs, proxy_mean)

            promo_type = (
                str(planned.get("promo_type", "none"))
                if planned is not None
                else (fact.promo_type if fact is not None else "none")
            )
            promo_disc = (
                float(planned.get("promo_discount_pct", 0.0))
                if planned is not None
                else (fact.promo_discount_pct if fact is not None else 0.0)
            )
            promo_cool = (
                bool(planned.get("promo_cooldown", False))
                if planned is not None
                else (fact.promo_cooldown if fact is not None else False)
            )
            cannib = (
                bool(planned.get("cannibalization_group_promo", False))
                if planned is not None
                else (fact.cannibalization_group_promo if fact is not None else False)
            )
            smm_type = (
                str(planned.get("smm_event_type", "none"))
                if planned is not None
                else (fact.smm_event_type if fact is not None else "none")
            )
            new_comp = (
                int(planned.get("new_competitors_in_subcat", 0))
                if planned is not None
                else (fact.new_competitors_in_subcat if fact is not None else 0)
            )
            novelty_phase = (
                fact.novelty_phase
                if fact is not None
                else _infer_novelty_phase(raw_age)
            )

            doy = day.timetuple().tm_yday
            angle = 2.0 * math.pi * doy / 365.25
            masl = 1.0 if is_maslenitsa(day) else 0.0
            heavy_rain = 1.0 if cal.forecast_precip_bucket == "heavy_storm" else 0.0
            drizzle = 1.0 if cal.forecast_precip_bucket == "drizzle_light" else 0.0
            is_street = 1.0 if sku.sku_thermal_profile == "walk_on_the_go" else 0.0

            feats: dict[str, float] = {
                "dow": float(cal.dow),
                "is_weekend": 1.0 if cal.is_weekend else 0.0,
                "is_working_day_transfer": (
                    1.0 if cal.is_working_day_transfer else 0.0
                ),
                "doy_sin": math.sin(angle),
                "doy_cos": math.cos(angle),
                "week_of_month": float((day.day - 1) // 7 + 1),
                "is_maslenitsa": masl,
                "is_no_evening_discount": (
                    1.0 if cal.op_override == "no_evening_discount" else 0.0
                ),
                "payout_intensity_index": float(cal.payout_intensity_index),
                "is_shifted_payday_friday": (
                    1.0 if cal.is_shifted_payday_friday else 0.0
                ),
                "days_since_major_payout": float(cal.days_since_major_payout),
                "forecast_apparent_temp_max": float(cal.forecast_apparent_temp_max),
                "temp_delta_7d": round(temp_delta_7d, 4),
                "forecast_heavy_rain": heavy_rain,
                "forecast_drizzle": drizzle,
                "forecast_wind_gust_alert": (
                    1.0 if cal.forecast_wind_gust_alert else 0.0
                ),
                "forecast_ice_snow_flag": 1.0 if cal.forecast_ice_snow_flag else 0.0,
                "heavy_rain_x_walk": heavy_rain * is_street,
                "promo_discount_pct": promo_disc,
                "promo_cooldown": 1.0 if promo_cool else 0.0,
                "cannibalization_group_promo": 1.0 if cannib else 0.0,
                "log_price": math.log1p(sku.price_kopecks / 100.0),
                "evening_discount_50": 1.0 if sku.evening_discount_50 else 0.0,
                "sku_age_days": float(min(raw_age, 90)),
                "new_competitors_in_subcat": float(new_comp),
                "is_cold_start": 1.0 if cold_start else 0.0,
                "lag_safe": lag_s if lag_s is not None else proxy_mean,
                "lag_safe_plus_1": lag_s1 if lag_s1 is not None else proxy_mean,
                "lag_7": lag_7 if lag_7 is not None else proxy_mean,
                "lag_14": lag_14 if lag_14 is not None else proxy_mean,
                "lag_21": lag_21 if lag_21 is not None else proxy_mean,
                "lag_28": lag_28 if lag_28 is not None else proxy_mean,
                "same_dow_log_mean_4w": anchor_mean,
                "same_dow_log_std_4w": _safe_std(dow_logs, 0.0),
                "same_dow_log_max_4w": max(dow_logs),
                "same_dow_log_iqr_4w": _iqr(dow_logs),
                "roll_mean_14d": roll14_mean,
                "roll_std_14d": _safe_std(roll14_logs, 0.0),
                "trend_7_28": roll7_mean - roll28_mean,
                "trend_vs_anchor": roll14_mean - anchor_mean,
                "roll_stockout_rate_28d": so_rate_28,
                "subcat_roll_mean_14d": _safe_mean(subcat_14, proxy_mean),
                "workshop_roll_mean_14d": _safe_mean(ws_14, proxy_mean),
            }
            cats = {
                "sku_id": sku_id,
                "workshop_id": sku.workshop_id,
                "subcat": sku.subcat,
                "price_tier": sku.price_tier,
                "sku_thermal_profile": sku.sku_thermal_profile,
                "holiday_tier": cal.holiday_tier,
                "holiday_phase": cal.holiday_phase,
                "income_window": cal.income_window,
                "promo_type": promo_type,
                "smm_event_type": smm_type,
                "novelty_phase": novelty_phase,
            }
            out.append(
                FeatureRow(
                    date=day,
                    sku_id=sku_id,
                    cold_start_mode=cold_start,
                    availability_known=sku.availability_known and not cold_start,
                    features=feats,
                    categorical=cats,
                    same_dow_mean_4w=_safe_mean(dow_units, 0.0),
                    same_dow_std_4w=_safe_std(dow_units, 0.0),
                    same_dow_max_4w=max(dow_units),
                )
            )
        return out
