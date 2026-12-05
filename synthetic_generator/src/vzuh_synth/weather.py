"""Open-Meteo weather fetcher (Vladivostok, Tukhachevskogo 31) and T+1 forecast noise."""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import polars as pl
import requests

from vzuh_synth.config import RAW_DATA_DIR, WEATHER_CSV_PATH, WEATHER_PARQUET_PATH

LAT = 43.155851
LON = 131.932107
TIMEZONE = "Asia/Vladivostok"
START_DATE = dt.date(2024, 1, 1)
END_DATE = dt.date(2026, 12, 31)

DAILY_VARS = [
    "apparent_temperature_max",
    "apparent_temperature_min",
    "precipitation_sum",
    "rain_sum",
    "snowfall_sum",
    "wind_speed_10m_max",
    "weather_code",
]


def _fetch_archive(start: dt.date, end: dt.date) -> pl.DataFrame:
    resp = requests.get(
        "https://archive-api.open-meteo.com/v1/archive",
        params={
            "latitude": LAT,
            "longitude": LON,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "daily": ",".join(DAILY_VARS),
            "wind_speed_unit": "ms",
            "timezone": TIMEZONE,
        },
        timeout=60,
    )
    resp.raise_for_status()
    return (
        pl.DataFrame(resp.json()["daily"])
        .with_columns(
            pl.col("time").str.to_date("%Y-%m-%d").alias("date"),
            pl.lit("open_meteo_archive").alias("weather_source"),
        )
        .drop("time")
    )


def _fetch_recent_forecast() -> pl.DataFrame | None:
    try:
        resp = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": LAT,
                "longitude": LON,
                "past_days": 14,
                "forecast_days": 16,
                "daily": ",".join(DAILY_VARS),
                "wind_speed_unit": "ms",
                "timezone": TIMEZONE,
            },
            timeout=30,
        )
        resp.raise_for_status()
        return (
            pl.DataFrame(resp.json()["daily"])
            .with_columns(
                pl.col("time").str.to_date("%Y-%m-%d").alias("date"),
                pl.lit("open_meteo_forecast_api").alias("weather_source"),
            )
            .drop("time")
        )
    except Exception:
        return None


def fetch_and_cache_weather() -> pl.DataFrame:
    """Download Vladivostok 2024-2026 daily weather and cache to data/raw/."""
    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    candidate_end = min(END_DATE, dt.date.today() - dt.timedelta(days=5))
    archive_df: pl.DataFrame | None = None

    for try_end in [candidate_end, dt.date(2026, 4, 15), dt.date(2026, 3, 15), dt.date(2025, 12, 31)]:
        if try_end < START_DATE:
            continue
        try:
            archive_df = _fetch_archive(START_DATE, try_end)
            break
        except requests.HTTPError:
            continue

    if archive_df is None:
        raise RuntimeError("Failed to fetch Open-Meteo archive data.")

    archive_df = archive_df.filter(pl.col("apparent_temperature_max").is_not_null())
    max_arch_date: dt.date = archive_df["date"].max()  # type: ignore[assignment]
    frames = [archive_df]

    if max_arch_date < END_DATE:
        fc_df = _fetch_recent_forecast()
        if fc_df is not None:
            fc_df = fc_df.filter(
                (pl.col("date") > max_arch_date)
                & (pl.col("date") <= END_DATE)
                & pl.col("apparent_temperature_max").is_not_null()
            )
            if fc_df.height > 0:
                frames.append(fc_df)

    combined = pl.concat(frames, how="vertical_relaxed").unique(subset=["date"], keep="first").sort("date")
    full_dates = pl.DataFrame({"date": pl.date_range(START_DATE, END_DATE, "1d", eager=True)})
    missing = full_dates.join(combined.select("date"), on="date", how="anti")

    if missing.height > 0:
        arch_lookup = (
            archive_df.with_columns(pl.col("date").dt.month().alias("m"), pl.col("date").dt.day().alias("d"))
            .sort("date", descending=True)
            .unique(subset=["m", "d"], keep="first")
            .drop(["date", "weather_source"])
        )
        filled = (
            missing.with_columns(pl.col("date").dt.month().alias("m"), pl.col("date").dt.day().alias("d"))
            .join(arch_lookup, on=["m", "d"], how="left")
            .drop(["m", "d"])
            .with_columns(pl.lit("vladivostok_prior_year_real_fill").alias("weather_source"))
        )
        cols = ["date", *DAILY_VARS, "weather_source"]
        combined = pl.concat([combined.select(cols), filled.select(cols)], how="vertical_relaxed").sort(
            "date"
        )

    combined = combined.select(["date", *DAILY_VARS, "weather_source"])
    combined.write_parquet(WEATHER_PARQUET_PATH)
    combined.write_csv(WEATHER_CSV_PATH)
    return combined


def add_t_plus_1_forecast_noise(
    weather: pl.DataFrame,
    wx_noise: dict[str, Any],
    rng: np.random.Generator,
) -> dict[str, np.ndarray]:
    """Generate realistic 24-hour T+1 forecast streams from actual Open-Meteo archive."""
    n_days = weather.height
    actual_temp = weather["apparent_temperature_max"].to_numpy().astype(np.float64)
    actual_precip = weather["precipitation_sum"].to_numpy().astype(np.float64)
    actual_snow = weather["snowfall_sum"].to_numpy().astype(np.float64)
    actual_wind = weather["wind_speed_10m_max"].to_numpy().astype(np.float64)
    actual_ice_snow = (actual_snow >= 0.5) | ((actual_precip >= 1.0) & (actual_temp <= 1.0))

    fc_temp = actual_temp + rng.normal(0.0, wx_noise["temp_sigma_c"], size=n_days)
    fc_wind = np.clip(actual_wind + rng.normal(0.0, wx_noise["wind_sigma_ms"], size=n_days), 0.0, None)
    fc_precip = actual_precip * np.clip(
        1.0 + rng.normal(0.0, wx_noise["precip_mult_sigma"], size=n_days), 0.2, 2.0
    )

    miss_mask = (actual_precip > 0.5) & (rng.random(n_days) < wx_noise["precip_miss_prob"])
    false_mask = (actual_precip <= 0.5) & (rng.random(n_days) < wx_noise["precip_false_alarm_prob"])
    fc_precip[miss_mask] = 0.0
    fc_precip[false_mask] = rng.uniform(1.0, 6.0, size=int(false_mask.sum()))
    fc_ice_snow = ((actual_snow >= 0.5) & ~miss_mask) | ((fc_precip >= 1.0) & (fc_temp <= 1.0))

    fc_temp_delta_7d = np.zeros(n_days, dtype=np.float64)
    for idx in range(1, n_days):
        fc_temp_delta_7d[idx] = fc_temp[idx] - actual_temp[max(0, idx - 7) : idx].mean()

    return {
        "actual_temp": actual_temp,
        "actual_precip": actual_precip,
        "actual_wind": actual_wind,
        "actual_ice_snow": actual_ice_snow,
        "fc_temp": fc_temp,
        "fc_wind": fc_wind,
        "fc_precip": fc_precip,
        "fc_ice_snow": fc_ice_snow,
        "fc_temp_delta_7d": fc_temp_delta_7d,
    }
