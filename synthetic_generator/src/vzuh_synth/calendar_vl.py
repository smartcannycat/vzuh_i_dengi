"""RF 2024-2026 production calendar, Vladivostok local holidays, and Art. 136 LC RF payout calendar."""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import polars as pl

from vzuh_synth.config import WEATHER_PARQUET_PATH
from vzuh_synth.weather import add_t_plus_1_forecast_noise

RF_WORKING_SATURDAYS: set[dt.date] = {
    dt.date(2024, 4, 27),
    dt.date(2024, 11, 2),
    dt.date(2024, 12, 28),
    dt.date(2025, 11, 1),
}

RF_EXTRA_OFF_DAYS: set[dt.date] = {
    dt.date(2024, 4, 29),
    dt.date(2024, 4, 30),
    dt.date(2024, 5, 10),
    dt.date(2024, 12, 30),
    dt.date(2024, 12, 31),
    dt.date(2025, 5, 2),
    dt.date(2025, 5, 8),
    dt.date(2025, 6, 13),
    dt.date(2025, 11, 3),
    dt.date(2025, 12, 31),
    dt.date(2026, 1, 9),
    dt.date(2026, 3, 9),
    dt.date(2026, 5, 11),
    dt.date(2026, 12, 31),
}

MASLENITSA_RANGES: dict[int, tuple[dt.date, dt.date]] = {
    2024: (dt.date(2024, 3, 11), dt.date(2024, 3, 17)),
    2025: (dt.date(2025, 2, 24), dt.date(2025, 3, 2)),
    2026: (dt.date(2026, 2, 16), dt.date(2026, 2, 22)),
}

EASTER_DATES: dict[int, dt.date] = {
    2024: dt.date(2024, 5, 5),
    2025: dt.date(2025, 4, 20),
    2026: dt.date(2026, 4, 12),
}

PAYOUT_FLOW_SPECS: list[tuple[int, float, bool]] = [
    (5, 0.35, True),  # Commercial main salary
    (20, 0.25, True),  # Commercial advance
    (10, 0.25, True),  # Budget main salary
    (25, 0.20, True),  # Budget advance
    (3, 0.12, False),  # SFR child benefits
    (8, 0.08, False),  # SFR child care
    (15, 0.12, False),  # Pensions / TOF mid-month
    (23, 0.10, False),  # Pensions
]


def is_rf_non_working(day: dt.date) -> bool:
    if day in RF_WORKING_SATURDAYS:
        return False
    if day in RF_EXTRA_OFF_DAYS:
        return True
    if day.month == 1 and 1 <= day.day <= 8:
        return True
    if (day.month, day.day) in {(2, 23), (3, 8), (5, 1), (5, 9), (6, 12), (11, 4)}:
        return True
    return day.weekday() >= 5


def shift_payout_date(day: dt.date) -> tuple[dt.date, bool]:
    """Art. 136 part 8 LC RF: shift weekend/holiday payout to prior working day."""
    shifted = day
    while is_rf_non_working(shifted):
        shifted -= dt.timedelta(days=1)
    return shifted, (shifted != day) and (shifted.weekday() == 4)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    if n > 0:
        first = dt.date(year, month, 1)
        offset = (weekday - first.weekday()) % 7
        return first + dt.timedelta(days=offset + 7 * (n - 1))
    next_m = dt.date(year + (month == 12), (month % 12) + 1, 1)
    last = next_m - dt.timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - dt.timedelta(days=offset)


def _build_holiday_maps(
    date_set: set[dt.date],
) -> tuple[dict[dt.date, str], dict[dt.date, str], dict[dt.date, str]]:
    tier_map: dict[dt.date, str] = {}
    phase_map: dict[dt.date, str] = {}
    tag_map: dict[dt.date, str] = {}
    prio = {"none": 0, "local_city_outdoor": 1, "commercial_gastro": 2, "super_peak": 3}

    def mark(day: dt.date, tier: str, phase: str, tag: str) -> None:
        if day in date_set and prio[tier] >= prio[tier_map.get(day, "none")]:
            tier_map[day] = tier
            phase_map[day] = phase
            tag_map[day] = tag

    for y in (2024, 2025, 2026):
        for m, d_num, tag in ((2, 23, "feb23"), (3, 8, "mar8"), (12, 31, "ny")):
            t0 = dt.date(y, m, d_num)
            mark(t0 - dt.timedelta(days=2), "super_peak", "T-2", tag)
            mark(t0 - dt.timedelta(days=1), "super_peak", "T-1", tag)
            mark(t0, "super_peak", "T0", tag)
            if tag != "ny":
                mark(t0 + dt.timedelta(days=1), "super_peak", "T+1_dip", tag)

        mark(dt.date(y, 1, 2), "super_peak", "T+1_recovery", "jan2_recovery")
        for d_jan in range(3, 8):
            mark(dt.date(y, 1, d_jan), "commercial_gastro", "T0", "ny_holidays")
        mark(dt.date(y, 1, 9), "commercial_gastro", "T+1_dip", "post_ny_workday")

        for t0, tag in (
            (dt.date(y, 1, 25), "student_day"),
            (dt.date(y, 2, 14), "feb14"),
            (EASTER_DATES[y], "easter"),
            (dt.date(y, 9, 1), "sep1"),
            (dt.date(y, 10, 31), "halloween"),
            (_nth_weekday(y, 11, 4, -1), "black_friday"),
            (_nth_weekday(y, 11, 6, -1), "mothers_day"),
        ):
            mark(t0 - dt.timedelta(days=1), "commercial_gastro", "T-1", tag)
            mark(t0, "commercial_gastro", "T0", tag)
            if tag in {"feb14", "easter"}:
                mark(t0 + dt.timedelta(days=1), "commercial_gastro", "T+1_dip", tag)

        # Maslenitsa tracked separately via _is_maslenitsa so it boosts only pancakes
        # without overwriting Feb 21-22 (feb23 T-2/T-1) or inflating sushi sets.

        for t0, tag in (
            (dt.date(y, 5, 1), "may1"),
            (dt.date(y, 5, 2), "may_long"),
            (dt.date(y, 5, 3), "may_recovery"),
            (dt.date(y, 5, 9), "may9"),
            (dt.date(y, 5, 10), "may9_long"),
            (dt.date(y, 6, 12), "russia_day"),
            (dt.date(y, 7, 2), "vl_city_day"),
            (_nth_weekday(y, 7, 6, 2), "fisherman_day"),
            (_nth_weekday(y, 7, 6, -1), "navy_day"),
            (dt.date(y, 9, 4), "eef"),
            (dt.date(y, 9, 5), "eef"),
            (_nth_weekday(y, 9, 6, -1), "tiger_day"),
            (dt.date(y, 11, 4), "unity_day"),
        ):
            mark(t0, "local_city_outdoor", "T+1_recovery" if tag == "may_recovery" else "T0", tag)

    return tier_map, phase_map, tag_map


def build_dim_calendar(cfg: dict[str, Any], rng: np.random.Generator) -> pl.DataFrame:
    """Build 1096-day calendar table with holidays, Vladivostok payouts, and actual+forecast weather."""
    start = dt.date.fromisoformat(cfg["start_date"])
    end = dt.date.fromisoformat(cfg["end_date"])
    weather = (
        pl.read_parquet(WEATHER_PARQUET_PATH)
        .filter((pl.col("date") >= start) & (pl.col("date") <= end))
        .sort("date")
    )
    dates: list[dt.date] = weather["date"].to_list()
    date_set = set(dates)

    payout_weights: dict[dt.date, float] = {}
    shifted_fridays: set[dt.date] = set()
    major_payouts: list[dt.date] = []
    for y in (2024, 2025, 2026, 2027):
        for m in range(1, 13):
            for day_num, weight, is_major in PAYOUT_FLOW_SPECS:
                raw_d = dt.date(y, m, day_num)
                eff_d, was_fri = shift_payout_date(raw_d)
                if eff_d in date_set:
                    payout_weights[eff_d] = payout_weights.get(eff_d, 0.0) + weight
                    if is_major:
                        major_payouts.append(eff_d)
                        if was_fri or (raw_d.month == 1 and eff_d.month == 12):
                            shifted_fridays.add(eff_d)
    major_payouts = sorted(set(major_payouts))

    raw_payout = np.array([payout_weights.get(d, 0.0) + (0.05 if 10 <= d.day <= 20 else 0.0) for d in dates])
    decayed = raw_payout.copy()
    decayed[1:] += 0.55 * raw_payout[:-1]
    decayed[2:] += 0.25 * raw_payout[:-2]
    payout_index = np.clip(decayed / np.percentile(decayed, 98), 0.0, 1.0)

    tier_map, phase_map, tag_map = _build_holiday_maps(date_set)
    maslenitsa_days: set[dt.date] = set()
    for ms, me in MASLENITSA_RANGES.values():
        cur = ms
        while cur <= me:
            maslenitsa_days.add(cur)
            cur += dt.timedelta(days=1)
    wx = add_t_plus_1_forecast_noise(weather, cfg["weather_forecast_noise"], rng)

    rows = []
    for idx, day in enumerate(dates):
        dow = day.weekday()
        prior = [p for p in major_payouts if p <= day]
        days_since = (day - prior[-1]).days if prior else 15

        if (day.month == 12 and day.day >= 29) or (1 <= day.day <= 10):
            inc_win = "payday_main"
        elif 12 <= day.day <= 18:
            inc_win = "mid_lull"
        elif 19 <= day.day <= 25:
            inc_win = "advance"
        elif day.day >= 27:
            inc_win = "month_end_lean"
        else:
            inc_win = "neutral"

        op_ov = (
            "store_closed"
            if (day.month, day.day) == (1, 1)
            else ("no_evening_discount" if (day.month, day.day) == (12, 31) else "none")
        )
        p_val = float(wx["fc_precip"][idx])
        p_bucket = "dry" if p_val < 0.5 else ("drizzle_light" if p_val <= 15.0 else "heavy_storm")

        rows.append(
            {
                "date": day,
                "dow": dow,
                "is_weekend": is_rf_non_working(day),
                "is_working_day_transfer": (day in RF_WORKING_SATURDAYS) or (day in RF_EXTRA_OFF_DAYS),
                "holiday_tier": tier_map.get(day, "none"),
                "holiday_phase": phase_map.get(day, "none"),
                "_holiday_tag": tag_map.get(day, "none"),
                "_is_maslenitsa": day in maslenitsa_days,
                "op_override": op_ov,
                "income_window": inc_win,
                "payout_intensity_index": round(float(payout_index[idx]), 4),
                "is_shifted_payday_friday": (day in shifted_fridays)
                or ((day - dt.timedelta(days=1)) in shifted_fridays and dow == 5),
                "days_since_major_payout": int(days_since),
                "actual_apparent_temp_max": round(float(wx["actual_temp"][idx]), 2),
                "actual_precip_sum": round(float(wx["actual_precip"][idx]), 2),
                "actual_wind_max": round(float(wx["actual_wind"][idx]), 2),
                "actual_ice_snow_flag": bool(wx["actual_ice_snow"][idx]),
                "forecast_apparent_temp_max": round(float(wx["fc_temp"][idx]), 2),
                "forecast_temp_delta_7d": round(float(wx["fc_temp_delta_7d"][idx]), 2),
                "forecast_precip_bucket": p_bucket,
                "forecast_wind_gust_alert": bool(wx["fc_wind"][idx] > 15.0),
                "forecast_ice_snow_flag": bool(wx["fc_ice_snow"][idx]),
            }
        )
    return pl.DataFrame(rows)
