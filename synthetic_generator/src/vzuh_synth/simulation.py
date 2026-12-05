"""Vectorized daily store simulation: faithful 1C AS-IS Manager, 2-channel discounts, True Ex-Ante Oracle."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class SimulationResult:
    qty_ordered: np.ndarray
    qty_received: np.ndarray
    discrepancy: np.ndarray
    qty_full: np.ndarray
    qty_promo: np.ndarray
    qty_md50: np.ndarray
    qty_wo: np.ndarray
    loyalty_disc_rub: np.ndarray
    is_stockout: np.ndarray
    last_sale_hour: np.ndarray
    true_full: np.ndarray
    true_md: np.ndarray
    lost_qty: np.ndarray
    total_nv_loss: np.ndarray
    oracle_nv_loss: np.ndarray
    md_penalty_loss: np.ndarray


def _norm_ppf(p: np.ndarray) -> np.ndarray:
    """Accurate rational approximation of standard normal inverse CDF (Peter Acklam, err < 1.15e-9)."""
    p_c = np.clip(p, 1e-6, 1.0 - 1e-6)
    a = np.array(
        [
            -3.969683028665376e01,
            2.209460984245205e02,
            -2.759285104469687e02,
            1.383577518672690e02,
            -3.066479806614716e01,
            2.506628277459239e00,
        ]
    )
    b = np.array(
        [
            -5.447609879822406e01,
            1.615858368580409e02,
            -1.556989798598866e02,
            6.680131188771972e01,
            -1.328068155288572e01,
        ]
    )
    c = np.array(
        [
            -7.784894002430293e-03,
            -3.223964580411365e-01,
            -2.400758277161838e00,
            -2.549732539343734e00,
            4.374664141464968e00,
            2.938163982698783e00,
        ]
    )
    d = np.array([7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00])
    p_low, p_high = 0.02425, 1.0 - 0.02425
    out = np.empty_like(p_c, dtype=np.float64)

    m_low = p_c < p_low
    if np.any(m_low):
        q = np.sqrt(-2.0 * np.log(p_c[m_low]))
        out[m_low] = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )

    m_mid = (~m_low) & (p_c <= p_high)
    if np.any(m_mid):
        q = p_c[m_mid] - 0.5
        r = q * q
        out[m_mid] = ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) / (
            ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        )

    m_high = p_c > p_high
    if np.any(m_high):
        q = np.sqrt(-2.0 * np.log(1.0 - p_c[m_high]))
        out[m_high] = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    return out


def _inv_cdf_hour_vec(u: np.ndarray, profile_id: np.ndarray) -> np.ndarray:
    """Vectorized inverse intraday demand CDF on [10.0, 21.0] for all N SKUs."""
    out = np.empty_like(u, dtype=np.float64)
    m0 = profile_id == 0
    if np.any(m0):
        out[m0] = np.interp(u[m0], [0.0, 0.75, 0.90, 1.0], [10.0, 12.5, 15.0, 21.0])
    m1 = profile_id == 1
    if np.any(m1):
        out[m1] = np.interp(u[m1], [0.0, 0.12, 0.62, 0.72, 0.94, 1.0], [10.0, 12.0, 15.5, 17.5, 20.0, 21.0])
    m2 = profile_id == 2
    if np.any(m2):
        out[m2] = np.interp(u[m2], [0.0, 0.12, 0.38, 0.88, 1.0], [10.0, 13.0, 17.0, 20.0, 21.0])
    return np.clip(out, 10.5, 20.9)


def run_store_simulation(
    active_mask: np.ndarray,
    d_full_base: np.ndarray,
    d_md_base: np.ndarray,
    lam_ex_ante: np.ndarray,
    disp_r: np.ndarray,
    z_var: float,
    mu_init: np.ndarray,
    evening_disc_flag: np.ndarray,
    is_premium: np.ndarray,
    is_slow: np.ndarray,
    cdf_profile: np.ndarray,
    unit_price: np.ndarray,
    unit_cost: np.ndarray,
    dow_arr: np.ndarray,
    op_override_id: np.ndarray,
    promo_disc: np.ndarray,
    super_peak_sets_mask: np.ndarray,
    delay_min_day: np.ndarray,
    disc_draw: np.ndarray,
    mgr_noise: np.ndarray,
    hour_noise: np.ndarray,
    order_stat_u: np.ndarray,
    slow_round_u: np.ndarray,
    cfg: dict[str, Any],
) -> SimulationResult:
    """Run clean, leakage-free daily store simulation and True Ex-Ante Oracle (without Z_t)."""
    t_len, n_sku = d_full_base.shape
    as_is = cfg["as_is_policy"]
    h2 = cfg["h2_markdown_habit"]
    disc_phys = cfg["discount_physics"]

    base_buf = float(as_is["base_safety_buffer"])
    pull_prem = float(as_is["pull_to_center_premium"])
    pull_slow = float(as_is["pull_to_center_slow"])
    wo_thresh = float(as_is["recency_wo_threshold"])
    wo_cut = float(as_is["recency_wo_cut"])
    so_boost = float(as_is["recency_stockout_boost"])
    sp_react = float(as_is["super_peak_reaction_sets"])
    h2_win = int(h2["window_days"])
    h2_thresh = float(h2["md_share_threshold"])
    h2_max_shift = float(h2["max_shift_pct"])
    md_over_frac = float(cfg["newsvendor_md_overage_cost_frac"])
    loyalty_pct = float(disc_phys["daytime_loyalty_pct"])

    qty_ordered = np.zeros((t_len, n_sku), dtype=np.int32)
    qty_received = np.zeros((t_len, n_sku), dtype=np.int32)
    discrepancy = np.zeros((t_len, n_sku), dtype=np.int32)
    qty_full = np.zeros((t_len, n_sku), dtype=np.int32)
    qty_promo = np.zeros((t_len, n_sku), dtype=np.int32)
    qty_md50 = np.zeros((t_len, n_sku), dtype=np.int32)
    qty_wo = np.zeros((t_len, n_sku), dtype=np.int32)
    loyalty_disc_rub = np.zeros((t_len, n_sku), dtype=np.float64)
    is_stockout = np.zeros((t_len, n_sku), dtype=np.bool_)
    last_sale_hour = np.full((t_len, n_sku), -1.0, dtype=np.float64)
    true_full = np.zeros((t_len, n_sku), dtype=np.int32)
    true_md = np.zeros((t_len, n_sku), dtype=np.int32)
    lost_qty = np.zeros((t_len, n_sku), dtype=np.int32)
    total_nv_loss = np.zeros((t_len, n_sku), dtype=np.float64)
    oracle_nv_loss = np.zeros((t_len, n_sku), dtype=np.float64)
    md_penalty_loss = np.zeros((t_len, n_sku), dtype=np.float64)

    unit_margin = np.maximum(0.0, unit_price - unit_cost)
    md_overage_unit = md_over_frac * unit_cost
    eff_over = np.where(evening_disc_flag, md_overage_unit, unit_cost)
    crit_q = unit_margin / np.maximum(1.0, unit_margin + eff_over)
    oracle_z = _norm_ppf(crit_q)
    var_quad_coeff = (1.0 / disp_r) + z_var + (z_var / disp_r)

    base_pull = np.where(is_premium, pull_prem, np.where(is_slow, pull_slow, 0.0))
    delay_cut_rate = np.where(cdf_profile == 0, 0.28, 0.06)

    # Adaptive per-weekday order target S[dow, sku] (Robbins-Monro / real manager mental anchor):
    # Initialized at mu_init (2024 launch norm), updated strictly from <= t-1 observable outcomes.
    # Naturally prevents Jensen's-inequality collapse on censored sales with zero future leakage.
    dow_target = np.tile(mu_init[None, :], (7, 1))

    for t in range(t_len):
        if op_override_id[t] == 1:  # store_closed (01.01)
            continue

        act = active_mask[t]
        if not np.any(act):
            continue

        dow_t = int(dow_arr[t])
        no_md_day = op_override_id[t] == 2  # 31.12
        delay_hr = delay_min_day[t] / 60.0

        # 1. H2 cumulative evening markdown habit shift (chronic overstock streaks > 35%)
        d_f = d_full_base[t].copy()
        d_m = d_md_base[t].copy()
        if t >= h2_win and not no_md_day:
            md_sum = qty_md50[t - h2_win : t].sum(axis=0)
            tot_sum = (qty_full[t - h2_win : t] + qty_promo[t - h2_win : t] + qty_md50[t - h2_win : t]).sum(
                axis=0
            )
            md_share = np.divide(md_sum, np.maximum(1, tot_sum))
            shift_mask = act & evening_disc_flag & (tot_sum > 0) & (md_share > h2_thresh)
            if np.any(shift_mask):
                shift_frac = np.minimum(h2_max_shift, (md_share - h2_thresh) * 0.25)
                shifted = np.rint(d_f * shift_frac).astype(np.int32)
                shifted = np.where(shift_mask & (d_f > shifted), shifted, 0)
                d_f -= shifted
                d_m += shifted

        if delay_hr > 0.0:
            cut_frac = np.minimum(0.5, delay_cut_rate * delay_hr)
            d_f = np.rint(d_f * (1.0 - cut_frac)).astype(np.int32)

        d_f = np.where(act, d_f, 0)
        d_m = np.where(act, d_m, 0)
        true_full[t] = d_f
        true_md[t] = d_m

        # 2. Faithful 1C:UNF AS-IS Manager (adaptive weekday order-up-to target, strictly <= t-1)
        base_est = dow_target[dow_t]

        # Pull-to-Center + Recency Bias pendulum + partial anticipation of 31.12/08.03/23.02
        mod = 1.0 + base_pull
        mod = np.where(super_peak_sets_mask[t], mod * (1.0 + sp_react), mod)
        if t >= 1:
            prev_act = active_mask[t - 1] & (qty_received[t - 1] > 0)
            yest_wo_rate = np.divide(qty_wo[t - 1], np.maximum(1, qty_received[t - 1]))
            mod = np.where(
                prev_act & (yest_wo_rate > wo_thresh),
                mod + wo_cut,
                np.where(prev_act & is_stockout[t - 1], mod + so_boost, mod),
            )

        ord_f = np.maximum(0.0, base_est * mod * (1.0 + mgr_noise[t]))
        ord_q = np.where(
            ord_f < 1.0,
            (slow_round_u[t] < ord_f).astype(np.int32),
            np.rint(ord_f).astype(np.int32),
        )
        ord_q = np.where(act, ord_q, 0)

        disc_q = np.where(act & (ord_q > 0), disc_draw[t], 0)
        recv_q = ord_q + disc_q
        neg_recv = recv_q < 0
        if np.any(neg_recv):
            disc_q = np.where(neg_recv, -ord_q, disc_q)
            recv_q = np.maximum(0, recv_q)

        qty_ordered[t] = ord_q
        discrepancy[t] = disc_q
        qty_received[t] = recv_q

        # 3. Daytime sales (10:00-21:00) + daytime loyalty/bonus discount on non-tube SKUs
        sold_day = np.minimum(d_f, recv_q)
        has_promo = promo_disc[t] > 0.0
        qty_promo[t] = np.where(has_promo, sold_day, 0)
        qty_full[t] = np.where(has_promo, 0, sold_day)
        # Daytime loyalty/bonus points discount (0% on tube rolls / Кимчи / Кактуги and promo items)
        loyalty_disc_rub[t] = np.where(
            act & evening_disc_flag & (~has_promo), qty_full[t] * unit_price * loyalty_pct, 0.0
        )

        so_mask = act & (d_f > recv_q)
        is_stockout[t] = so_mask
        lost_q = np.where(so_mask, d_f - recv_q, 0)
        lost_qty[t] = lost_q

        u_so = np.divide(recv_q, np.maximum(1, d_f))
        h_so = np.clip(_inv_cdf_hour_vec(u_so, cdf_profile) + delay_hr + hour_noise[t], 10.5, 20.9)
        u_ok = np.power(order_stat_u[t], 1.0 / np.maximum(1, sold_day))
        h_ok = np.clip(_inv_cdf_hour_vec(u_ok, cdf_profile) + delay_hr + hour_noise[t] * 0.35, 10.5, 20.95)
        last_sale_hour[t] = np.where(act & (sold_day > 0), np.where(so_mask, h_so, h_ok), -1.0)

        # 4. Evening markdown 21:00-22:00 (-50%): bounded by finite evening hunter demand d_m
        rem = recv_q - sold_day
        can_md = act & evening_disc_flag & (not no_md_day) & (rem > 0)
        sold_md = np.where(can_md, np.minimum(rem, d_m), 0)
        qty_md50[t] = sold_md

        # 5. Write-off 23:00 & Newsvendor Loss (AS-IS vs True Ex-Ante Oracle without Z_t)
        wo_q = rem - sold_md
        qty_wo[t] = wo_q
        md_pen = sold_md * md_overage_unit
        md_penalty_loss[t] = md_pen
        total_nv_loss[t] = lost_q * unit_margin + wo_q * unit_cost + md_pen

        # End-of-day Robbins-Monro update to weekday target (strictly observable day-t outcome):
        # Shelf sold out -> nudge up; write-off -> cut back (stricter on non-markdown tube rolls);
        # clean day -> track total 1C sales with modest buffer (0% extra buffer on non-markdown SKUs).
        tot_sold_today = sold_day + sold_md
        clean_buf = np.where(evening_disc_flag, base_buf, 0.0)
        wo_trim = np.where(evening_disc_flag, 0.88, 0.82)
        so_up = np.where(evening_disc_flag, 1.0 + base_buf + 0.12, 1.10)
        step_target = np.where(
            so_mask,
            np.where(
                evening_disc_flag,
                np.maximum(recv_q * so_up, recv_q + 0.7),
                np.maximum(recv_q * so_up, recv_q + 0.5),
            ),
            np.where(wo_q > 0, np.maximum(0.2, tot_sold_today * wo_trim), tot_sold_today * (1.0 + clean_buf)),
        )
        dow_target[dow_t] = np.where(act, 0.72 * dow_target[dow_t] + 0.28 * step_target, dow_target[dow_t])

        lam_ea = lam_ex_ante[t]
        std_ea = np.sqrt(lam_ea + (lam_ea * lam_ea) * var_quad_coeff)
        q_oracle = np.where(act, np.maximum(0, np.rint(lam_ea + oracle_z * std_ea).astype(np.int32)), 0)
        o_sold = np.minimum(d_f, q_oracle)
        o_lost = np.where(act, np.maximum(0, d_f - q_oracle), 0)
        o_rem = np.where(act, q_oracle - o_sold, 0)
        o_md = np.where(act & evening_disc_flag & (not no_md_day) & (o_rem > 0), np.minimum(o_rem, d_m), 0)
        o_wo = o_rem - o_md
        oracle_nv_loss[t] = o_lost * unit_margin + o_wo * unit_cost + o_md * md_overage_unit

    return SimulationResult(
        qty_ordered=qty_ordered,
        qty_received=qty_received,
        discrepancy=discrepancy,
        qty_full=qty_full,
        qty_promo=qty_promo,
        qty_md50=qty_md50,
        qty_wo=qty_wo,
        loyalty_disc_rub=loyalty_disc_rub,
        is_stockout=is_stockout,
        last_sale_hour=last_sale_hour,
        true_full=true_full,
        true_md=true_md,
        lost_qty=lost_qty,
        total_nv_loss=total_nv_loss,
        oracle_nv_loss=oracle_nv_loss,
        md_penalty_loss=md_penalty_loss,
    )
