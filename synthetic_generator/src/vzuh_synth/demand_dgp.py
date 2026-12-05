"""Latent demand DGP: RetailSynth SKU heterogeneity, normalized Z_t shock, V2 multipliers."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

import numpy as np
import polars as pl

from vzuh_synth.catalog import LAGGARD_NOVELTY_SKUS
from vzuh_synth.promos_smm import PromoSmmState


@dataclass(frozen=True)
class DemandContext:
    active_mask: np.ndarray  # (T, N) bool
    sku_age_days: np.ndarray  # (T, N) int32
    new_comp_in_subcat: np.ndarray  # (T, N) int16
    mult_ex_ante: np.ndarray  # (T, N) float64 observable expected multiplier (NO Z_t)
    mult: np.ndarray  # (T, N) float64 realized multiplier (with Z_store * Z_dept)
    z_store: np.ndarray  # (T,) float64 shared latent store-day shock
    z_var: float  # Var(Z_store * Z_dept) for Ex-Ante Oracle variance
    super_peak_sets_mask: np.ndarray  # (T, N) bool for AS-IS partial human anticipation of 31.12/08.03/23.02


def build_demand_context(
    cfg: dict[str, Any],
    sku_df: pl.DataFrame,
    cal_df: pl.DataFrame,
    promo_smm: PromoSmmState,
    rng: np.random.Generator,
) -> DemandContext:
    """Compute active masks, ex-ante expected multipliers, and realized latent demand multipliers."""
    dates: list[dt.date] = cal_df["date"].to_list()
    t_len = len(dates)
    n_sku = sku_df.height

    launches = sku_df["launch_date"].to_list()
    subcats = sku_df["subcat"].to_list()
    depts = sku_df["dept"].to_list()
    names = sku_df["name"].to_list()
    price_tiers = sku_df["price_tier"].to_list()
    thermals = sku_df["sku_thermal_profile"].to_list()

    active_mask = np.zeros((t_len, n_sku), dtype=np.bool_)
    sku_age_days = np.zeros((t_len, n_sku), dtype=np.int32)
    new_comp = np.zeros((t_len, n_sku), dtype=np.int16)
    super_peak_sets_mask = np.zeros((t_len, n_sku), dtype=np.bool_)

    for j, l_d in enumerate(launches):
        for ti, day in enumerate(dates):
            if day >= l_d:
                active_mask[ti, j] = True
                sku_age_days[ti, j] = (day - l_d).days + 1

    for ti, day in enumerate(dates):
        for j in range(n_sku):
            cnt = 0
            for k in range(n_sku):
                if k != j and subcats[k] == subcats[j] and launches[k] > dt.date(2024, 1, 1):
                    age_k = (day - launches[k]).days
                    if 0 <= age_k <= 21:
                        cnt += 1
            new_comp[ti, j] = cnt

    het_sigma = float(cfg["sku_heterogeneity_sigma"])
    zero_prob = float(cfg["secondary_zero_response_prob"])
    v2_scale = float(cfg["v2_amplitude_scale"])

    eta_hol = np.clip(rng.normal(1.0, het_sigma, size=n_sku), 0.2, 1.8)
    eta_pay = np.clip(rng.normal(1.0, het_sigma, size=n_sku), 0.0, 1.8)
    eta_wx = np.clip(rng.normal(1.0, het_sigma, size=n_sku), 0.0, 1.8)
    eta_smm = np.clip(rng.normal(1.0, het_sigma, size=n_sku), 0.0, 1.8)
    eta_wx[rng.random(n_sku) < zero_prob] = 0.0
    eta_smm[rng.random(n_sku) < zero_prob] = 0.0

    smm_org_active = rng.random((t_len, n_sku)) >= float(cfg["promo_smm_effects"]["smm_organic_zero_prob"])

    # Normalized LogNormal shocks so E[Z_store] == E[Z_dept] == 1.0
    s_store = float(cfg["latent_traffic_sigma"])
    s_dept = float(cfg["dept_shock_sigma"])
    z_store = np.exp(rng.normal(-0.5 * s_store * s_store, s_store, size=t_len))
    z_togo = np.exp(rng.normal(-0.5 * s_dept * s_dept, s_dept, size=t_len))
    z_fac = np.exp(rng.normal(-0.5 * s_dept * s_dept, s_dept, size=t_len))
    z_var = float(np.exp(s_store * s_store + s_dept * s_dept) - 1.0)

    dow_arr = cal_df["dow"].to_numpy()
    hol_tier = cal_df["holiday_tier"].to_list()
    hol_phase = cal_df["holiday_phase"].to_list()
    is_maslenitsa = cal_df["_is_maslenitsa"].to_numpy()
    inc_win = cal_df["income_window"].to_list()
    payout_idx = cal_df["payout_intensity_index"].to_numpy()
    shifted_fri = cal_df["is_shifted_payday_friday"].to_numpy()
    act_temp = cal_df["actual_apparent_temp_max"].to_numpy()
    act_precip = cal_df["actual_precip_sum"].to_numpy()
    act_wind = cal_df["actual_wind_max"].to_numpy()
    act_ice = cal_df["actual_ice_snow_flag"].to_numpy()

    act_temp_delta = np.zeros(t_len, dtype=np.float64)
    for ti in range(1, t_len):
        act_temp_delta[ti] = act_temp[ti] - act_temp[max(0, ti - 7) : ti].mean()

    dow_togo = cfg["dow_multipliers"]["TO_GO"]
    dow_fac = cfg["dow_multipliers"]["FACTORY"]
    he = cfg["holiday_effects"]
    pe = cfg["payday_effects"]
    we = cfg["weather_effects"]
    pse = cfg["promo_smm_effects"]

    ref_idx = (dt.date(2026, 11, 15) - dates[0]).days
    yoy = float(cfg["organic_growth_yoy"])
    seas_amp = float(cfg["seasonal_amplitude"])

    mult_ex_ante = np.ones((t_len, n_sku), dtype=np.float64)
    mult = np.ones((t_len, n_sku), dtype=np.float64)
    for ti, day in enumerate(dates):
        g_trend = (1.0 + yoy) ** ((ti - ref_idx) / 365.25)
        g_seas = 1.0 + seas_amp * np.cos(2.0 * np.pi * (day.timetuple().tm_yday - 330) / 365.25)
        ht, hp = hol_tier[ti], hol_phase[ti]
        masl = bool(is_maslenitsa[ti])
        iw, p_idx, is_sf = inc_win[ti], float(payout_idx[ti]), bool(shifted_fri[ti])

        wx_tr = 0.0
        if act_precip[ti] > 15.0:
            wx_tr += we["heavy_storm_traffic_adj"]
        elif act_precip[ti] >= 0.5:
            wx_tr += we["drizzle_traffic_adj"]
        if act_ice[ti]:
            wx_tr += we["ice_snow_traffic_adj"]
        if act_wind[ti] > 15.0:
            wx_tr += we["wind_gust_traffic_adj"]

        for j in range(n_sku):
            if not active_mask[ti, j]:
                continue
            dept, sc, pt, th, nm = depts[j], subcats[j], price_tiers[j], thermals[j], names[j]
            m_dow = dow_togo[dow_arr[ti]] if dept == "TO_GO" else dow_fac[dow_arr[ti]]

            if ht == "super_peak" and hp in {"T0", "T-1"} and sc == "Сеты и наборы":
                super_peak_sets_mask[ti, j] = True

            dh = _holiday_delta(ht, hp, masl, dept, sc, th, nm, he)
            m_cal = max(0.35, 1.0 + v2_scale * eta_hol[j] * dh)

            # Blend income_window with smooth payout_intensity_index (T0..T+2 decay)
            base_dp = pe[pt][iw] if iw != "neutral" else 0.0
            pulse_dp = (
                0.06 * (p_idx - 0.35)
                if pt == "premium_900+"
                else (0.025 * (p_idx - 0.35) if pt == "mid_450_900" else 0.0)
            )
            dp = base_dp + pulse_dp + (pe[pt]["shifted_friday_bonus"] if is_sf else 0.0)
            m_pay = max(0.55, 1.0 + v2_scale * eta_pay[j] * dp)

            dw = wx_tr + _weather_thermal_delta(act_temp[ti], act_temp_delta[ti], th, we)
            m_wx = max(0.45, 1.0 + v2_scale * eta_wx[j] * dw)

            # Direct price elasticity (V1) is unscaled by v2_scale; V2 SMM/cooldown/cannib scale with v2_scale
            m_ps = _promo_smm_multiplier(
                ti,
                j,
                day,
                launches[j],
                promo_smm,
                new_comp[ti, j],
                smm_org_active[ti, j],
                eta_smm[j],
                v2_scale,
                pse,
            )

            m_nov = _novelty_multiplier(launches[j], int(sku_age_days[ti, j]), nm, v2_scale, pse)
            ex_ante = g_trend * g_seas * m_dow * m_cal * m_pay * m_wx * m_ps * m_nov
            z_d = z_togo[ti] if dept == "TO_GO" else z_fac[ti]
            mult_ex_ante[ti, j] = ex_ante
            mult[ti, j] = ex_ante * z_store[ti] * z_d

    return DemandContext(
        active_mask=active_mask,
        sku_age_days=sku_age_days,
        new_comp_in_subcat=new_comp,
        mult_ex_ante=mult_ex_ante,
        mult=mult,
        z_store=z_store,
        z_var=z_var,
        super_peak_sets_mask=super_peak_sets_mask,
    )


def _holiday_delta(
    ht: str, hp: str, is_maslenitsa: bool, dept: str, sc: str, th: str, nm: str, he: dict[str, Any]
) -> float:
    # Maslenitsa boosts pancakes independently, even when overlapping Feb 21-22 (feb23 T-2/T-1)
    if is_maslenitsa and "Блины" in nm:
        return float(he["maslenitsa_bliny"])
    if ht == "super_peak":
        if hp == "T0":
            if sc == "Сеты и наборы":
                return float(he["super_peak_t0_sets"])
            if sc == "Роллы в тубусе":
                return float(he["super_peak_t0_tubes"])
            if dept == "TO_GO":
                return float(he["super_peak_t0_rolls"])
            if sc == "Завтраки":
                return float(he["super_peak_t0_breakfasts"])
            if sc in {"Салаты", "Боулы", "Поке", "Сэндвичи"}:
                return float(he["super_peak_t0_factory_fresh"])
            return float(he["super_peak_t0_factory_hot"])
        if hp == "T-1" and sc == "Сеты и наборы":
            return float(he["super_peak_t_minus_1_sets"])
        if hp == "T-2" and sc == "Сеты и наборы":
            return float(he["super_peak_t_minus_2_sets"])
        if hp == "T+1_dip":
            if sc == "Сеты и наборы":
                return float(he["super_peak_t_plus_1_dip_sets"])
            return float(he["super_peak_t_plus_1_dip_rolls"]) if dept == "TO_GO" else 0.0
        if hp == "T+1_recovery":
            if th == "hot_soup":
                return float(he["recovery_jan2_soups"])
            if th == "hot_main_baked":
                return float(he["recovery_jan2_hot"])
            if sc == "Сеты и наборы":
                return float(he["recovery_jan2_sets"])
    elif ht == "commercial_gastro":
        if hp in {"T0", "T-1"}:
            if sc == "Сеты и наборы":
                return float(he["commercial_sets"])
            return float(he["commercial_rolls"]) if dept == "TO_GO" else 0.0
        if hp == "T+1_dip" and sc == "Сеты и наборы":
            return float(he["super_peak_t_plus_1_dip_sets"]) * 0.6
    elif ht == "local_city_outdoor":
        return float(he["local_city_sets"]) if dept == "TO_GO" else float(he["local_city_factory"])
    return 0.0


def _weather_thermal_delta(temp: float, temp_delta: float, th: str, we: dict[str, Any]) -> float:
    dw = 0.0
    if temp < 5.0:
        if th == "hot_soup":
            dw += float(we["cold_soup_boost"])
        elif th == "hot_main_baked":
            dw += float(we["cold_hot_main_boost"])
        elif th == "walk_on_the_go":
            dw += float(we["cold_walk_drop"])
    elif temp > 24.0:
        if th == "hot_soup":
            dw += float(we["heat_soup_drop"])
        elif th == "cold_fresh":
            dw += float(we["heat_cold_fresh_boost"])
    if temp_delta <= -6.0 and th in {"hot_soup", "hot_main_baked"}:
        dw += float(we["temp_drop_shock_boost"])
    return dw


def _promo_smm_multiplier(
    ti: int,
    j: int,
    day: dt.date,
    launch: dt.date,
    ps: PromoSmmState,
    new_comp: int,
    smm_org_active: bool,
    eta_smm: float,
    v2_scale: float,
    pse: dict[str, Any],
) -> float:
    # V1 direct price elasticity is independent of v2_scale
    d_price = 0.0
    pt = int(ps.promo_type[ti, j])
    if pt == 1:
        d_price += float(ps.promo_disc[ti, j]) * float(pse["price_cut_elasticity"])
    elif pt == 2:
        d_price += float(pse["dish_of_day_lift"])

    # V2 context signals scale with v2_scale
    d_v2 = 0.0
    if pt == 3:
        d_v2 += float(pse["basket_threshold_lift"])
    if ps.promo_cooldown[ti, j]:
        d_v2 += float(pse["promo_cooldown_dip"])
    if ps.cannib_promo[ti, j] and pt == 0:
        d_v2 += float(pse["cannibalization_subcat_drag"])
    if new_comp > 0 and launch < day - dt.timedelta(days=21):
        d_v2 += float(pse["cannibalization_subcat_drag"]) * min(2, new_comp) * 0.6

    st = int(ps.smm_type[ti, j])
    if st == 1 and smm_org_active:
        d_v2 += float(pse["smm_organic_lift"]) * eta_smm
    elif st == 2:
        d_v2 += float(pse["smm_spotlight_lift"]) * eta_smm
    elif st == 3:
        d_v2 += float(pse["smm_giveaway_lift"]) * eta_smm

    return max(0.55, (1.0 + d_price) * (1.0 + v2_scale * d_v2))


def _novelty_multiplier(launch: dt.date, age: int, name: str, v2_scale: float, pse: dict[str, Any]) -> float:
    if launch <= dt.date(2024, 1, 1):
        return 1.0
    if age <= 7:
        return 1.0 + float(pse["novelty_launch_lift"]) * v2_scale
    if name in LAGGARD_NOVELTY_SKUS:
        laggard = float(pse["novelty_decay_laggard"])
        if age <= 21:
            return 1.0 - (1.0 - laggard) * ((age - 7) / 14.0)
        return laggard
    return 1.0
