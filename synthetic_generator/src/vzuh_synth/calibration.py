"""Closed-form analytical Nov 2026 demand anchor (zero iterative overfitting)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import polars as pl

from vzuh_synth.demand_dgp import DemandContext
from vzuh_synth.promos_smm import PromoSmmState
from vzuh_synth.simulation import SimulationResult, run_store_simulation


def simulate_with_analytical_anchor(
    cfg: dict[str, Any],
    sku_df: pl.DataFrame,
    cal_df: pl.DataFrame,
    promo_smm: PromoSmmState,
    ctx: DemandContext,
    rng: np.random.Generator,
) -> tuple[SimulationResult, np.ndarray]:
    """Compute exogenous mu_sku analytically from sku_catalog_v1.csv and run 1 clean simulation."""
    dates: list[dt.date] = cal_df["date"].to_list()
    t_len, n_sku = ctx.active_mask.shape

    depts = sku_df["dept"].to_list()
    subcats = sku_df["subcat"].to_list()
    price_tiers = sku_df["price_tier"].to_list()
    evening_disc_flag = sku_df["evening_discount_50"].to_numpy()
    unit_price = sku_df["unit_price_rub"].to_numpy().astype(np.float64)
    unit_cost = sku_df["unit_cost_rub"].to_numpy().astype(np.float64)
    nov_sales_target = sku_df["_nov_sales_qty"].to_numpy().astype(np.float64)

    op_map = {"none": 0, "store_closed": 1, "no_evening_discount": 2}
    dow_arr = cal_df["dow"].to_numpy().astype(np.int8)
    op_override_id = np.array([op_map[x] for x in cal_df["op_override"].to_list()], dtype=np.int8)
    is_premium = np.array([p == "premium_900+" for p in price_tiers], dtype=np.bool_)
    is_slow = nov_sales_target < 45.0
    cdf_profile = np.array(
        [0 if subcats[j] == "Завтраки" else (1 if depts[j] == "FACTORY" else 2) for j in range(n_sku)],
        dtype=np.int8,
    )

    # Analytical exogenous base demand mu_sku:
    # With modest 5% AS-IS safety buffer, ~10% evening markdown and ~15% stockout censoring
    # nearly offset each other -> daytime anchor ~0.95x of total Nov sales (1.0x for non-markdown SKUs).
    cal_y, cal_m = int(cfg["calibration_year"]), int(cfg["calibration_month"])
    nov_mask = np.array([(d.year == cal_y and d.month == cal_m) for d in dates], dtype=np.bool_)
    nov_mult_sum = (ctx.mult_ex_ante[nov_mask] * ctx.active_mask[nov_mask]).sum(axis=0).clip(min=1.0)
    daytime_share = np.where(evening_disc_flag, 0.95, 1.0)
    mu_sku = np.maximum(1.0, nov_sales_target * daytime_share) / nov_mult_sum

    # Realize Negative Binomial demand (Gamma-Poisson) once — zero iterative overfitting
    disp_r = np.where(
        nov_sales_target >= 120.0,
        float(cfg["negbin_dispersion_fast"]),
        np.where(
            nov_sales_target >= 45.0,
            float(cfg["negbin_dispersion_med"]),
            float(cfg["negbin_dispersion_slow"]),
        ),
    )
    gamma_noise = rng.gamma(shape=disp_r[None, :], scale=1.0 / disp_r[None, :], size=(t_len, n_sku))
    lam_ex_ante = np.maximum(0.01, mu_sku[None, :] * ctx.mult_ex_ante)
    lam_realized = np.maximum(0.01, mu_sku[None, :] * ctx.mult)
    d_full_base = rng.poisson(lam_realized * gamma_noise).astype(np.int32)
    md_ratio_cfg = float(cfg["discount_physics"]["evening_md_demand_ratio"])
    lam_md = np.where(evening_disc_flag[None, :], np.maximum(0.01, lam_realized * md_ratio_cfg), 0.0)
    d_md_base = rng.poisson(lam_md).astype(np.int32)

    # Operational draws
    act_ice = cal_df["actual_ice_snow_flag"].to_numpy()
    act_precip = cal_df["actual_precip_sum"].to_numpy()
    as_is = cfg["as_is_policy"]
    delay_prob = np.where(
        act_ice | (act_precip > 15.0),
        float(as_is["delay_base_prob"]) * float(as_is["delay_storm_mult"]),
        float(as_is["delay_base_prob"]),
    )
    delay_min_day = np.where(
        (op_override_id != 1) & (rng.random(t_len) < delay_prob),
        rng.integers(45, 135, size=t_len),
        0,
    ).astype(np.float64)
    disc_draw = np.where(
        rng.random((t_len, n_sku)) < float(as_is["discrepancy_prob"]),
        -rng.integers(1, 3, size=(t_len, n_sku)),
        0,
    ).astype(np.int32)
    mgr_noise = rng.normal(0.0, float(as_is["manager_noise_sigma"]), size=(t_len, n_sku))
    hour_noise = rng.normal(0.0, 0.5, size=(t_len, n_sku))
    order_stat_u = rng.uniform(0.02, 0.995, size=(t_len, n_sku))
    slow_round_u = rng.random((t_len, n_sku))

    # Cold-start analog initial estimate scaled to 2024 start level (no future leakage)
    yoy = float(cfg["organic_growth_yoy"])
    mu_init = mu_sku * ((1.0 + yoy) ** -2.0)

    sim_res = run_store_simulation(
        ctx.active_mask,
        d_full_base,
        d_md_base,
        lam_ex_ante,
        disp_r,
        ctx.z_var,
        mu_init,
        evening_disc_flag,
        is_premium,
        is_slow,
        cdf_profile,
        unit_price,
        unit_cost,
        dow_arr,
        op_override_id,
        promo_smm.promo_disc,
        ctx.super_peak_sets_mask,
        delay_min_day,
        disc_draw,
        mgr_noise,
        hour_noise,
        order_stat_u,
        slow_round_u,
        cfg,
    )
    return sim_res, delay_min_day
