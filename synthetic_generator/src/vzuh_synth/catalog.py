"""SKU dimension builder: cost imputation, price tiers, thermal profiles, launch chronology."""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl

from vzuh_synth.config import CATALOG_PATH

# Launch dates from research/08-new-skus-and-smm.md.
# 4 new bowls (TG 11.11) and Kimchi/Kaktugi (TG 03.12) appear in the real Nov 2026 KKT dump,
# so their soft-launch dates are placed in Nov 2026 to preserve exact Nov 2026 reconciliation.
SKU_LAUNCH_DATES: dict[str, dt.date] = {
    "Блины с ветчиной и сыром": dt.date(2025, 12, 4),
    "Блины с лососем": dt.date(2025, 12, 4),
    "Боул с креветкой и киноа": dt.date(2025, 12, 4),
    "Набор Прайм": dt.date(2026, 2, 13),
    "Набор Лайк": dt.date(2026, 2, 13),
    "Калифорния Макс в тубусе": dt.date(2026, 4, 8),
    "Эби Сан в тубусе": dt.date(2026, 4, 8),
    "Филадельфия в кунжуте Прайм в тубусе": dt.date(2026, 4, 8),
    "Салат Цезарь с креветкой-темпура": dt.date(2026, 5, 1),
    "Боул с криспи-курицей спайси": dt.date(2026, 5, 1),
    "Кимчи Тяхан": dt.date(2026, 7, 30),
    "Вжух ролл с курицей": dt.date(2026, 8, 5),
    "Вжух ролл с лососем": dt.date(2026, 8, 5),
    "Чикен Кацу Карри на подушке из риса": dt.date(2026, 8, 6),
    "Тонкацу с картофельным пюре": dt.date(2026, 8, 6),
    "Набор Дзен": dt.date(2026, 8, 7),
    "Набор Лакшери": dt.date(2026, 8, 7),
    "Сэндвич с крабовой палочкой": dt.date(2026, 9, 25),
    "Набор запечённых Суши": dt.date(2026, 10, 19),
    "Острый Гребешок в тубусе": dt.date(2026, 10, 31),
    "Чикен Чиз в Тубусе": dt.date(2026, 10, 31),
    "Лосось Рэд в тубусе": dt.date(2026, 10, 31),
    "Боул с курицей терияки": dt.date(2026, 11, 1),
    "Боул с рваной говядиной": dt.date(2026, 11, 1),
    "Боул с лососем": dt.date(2026, 11, 1),
    "Боул с креветкой": dt.date(2026, 11, 1),
    "Кимчи": dt.date(2026, 11, 10),
    "Кактуги": dt.date(2026, 11, 10),
}

LAGGARD_NOVELTY_SKUS: set[str] = {
    "Кимчи Тяхан",
    "Набор запечённых Суши",
    "Острый Гребешок в тубусе",
}

HOT_ROLL_NAMES: set[str] = {
    "Набор запечённых Суши",
    "Горячий Краб",
    "Красная Магия Хот",
    "Ролл Горячий шиитаке",
    "Набор Рэд Хот",
}


def build_dim_sku() -> pl.DataFrame:
    """Build 77-SKU dimension table with imputed missing costs and calibration targets."""
    raw = pl.read_csv(CATALOG_PATH).sort(["dept", "subcat", "name"])
    subcat_med = (
        raw.filter(pl.col("margin_pct").is_not_null() & (pl.col("margin_pct") >= 45.0))
        .group_by("subcat")
        .agg(pl.col("margin_pct").median().alias("subcat_med_margin"))
    )
    dept_med = (
        raw.filter(pl.col("margin_pct").is_not_null() & (pl.col("margin_pct") >= 45.0))
        .group_by("dept")
        .agg(pl.col("margin_pct").median().alias("dept_med_margin"))
    )
    df = raw.join(subcat_med, on="subcat", how="left").join(dept_med, on="dept", how="left")

    rows = []
    for idx, row in enumerate(df.iter_rows(named=True), start=1):
        name = str(row["name"])
        dept = str(row["dept"])
        subcat = str(row["subcat"])
        price = float(row["unit_price_rub"])
        cost_raw = row["unit_cost_rub"]
        margin_raw = row["margin_pct"]
        med_margin = float(
            row["subcat_med_margin"] if row["subcat_med_margin"] is not None else row["dept_med_margin"]
        )

        cost_is_estimated = False
        if cost_raw is None or np.isnan(cost_raw):
            unit_cost = round(price * (1.0 - med_margin / 100.0), 2)
            cost_is_estimated = True
        elif margin_raw is not None and margin_raw < 45.0:
            clamped_margin = max(55.0, med_margin - 10.0)
            unit_cost = round(price * (1.0 - clamped_margin / 100.0), 2)
            cost_is_estimated = True
        else:
            unit_cost = round(float(cost_raw), 2)

        price_tier = (
            "premium_900+" if price >= 900.0 else ("mid_450_900" if price >= 450.0 else "base_under_450")
        )

        if subcat == "Супы":
            thermal = "hot_soup"
        elif subcat in {"Горячее и вок", "Бенто", "Завтраки"} or name in HOT_ROLL_NAMES:
            thermal = "hot_main_baked"
        elif subcat in {"Роллы в тубусе", "Сэндвичи"}:
            thermal = "walk_on_the_go"
        else:
            thermal = "cold_fresh"

        rows.append(
            {
                "sku_id": f"SKU_{idx:03d}",
                "dept": dept,
                "subcat": subcat,
                "name": name,
                "price_tier": price_tier,
                "sku_thermal_profile": thermal,
                "evening_discount_50": row["evening_discount_50"] == "Да",
                "unit_price_rub": round(price, 2),
                "unit_cost_rub": unit_cost,
                "cost_is_estimated": cost_is_estimated,
                "launch_date": SKU_LAUNCH_DATES.get(name, dt.date(2024, 1, 1)),
                "_nov_sales_qty": int(row["sales_qty"]),
                "_nov_revenue_rub": float(row["revenue_rub"]),
                "_nov_discount_rub": float(row["discount_rub"]),
                "_nov_wo_qty": int(row["wo_qty"]),
                "_nov_wo_cost_rub": float(row["wo_cost_rub"]),
            }
        )
    return pl.DataFrame(rows)
