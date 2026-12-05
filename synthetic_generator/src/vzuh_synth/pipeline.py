"""Scenario pipeline orchestrator and Parquet/CSV dataset exporter."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl

from vzuh_synth.calendar_vl import build_dim_calendar
from vzuh_synth.calibration import simulate_with_analytical_anchor
from vzuh_synth.catalog import build_dim_sku
from vzuh_synth.config import SYNTH_OUT_ROOT, load_config
from vzuh_synth.demand_dgp import build_demand_context
from vzuh_synth.promos_smm import PROMO_TYPE_NAMES, SMM_TYPE_NAMES, build_promo_and_smm


def run_scenario(config_path: Path) -> Path:
    """Execute full DGP + calibration pipeline for one YAML scenario and export 4 tables."""
    cfg = load_config(config_path)
    scenario = str(cfg["scenario_name"])
    seed = int(cfg["seed"])
    rng = np.random.default_rng(seed)

    print(f"\n=== Generating scenario '{scenario}' (seed={seed}, v2_scale={cfg['v2_amplitude_scale']}) ===")

    sku_df = build_dim_sku()
    cal_df = build_dim_calendar(cfg, rng)
    dates = cal_df["date"].to_list()
    promo_smm = build_promo_and_smm(dates, sku_df, rng)
    ctx = build_demand_context(cfg, sku_df, cal_df, promo_smm, rng)
    sim_res, delay_min_day = simulate_with_analytical_anchor(cfg, sku_df, cal_df, promo_smm, ctx, rng)

    out_dir = SYNTH_OUT_ROOT / scenario
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. dim_sku
    dim_sku_out = sku_df.drop([c for c in sku_df.columns if c.startswith("_")])
    dim_sku_out.write_parquet(out_dir / "dim_sku.parquet")
    dim_sku_out.write_csv(out_dir / "dim_sku.csv")

    # 2. dim_calendar_features
    dim_cal_out = cal_df.drop(["_holiday_tag", "_is_maslenitsa"])
    dim_cal_out.write_parquet(out_dir / "dim_calendar_features.parquet")
    dim_cal_out.write_csv(out_dir / "dim_calendar_features.csv")

    # 3. fact_daily_1c & 4. ground_truth_latent
    t_idx, j_idx = np.nonzero(ctx.active_mask)
    sku_ids = sku_df["sku_id"].to_numpy()
    dates_flat = pl.Series("date", [dates[int(i)] for i in t_idx], dtype=pl.Date)
    unit_price = sku_df["unit_price_rub"].to_numpy().astype(np.float64)
    unit_cost = sku_df["unit_cost_rub"].to_numpy().astype(np.float64)

    ages_flat = ctx.sku_age_days[t_idx, j_idx]
    nov_phase_flat = np.where(
        ages_flat <= 7, "launch_1_7d", np.where(ages_flat <= 21, "decay_check_8_21d", "mature_22d+")
    )

    p_flat = unit_price[j_idx]
    c_flat = unit_cost[j_idx]
    qf = sim_res.qty_full[t_idx, j_idx]
    qp = sim_res.qty_promo[t_idx, j_idx]
    qm = sim_res.qty_md50[t_idx, j_idx]
    qw = sim_res.qty_wo[t_idx, j_idx]
    pdisc = promo_smm.promo_disc[t_idx, j_idx]
    loy_disc = sim_res.loyalty_disc_rub[t_idx, j_idx]

    rev_flat = np.round(qf * p_flat - loy_disc + qp * p_flat * (1.0 - pdisc) + qm * p_flat * 0.5, 2)
    disc_flat = np.round(loy_disc + qp * p_flat * pdisc + qm * p_flat * 0.5, 2)
    wo_cost_flat = np.round(qw * c_flat, 2)
    lsh_flat = sim_res.last_sale_hour[t_idx, j_idx]
    lsh_nullable = [None if v < 0 else round(float(v), 2) for v in lsh_flat]

    fact_df = pl.DataFrame(
        {
            "date": dates_flat,
            "sku_id": sku_ids[j_idx],
            "sku_age_days": ages_flat,
            "novelty_phase": nov_phase_flat,
            "new_competitors_in_subcat": ctx.new_comp_in_subcat[t_idx, j_idx],
            "promo_type": PROMO_TYPE_NAMES[promo_smm.promo_type[t_idx, j_idx]],
            "promo_discount_pct": np.round(pdisc, 3),
            "promo_cooldown": promo_smm.promo_cooldown[t_idx, j_idx],
            "cannibalization_group_promo": promo_smm.cannib_promo[t_idx, j_idx],
            "smm_event_type": SMM_TYPE_NAMES[promo_smm.smm_type[t_idx, j_idx]],
            "qty_ordered": sim_res.qty_ordered[t_idx, j_idx],
            "qty_received": sim_res.qty_received[t_idx, j_idx],
            "discrepancy": sim_res.discrepancy[t_idx, j_idx],
            "delivery_delay_min": delay_min_day[t_idx].astype(np.int32),
            "qty_full_price": qf,
            "qty_promo": qp,
            "qty_markdown_50": qm,
            "revenue_rub": rev_flat,
            "loyalty_discount_rub": np.round(loy_disc, 2),
            "discount_rub": disc_flat,
            "qty_writeoff": qw,
            "cost_writeoff_rub": wo_cost_flat,
            "is_stockout": sim_res.is_stockout[t_idx, j_idx],
            "last_sale_hour": pl.Series("last_sale_hour", lsh_nullable, dtype=pl.Float64),
        }
    )
    fact_df.write_parquet(out_dir / "fact_daily_1c.parquet")
    fact_df.write_csv(out_dir / "fact_daily_1c.csv")

    lost_flat = sim_res.lost_qty[t_idx, j_idx]
    gt_df = pl.DataFrame(
        {
            "date": dates_flat,
            "sku_id": sku_ids[j_idx],
            "true_full_price_demand": sim_res.true_full[t_idx, j_idx],
            "true_markdown_demand": sim_res.true_md[t_idx, j_idx],
            "lost_sales_qty": lost_flat,
            "lost_margin_rub": np.round(lost_flat * np.maximum(0.0, p_flat - c_flat), 2),
            "latent_traffic_shock": np.round(ctx.z_store[t_idx], 4),
            "md_penalty_loss_rub": np.round(sim_res.md_penalty_loss[t_idx, j_idx], 2),
            "total_newsvendor_loss_rub": np.round(sim_res.total_nv_loss[t_idx, j_idx], 2),
            "oracle_newsvendor_loss_rub": np.round(sim_res.oracle_nv_loss[t_idx, j_idx], 2),
        }
    )
    gt_df.write_parquet(out_dir / "ground_truth_latent.parquet")
    gt_df.write_csv(out_dir / "ground_truth_latent.csv")

    print(f"Exported '{scenario}' -> {out_dir} ({fact_df.height:,} rows)")
    return out_dir
