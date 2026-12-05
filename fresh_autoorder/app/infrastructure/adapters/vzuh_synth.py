"""Adapter for loading vzuh-synth Parquet/CSV exports without modifying them."""

from __future__ import annotations

import csv
import datetime as dt
import statistics
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.core.errors import InvalidConfigurationError, LeakageAttemptError
from app.domain.economics import rub_to_kopecks
from app.domain.entities import (
    BranchProfile,
    CalendarRecord,
    CanonicalDataset,
    DailyFactRecord,
    SkuEconomics,
)
from app.dq.gates import FORBIDDEN_COLUMNS

_CALENDAR_ACTUAL_COLS: frozenset[str] = frozenset(
    {
        "actual_apparent_temp_max",
        "actual_precip_sum",
        "actual_wind_max",
        "actual_ice_snow_flag",
    }
)

_HOT_ROLL_NAMES: frozenset[str] = frozenset(
    {
        "Набор запечённых Суши",
        "Горячий Краб",
        "Красная Магия Хот",
        "Ролл Горячий шиитаке",
        "Набор Рэд Хот",
    }
)

COLD_START_MIN_HISTORY_DAYS = 14


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    raw = str(val).strip().lower()
    if raw in {"true", "1", "yes", "да"}:
        return True
    if raw in {"false", "0", "no", "нет"}:
        return False
    raise InvalidConfigurationError(f"Cannot parse boolean value: {val!r}")


def _to_date(val: Any) -> dt.date:
    if isinstance(val, dt.date) and not isinstance(val, dt.datetime):
        return val
    return dt.date.fromisoformat(str(val).strip())


def _to_int_or_sentinel(val: Any, sentinel: int = -1) -> int:
    if val is None:
        return sentinel
    raw = str(val).strip()
    if raw == "" or raw.lower() in {"null", "none", "nan"}:
        return sentinel
    try:
        return int(float(raw))
    except ValueError:
        return sentinel


def _to_opt_float(val: Any) -> float | None:
    if val is None:
        return None
    raw = str(val).strip()
    if raw == "" or raw.lower() in {"null", "none", "nan"}:
        return None
    return float(raw)


def _read_table(base_dir: Path, stem: str) -> tuple[list[str], list[dict[str, Any]]]:
    parquet_path = base_dir / f"{stem}.parquet"
    csv_path = base_dir / f"{stem}.csv"
    if parquet_path.exists():
        try:
            import polars as pl  # type: ignore[import-not-found]

            df = pl.read_parquet(parquet_path)
            return list(df.columns), df.to_dicts()
        except ImportError:
            pass
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            cols = list(reader.fieldnames or [])
            return cols, list(reader)
    raise FileNotFoundError(
        f"Neither {parquet_path.name} nor {csv_path.name} found in {base_dir}"
    )


def _assert_no_forbidden_columns(
    columns: list[str], *, table_name: str, allow_calendar_actuals: bool = False
) -> None:
    for col in columns:
        if allow_calendar_actuals and col in _CALENDAR_ACTUAL_COLS:
            continue
        if col in FORBIDDEN_COLUMNS or col.startswith(("actual_", "true_")):
            raise LeakageAttemptError(
                f"Forbidden column '{col}' detected in '{table_name}'",
                details={"table": table_name, "column": col},
            )


def load_sku_catalog_csv(
    catalog_path: Path,
    branch: BranchProfile,
    *,
    dish_routes: Mapping[str, str] | None = None,
) -> dict[str, SkuEconomics]:
    """Load raw data/sku_catalog_v1.csv with category median cost imputation."""
    with catalog_path.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))

    raw_rows.sort(key=lambda r: (r["dept"], r["subcat"], r["name"]))
    subcat_margins: dict[str, list[float]] = {}
    dept_margins: dict[str, list[float]] = {}
    for row in raw_rows:
        m_val = _to_opt_float(row.get("margin_pct"))
        if m_val is not None and m_val >= 45.0:
            subcat_margins.setdefault(row["subcat"], []).append(m_val)
            dept_margins.setdefault(row["dept"], []).append(m_val)

    skus: dict[str, SkuEconomics] = {}
    for idx, row in enumerate(raw_rows, start=1):
        sku_id = f"SKU_{idx:03d}"
        name = row["name"].strip()
        dept = row["dept"].strip()
        subcat = row["subcat"].strip()
        price = float(row["unit_price_rub"])
        cost_raw = _to_opt_float(row.get("unit_cost_rub"))
        margin_raw = _to_opt_float(row.get("margin_pct"))

        if subcat in subcat_margins:
            med_margin = statistics.median(subcat_margins[subcat])
        else:
            med_margin = statistics.median(dept_margins[dept])

        cost_estimated = False
        if cost_raw is None:
            unit_cost = round(price * (1.0 - med_margin / 100.0), 2)
            cost_estimated = True
        elif margin_raw is not None and margin_raw < 45.0:
            clamped = max(55.0, med_margin - 10.0)
            unit_cost = round(price * (1.0 - clamped / 100.0), 2)
            cost_estimated = True
        else:
            unit_cost = round(cost_raw, 2)

        tier = (
            "premium_900+"
            if price >= 900.0
            else ("mid_450_900" if price >= 450.0 else "base_under_450")
        )
        if subcat == "Супы":
            thermal = "hot_soup"
        elif (
            subcat in {"Горячее и вок", "Бенто", "Завтраки"}
            or name in _HOT_ROLL_NAMES
        ):
            thermal = "hot_main_baked"
        elif subcat in {"Роллы в тубусе", "Сэндвичи"}:
            thermal = "walk_on_the_go"
        else:
            thermal = "cold_fresh"

        workshop_id = dish_routes.get(sku_id, dept) if dish_routes else dept
        skus[sku_id] = SkuEconomics(
            sku_id=sku_id,
            workshop_id=workshop_id,
            subcat=subcat,
            name=name,
            price_tier=tier,
            sku_thermal_profile=thermal,
            evening_discount_50=(row["evening_discount_50"].strip() == "Да"),
            price_kopecks=rub_to_kopecks(round(price, 2)),
            cost_kopecks=rub_to_kopecks(unit_cost),
            cost_is_estimated=cost_estimated,
            launch_date=dt.date(2024, 1, 1),
            popular=(name in branch.popular_sku_names),
        )
    return skus


class VzuhSynthAdapter:
    """Loads vzuh-synth scenario tables into a leakage-free CanonicalDataset."""

    def load(
        self,
        source_dir: Path,
        branch: BranchProfile,
        *,
        data_version: str | None = None,
        dish_routes: Mapping[str, str] | None = None,
        delivery_date: dt.date | None = None,
    ) -> CanonicalDataset:
        """Load dim_sku, dim_calendar_features, and fact_daily_1c from source_dir."""
        sku_cols, sku_rows = _read_table(source_dir, "dim_sku")
        _assert_no_forbidden_columns(sku_cols, table_name="dim_sku")

        cal_cols, cal_rows = _read_table(source_dir, "dim_calendar_features")
        _assert_no_forbidden_columns(
            cal_cols, table_name="dim_calendar_features", allow_calendar_actuals=True
        )

        fact_cols, fact_rows = _read_table(source_dir, "fact_daily_1c")
        _assert_no_forbidden_columns(fact_cols, table_name="fact_daily_1c")

        min_lt = min(
            (w.lead_time_days for w in branch.workshops.values()), default=1
        )
        calendar: dict[dt.date, CalendarRecord] = {}
        for row in cal_rows:
            # Drop actual_* columns and raw forecast_temp_delta_7d (recomputed later).
            day = _to_date(row["date"])
            calendar[day] = CalendarRecord(
                date=day,
                dow=int(row["dow"]),
                is_weekend=_to_bool(row["is_weekend"]),
                is_working_day_transfer=_to_bool(row["is_working_day_transfer"]),
                holiday_tier=str(row["holiday_tier"]),
                holiday_phase=str(row["holiday_phase"]),
                op_override=str(row["op_override"]),
                income_window=str(row["income_window"]),
                payout_intensity_index=float(row["payout_intensity_index"]),
                is_shifted_payday_friday=_to_bool(row["is_shifted_payday_friday"]),
                days_since_major_payout=int(row["days_since_major_payout"]),
                forecast_apparent_temp_max=float(row["forecast_apparent_temp_max"]),
                forecast_precip_bucket=str(row["forecast_precip_bucket"]),
                forecast_wind_gust_alert=_to_bool(row["forecast_wind_gust_alert"]),
                forecast_ice_snow_flag=_to_bool(row["forecast_ice_snow_flag"]),
                forecast_issued_date=day - dt.timedelta(days=min_lt),
            )

        max_obs_date = max(calendar.keys(), default=dt.date(2026, 12, 31))
        ref_date = delivery_date or max_obs_date

        skus: dict[str, SkuEconomics] = {}
        for row in sku_rows:
            name = str(row["name"])
            sku_id = str(row["sku_id"])
            dept = str(row["dept"])
            workshop_id = dish_routes.get(sku_id, dept) if dish_routes else dept
            launch_date = _to_date(row["launch_date"])
            history_days = (ref_date - launch_date).days
            skus[sku_id] = SkuEconomics(
                sku_id=sku_id,
                workshop_id=workshop_id,
                subcat=str(row["subcat"]),
                name=name,
                price_tier=str(row["price_tier"]),
                sku_thermal_profile=str(row["sku_thermal_profile"]),
                evening_discount_50=_to_bool(row["evening_discount_50"]),
                price_kopecks=rub_to_kopecks(float(row["unit_price_rub"])),
                cost_kopecks=rub_to_kopecks(float(row["unit_cost_rub"])),
                cost_is_estimated=_to_bool(row["cost_is_estimated"]),
                launch_date=launch_date,
                popular=(name in branch.popular_sku_names),
                availability_known=(history_days >= COLD_START_MIN_HISTORY_DAYS),
            )

        facts: list[DailyFactRecord] = []
        for row in fact_rows:
            day = _to_date(row["date"])
            cal = calendar.get(day)
            op_ov = cal.op_override if cal is not None else "none"
            q_full = _to_int_or_sentinel(row.get("qty_full_price"))
            q_promo = _to_int_or_sentinel(row.get("qty_promo"))
            q_day = -1 if (q_full < 0 or q_promo < 0) else (q_full + q_promo)
            reason = str(row.get("writeoff_reason_code") or "EXPIRED").strip()
            facts.append(
                DailyFactRecord(
                    date=day,
                    sku_id=str(row["sku_id"]),
                    branch_id=branch.branch_id,
                    store_open=(op_ov != "store_closed"),
                    op_override=op_ov,
                    sku_age_days=int(row["sku_age_days"]),
                    novelty_phase=str(row["novelty_phase"]),
                    new_competitors_in_subcat=int(row["new_competitors_in_subcat"]),
                    promo_type=str(row["promo_type"]),
                    promo_discount_pct=float(row["promo_discount_pct"]),
                    promo_cooldown=_to_bool(row["promo_cooldown"]),
                    cannibalization_group_promo=_to_bool(
                        row["cannibalization_group_promo"]
                    ),
                    smm_event_type=str(row["smm_event_type"]),
                    qty_ordered=_to_int_or_sentinel(row.get("qty_ordered")),
                    qty_received=_to_int_or_sentinel(row.get("qty_received")),
                    discrepancy=int(row.get("discrepancy") or 0),
                    delivery_delay_min=int(row.get("delivery_delay_min") or 0),
                    qty_full_price=q_full,
                    qty_promo=q_promo,
                    qty_sold_daytime=q_day,
                    qty_markdown_50=_to_int_or_sentinel(row.get("qty_markdown_50")),
                    revenue_kopecks=rub_to_kopecks(float(row["revenue_rub"])),
                    loyalty_discount_kopecks=rub_to_kopecks(
                        float(row["loyalty_discount_rub"])
                    ),
                    discount_kopecks=rub_to_kopecks(float(row["discount_rub"])),
                    qty_writeoff=_to_int_or_sentinel(row.get("qty_writeoff")),
                    cost_writeoff_kopecks=rub_to_kopecks(
                        float(row["cost_writeoff_rub"])
                    ),
                    is_stockout=_to_bool(row["is_stockout"]),
                    last_sale_hour=_to_opt_float(row.get("last_sale_hour")),
                    writeoff_reason_code=reason or "EXPIRED",
                )
            )

        version = data_version or f"vzuh-synth-{source_dir.name}"
        return CanonicalDataset(
            branch=branch,
            skus=skus,
            calendar=calendar,
            facts=tuple(facts),
            source_name="vzuh_synth",
            data_version=version,
        )
