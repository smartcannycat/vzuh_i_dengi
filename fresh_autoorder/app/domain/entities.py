"""Pure domain dataclasses isolated from frameworks and databases."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from enum import StrEnum


class MarkdownPolicyMode(StrEnum):
    """Supported policies for accounting evening markdown (-50%) in Newsvendor."""

    EFFECTIVE_MARKDOWN_PENALTY = "EFFECTIVE_MARKDOWN_PENALTY"
    SINGLE_STAGE_SALVAGE = "SINGLE_STAGE_SALVAGE"
    TWO_STAGE_CLEARANCE = "TWO_STAGE_CLEARANCE"


@dataclass(frozen=True)
class WorkshopConstraint:
    """Delivery lead time, cut-off, and packaging constraints for one workshop."""

    workshop_id: str
    lead_time_days: int
    cut_off_time: str
    pack_size: int = 1
    min_order_value_mov_kopecks: int = 0
    delivery_days_mask: int = 127


@dataclass(frozen=True)
class BranchProfile:
    """Static operational profile of a branch."""

    branch_id: str
    city_id: str
    timezone: str
    store_format: str
    opens_at: str
    markdown_at: str
    closes_at: str
    shelf_capacity_vol: float | None
    markdown_policy_mode: MarkdownPolicyMode
    alpha_md: float
    workshops: dict[str, WorkshopConstraint]
    popular_sku_names: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class SkuEconomics:
    """Normalized SKU catalog item and exact integer-kopeck unit economics."""

    sku_id: str
    workshop_id: str
    subcat: str
    name: str
    price_tier: str
    sku_thermal_profile: str
    evening_discount_50: bool
    price_kopecks: int
    cost_kopecks: int
    cost_is_estimated: bool
    launch_date: dt.date
    popular: bool = False
    availability_known: bool = True
    unit_volume: float = 1.0
    display_min_qty: int = 0
    goodwill_penalty_kopecks: int = 0
    markdown_discount_bps: int = 5000
    markdown_sell_prob_bps: int = 7800


@dataclass(frozen=True)
class CalendarRecord:
    """Leakage-free daily calendar and T+1 weather forecast record (no actual_*)."""

    date: dt.date
    dow: int
    is_weekend: bool
    is_working_day_transfer: bool
    holiday_tier: str
    holiday_phase: str
    op_override: str
    income_window: str
    payout_intensity_index: float
    is_shifted_payday_friday: bool
    days_since_major_payout: int
    forecast_apparent_temp_max: float
    forecast_precip_bucket: str
    forecast_wind_gust_alert: bool
    forecast_ice_snow_flag: bool
    forecast_issued_date: dt.date


@dataclass(frozen=True)
class DailyFactRecord:
    """Normalized daily 1C/KKT observation for one (date, sku_id)."""

    date: dt.date
    sku_id: str
    branch_id: str
    store_open: bool
    op_override: str
    sku_age_days: int
    novelty_phase: str
    new_competitors_in_subcat: int
    promo_type: str
    promo_discount_pct: float
    promo_cooldown: bool
    cannibalization_group_promo: bool
    smm_event_type: str
    qty_ordered: int
    qty_received: int
    discrepancy: int
    delivery_delay_min: int
    qty_full_price: int
    qty_promo: int
    qty_sold_daytime: int
    qty_markdown_50: int
    revenue_kopecks: int
    loyalty_discount_kopecks: int
    discount_kopecks: int
    qty_writeoff: int
    cost_writeoff_kopecks: int
    is_stockout: bool
    last_sale_hour: float | None
    writeoff_reason_code: str = "EXPIRED"


@dataclass(frozen=True)
class CanonicalDataset:
    """Normalized input dataset ready for DQ Gates, Feature Store, and Training."""

    branch: BranchProfile
    skus: dict[str, SkuEconomics]
    calendar: dict[dt.date, CalendarRecord]
    facts: tuple[DailyFactRecord, ...]
    source_name: str
    data_version: str


@dataclass(frozen=True)
class EconomicsSnapshot:
    """Computed Newsvendor unit costs in integer kopecks and decimal RUB strings."""

    sku_id: str
    workshop_id: str
    discountable: bool
    price_kopecks: int
    cost_kopecks: int
    markdown_price_kopecks: int
    cu_kopecks: int
    co_kopecks: int
    salvage_kopecks: int
    cu_rub: str
    co_rub: str
    salvage_rub: str
    critical_quantile: float


@dataclass(frozen=True)
class DQGateResult:
    """Outcome of a single Data Quality Gate."""

    gate_code: str
    passed: bool
    severity: str
    failed_rows_cnt: int
    failed_ratio: float
    action_taken: str
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class DQReport:
    """Aggregated Data Quality Gate evaluation report for an ingested batch."""

    gates: tuple[DQGateResult, ...]
    invalid_target_keys: frozenset[tuple[dt.date, str]]
    blocked_sku_ids: frozenset[str]
    requires_relaxed_milp: bool
    block_training: bool

    @property
    def all_passed(self) -> bool:
        """Return True only when every gate passed without violations."""
        return all(g.passed for g in self.gates)
