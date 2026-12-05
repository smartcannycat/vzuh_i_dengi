"""Target construction, demand uncensoring, and confidence sample weights."""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from dataclasses import dataclass

from app.domain.entities import CanonicalDataset, DQReport
from app.domain.ports import ProfileEstimatorPort


@dataclass(frozen=True)
class TargetRow:
    """Processed training/calibration target for one (date, sku_id)."""

    date: dt.date
    sku_id: str
    is_valid_target: bool
    qty_sold_daytime: int
    uncensored_demand: float
    log_target: float
    sample_weight: float
    is_stockout: bool
    high_censoring: bool = False


class TargetBuilder:
    """Applies validity masks, W(h) uncensoring, confidence weights, and ln(1+D)."""

    def __init__(
        self,
        *,
        m_cap: float = 2.0,
        max_delivery_delay_min: int = 120,
        late_stockout_wh_threshold: float = 0.70,
        clean_weight: float = 1.0,
        late_stockout_weight: float = 0.80,
        early_stockout_weight: float = 0.45,
        markdown_hour: int = 21,
        high_censoring_threshold: float = 0.35,
    ) -> None:
        self.m_cap = m_cap
        self.max_delivery_delay_min = max_delivery_delay_min
        self.late_stockout_wh_threshold = late_stockout_wh_threshold
        self.clean_weight = clean_weight
        self.late_stockout_weight = late_stockout_weight
        self.early_stockout_weight = early_stockout_weight
        self.markdown_hour = markdown_hour
        self.high_censoring_threshold = high_censoring_threshold

    def build(
        self,
        dataset: CanonicalDataset,
        dq_report: DQReport,
        profile_estimator: ProfileEstimatorPort,
    ) -> list[TargetRow]:
        """Build uncensored log-demand targets and confidence weights."""
        try:
            md_hour = int(dataset.branch.markdown_at.split(":", 1)[0])
        except (ValueError, IndexError):
            md_hour = self.markdown_hour

        sku_totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        sorted_facts = sorted(dataset.facts, key=lambda f: (f.date, f.sku_id))
        for fact in sorted_facts:
            if fact.store_open and fact.qty_received > 0:
                sku_totals[fact.sku_id][0] += 1
                if fact.is_stockout:
                    sku_totals[fact.sku_id][1] += 1

        high_cens_skus = {
            sid
            for sid, (n_tot, n_so) in sku_totals.items()
            if n_tot >= 14 and (n_so / n_tot) > self.high_censoring_threshold
        }

        rows: list[TargetRow] = []
        for fact in sorted_facts:
            sku = dataset.skus.get(fact.sku_id)
            if sku is None:
                continue
            valid = (
                fact.store_open
                and fact.qty_received > 0
                and fact.delivery_delay_min <= self.max_delivery_delay_min
                and (fact.date, fact.sku_id) not in dq_report.invalid_target_keys
                and fact.date >= sku.launch_date
                and fact.sku_id not in dq_report.blocked_sku_ids
            )
            sales = float(max(0, fact.qty_sold_daytime))
            if not fact.is_stockout or sales <= 0.0:
                d_hat = sales
                weight = self.clean_weight
            elif fact.last_sale_hour is None:
                # Daily-only fallback without intraday hour: mild uplift, low weight.
                d_hat = 1.05 * sales
                weight = self.early_stockout_weight
            elif fact.last_sale_hour < md_hour - 1.0:
                cal = dataset.calendar.get(fact.date)
                is_wk = cal.is_weekend if cal is not None else fact.date.weekday() >= 5
                try:
                    raw_wh = profile_estimator.share_at(
                        fact.sku_id, fact.last_sale_hour, is_weekend=is_wk
                    )
                except TypeError:
                    raw_wh = profile_estimator.share_at(
                        fact.sku_id, fact.last_sale_hour
                    )
                wh = max(raw_wh, 1.0 / self.m_cap)
                d_hat = min(sales / wh, self.m_cap * sales)
                weight = (
                    self.late_stockout_weight
                    if wh >= self.late_stockout_wh_threshold
                    else self.early_stockout_weight
                )
            else:
                # Stockout in final hour before markdown: mild 5% uplift only.
                d_hat = 1.05 * sales
                weight = self.late_stockout_weight

            rows.append(
                TargetRow(
                    date=fact.date,
                    sku_id=fact.sku_id,
                    is_valid_target=valid,
                    qty_sold_daytime=max(0, fact.qty_sold_daytime),
                    uncensored_demand=round(d_hat, 4),
                    log_target=math.log1p(d_hat),
                    sample_weight=weight if valid else 0.0,
                    is_stockout=fact.is_stockout,
                    high_censoring=(fact.sku_id in high_cens_skus),
                )
            )
        return rows
