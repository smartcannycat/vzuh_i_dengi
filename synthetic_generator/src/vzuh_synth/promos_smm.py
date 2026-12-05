"""Promo campaigns, cooldowns, subcategory cannibalization, and Telegram SMM event matrices."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import polars as pl

PROMO_TYPE_NAMES = np.array(["none", "price_cut_sku", "dish_of_day_30", "basket_threshold_gift"])
SMM_TYPE_NAMES = np.array(["none", "organic_mention", "new_sku_spotlight", "promo_or_giveaway"])


@dataclass(frozen=True)
class PromoSmmState:
    promo_type: np.ndarray  # (T, N) int8: 0..3
    promo_disc: np.ndarray  # (T, N) float64
    promo_cooldown: np.ndarray  # (T, N) bool
    cannib_promo: np.ndarray  # (T, N) bool
    smm_type: np.ndarray  # (T, N) int8: 0..3


def build_promo_and_smm(
    dates: list[dt.date],
    sku_df: pl.DataFrame,
    rng: np.random.Generator,
) -> PromoSmmState:
    """Build (T, N) promo and SMM matrices grounded in research/05 and research/08."""
    t_len = len(dates)
    n_sku = sku_df.height
    date_to_idx = {d: i for i, d in enumerate(dates)}
    names = sku_df["name"].to_list()
    subcats = sku_df["subcat"].to_list()
    depts = sku_df["dept"].to_list()
    launches = sku_df["launch_date"].to_list()

    promo_type = np.zeros((t_len, n_sku), dtype=np.int8)
    promo_disc = np.zeros((t_len, n_sku), dtype=np.float64)
    promo_cooldown = np.zeros((t_len, n_sku), dtype=np.bool_)
    cannib_promo = np.zeros((t_len, n_sku), dtype=np.bool_)
    smm_type = np.zeros((t_len, n_sku), dtype=np.int8)

    def apply_sku_promo(sku_name: str, start: dt.date, end: dt.date, disc: float, ptype: int = 1) -> None:
        if sku_name not in names:
            return
        j = names.index(sku_name)
        sc = subcats[j]
        cur = start
        while cur <= end:
            if cur in date_to_idx:
                ti = date_to_idx[cur]
                promo_type[ti, j] = ptype
                promo_disc[ti, j] = disc
                for k in range(n_sku):
                    if k != j and subcats[k] == sc:
                        cannib_promo[ti, k] = True
            cur += dt.timedelta(days=1)
        # Inclusive duration >= 10 days (e.g. 8..17 = 10 days) triggers 5-day post-promo cooldown
        if (end - start).days + 1 >= 10:
            for cd in range(1, 6):
                d_cd = end + dt.timedelta(days=cd)
                if d_cd in date_to_idx:
                    promo_cooldown[date_to_idx[d_cd], j] = True

    rotating_promo_sets = ["Сет Жара", "Набор Супер", "Набор Дай Пять", "Набор Море"]
    for y in (2024, 2025, 2026):
        apply_sku_promo("Суп Том ям с курицей", dt.date(y, 4, 15), dt.date(y, 5, 31), 0.25)
        apply_sku_promo("Удон с курицей", dt.date(y, 7, 1), dt.date(y, 7, 31), 0.18)
        apply_sku_promo("Суп Том ям с курицей", dt.date(y, 11, 16), dt.date(y, 11, 30), 0.25)
        # Monthly 10-day promo rotation across Sets (research/05: rotating promo sets, not 350d constant)
        for m in range(1, 13):
            set_name = "Сет Жара" if m == 11 else rotating_promo_sets[(y + m) % len(rotating_promo_sets)]
            apply_sku_promo(set_name, dt.date(y, m, 8), dt.date(y, m, 17), 0.20)

        for p_start, p_end in (
            (dt.date(y, 4, 18), dt.date(y, 4, 30)),
            (dt.date(y, 10, 10), dt.date(y, 10, 20)),
        ):
            cur = p_start
            while cur <= p_end:
                if cur in date_to_idx:
                    ti = date_to_idx[cur]
                    mask_none = promo_type[ti] == 0
                    promo_type[ti, mask_none] = 3
                cur += dt.timedelta(days=1)

    # Periodic "Блюдо дня -30%" on 1 rotating FACTORY SKU ~2x/week
    factory_idxs = [j for j in range(n_sku) if depts[j] == "FACTORY"]
    for ti, day in enumerate(dates):
        if day.weekday() in (1, 3) and rng.random() < 0.7:
            active_fac = [j for j in factory_idxs if launches[j] <= day and promo_type[ti, j] == 0]
            if active_fac:
                j = int(rng.choice(active_fac))
                promo_type[ti, j] = 2
                promo_disc[ti, j] = 0.30

    # SMM spotlights for new SKU launches (T0, T+1, T+2, T+7)
    for j, l_date in enumerate(launches):
        if l_date > dt.date(2024, 1, 1):
            for offset in (0, 1, 2, 7):
                d_ev = l_date + dt.timedelta(days=offset)
                if d_ev in date_to_idx:
                    smm_type[date_to_idx[d_ev], j] = 2

    # Regular Telegram rhythm (Mon/Thu/Fri mostly)
    for ti, day in enumerate(dates):
        post_prob = 0.55 if day.weekday() in (0, 3, 4) else 0.15
        if rng.random() < post_prob:
            active_skus = [j for j in range(n_sku) if launches[j] <= day]
            if not active_skus:
                continue
            j = int(rng.choice(active_skus))
            ev = 3 if rng.random() < 0.25 else 1
            for offset in (0, 1):
                if ti + offset < t_len and smm_type[ti + offset, j] == 0:
                    smm_type[ti + offset, j] = ev

    # Zero out all marketing events on 01.01 (store_closed)
    for ti, day in enumerate(dates):
        if (day.month, day.day) == (1, 1):
            promo_type[ti, :] = 0
            promo_disc[ti, :] = 0.0
            promo_cooldown[ti, :] = False
            cannib_promo[ti, :] = False
            smm_type[ti, :] = 0

    return PromoSmmState(
        promo_type=promo_type,
        promo_disc=promo_disc,
        promo_cooldown=promo_cooldown,
        cannib_promo=cannib_promo,
        smm_type=smm_type,
    )
