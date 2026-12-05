"""Leakage-free 20-scenario demand builder with per-SKU selection and uncensoring."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise

from backend.catalog.models import Branch, Dish
from backend.orders.models import MARKDOWN_AT, SCENARIO_COUNT, Scenario
from backend.planning.models import DailySalesFact
from backend.planning.services import resolve_order_and_delivery_dates

DEFAULT_INTERVAL_STARTS: tuple[str, ...] = tuple(
    f"{hour:02d}:00" for hour in range(10, 22)
)
DEFAULT_CLOSES_AT = "22:00"
DEFAULT_LOOKBACK_DAYS = 180
DEFAULT_MIN_HISTORY_DAYS = 10
MIN_OBSERVED_CDF_SHARE = 0.25

# Piecewise-linear intraday CDFs on [10.0, 21.0] matching synthetic_generator.
INTRADAY_PROFILES: dict[str, tuple[tuple[float, float], ...]] = {
    "breakfast": ((10.0, 0.0), (12.5, 0.75), (15.0, 0.90), (21.0, 1.0)),
    "factory": (
        (10.0, 0.0),
        (12.0, 0.12),
        (15.5, 0.62),
        (17.5, 0.72),
        (20.0, 0.94),
        (21.0, 1.0),
    ),
    "togo": ((10.0, 0.0), (13.0, 0.12), (17.0, 0.38), (20.0, 0.88), (21.0, 1.0)),
}


@dataclass(frozen=True)
class AvailabilityGap:
    """Recorded period when a dish was out of stock and demand was uncensored."""

    sale_date: date
    sku_code: str
    unavailable_from_hour: Decimal
    unavailable_intervals: tuple[str, ...]
    observed_daytime_units: int
    estimated_unobserved_units: int


@dataclass(frozen=True)
class ScenarioBuildResult:
    """Deterministic 20-scenario bundle ready for backend.orders.evaluate_orders."""

    branch_code: str
    order_date: date
    delivery_date: date
    as_of: datetime
    interval_starts: list[str]
    source_dates: list[date]
    source_dates_by_sku: dict[str, list[date]]
    scenarios: list[Scenario]
    availability_gaps: list[AvailabilityGap]
    unknown_risk_skus: list[str]
    warnings: list[str]


def _hhmm_to_minutes(value: str) -> int:
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def _hhmm_to_hour(value: str) -> float:
    return _hhmm_to_minutes(value) / 60


def profile_name_for_dish(subcat: str, workshop_code: str) -> str:
    """Map dish subcategory and workshop to a reproducible intraday profile."""
    if subcat == "Завтраки":
        return "breakfast"
    if workshop_code == "FACTORY":
        return "factory"
    return "togo"


def _cdf_at(hour: float, knots: Sequence[tuple[float, float]]) -> float:
    if hour <= knots[0][0]:
        return knots[0][1]
    if hour >= knots[-1][0]:
        return knots[-1][1]
    for (x0, y0), (x1, y1) in pairwise(knots):
        if x0 <= hour <= x1:
            if x1 == x0:
                return y1
            return y0 + (y1 - y0) * ((hour - x0) / (x1 - x0))
    return knots[-1][1]


def daytime_interval_weights(
    profile_name: str,
    interval_starts: Sequence[str],
    *,
    markdown_at: str = MARKDOWN_AT,
) -> list[float]:
    """Compute interval probability weights over daytime intervals before markdown."""
    knots = INTRADAY_PROFILES[profile_name]
    day_starts = [t for t in interval_starts if t < markdown_at]
    if not day_starts:
        raise ValueError("interval_starts must include intervals before markdown_at")

    boundaries = [_hhmm_to_hour(t) for t in day_starts] + [_hhmm_to_hour(markdown_at)]
    weights = [
        max(0.0, _cdf_at(end, knots) - _cdf_at(start, knots))
        for start, end in pairwise(boundaries)
    ]
    total = sum(weights)
    if total <= 0.0:
        return [1.0 / len(weights)] * len(weights)
    return [w / total for w in weights]


def allocate_integer_demand(total_units: int, weights: Sequence[float]) -> list[int]:
    """Allocate integer units across intervals preserving exact sum."""
    if total_units < 0:
        raise ValueError("total_units must be nonnegative")
    if not weights:
        return []
    if total_units == 0:
        return [0] * len(weights)

    weight_sum = sum(weights)
    if weight_sum <= 0.0:
        normalized = [1.0 / len(weights)] * len(weights)
    else:
        normalized = [w / weight_sum for w in weights]

    exact = [total_units * w for w in normalized]
    floors = [int(x) for x in exact]
    remainder = total_units - sum(floors)
    if remainder > 0:
        order = sorted(
            range(len(weights)),
            key=lambda idx: (exact[idx] - floors[idx], -idx),
            reverse=True,
        )
        for idx in order[:remainder]:
            floors[idx] += 1
    return floors


def reconstruct_day_intervals(
    *,
    sale_date: date,
    sku_code: str,
    qty_full_price: int,
    qty_markdown: int,
    is_stockout: bool,
    unavailable_from_hour: Decimal | None,
    profile_name: str,
    interval_starts: Sequence[str],
    markdown_at: str = MARKDOWN_AT,
    closes_at: str = DEFAULT_CLOSES_AT,
) -> tuple[list[int], AvailabilityGap | None]:
    """Disaggregate one closed day into hourly intervals with exact slot uncensoring."""
    day_starts = [t for t in interval_starts if t < markdown_at]
    evening_starts = [t for t in interval_starts if t >= markdown_at]
    markdown_hour = _hhmm_to_hour(markdown_at)
    boundaries = [_hhmm_to_hour(t) for t in day_starts] + [markdown_hour]
    knots = INTRADAY_PROFILES[profile_name]
    weights = daytime_interval_weights(
        profile_name, interval_starts, markdown_at=markdown_at
    )

    gap: AvailabilityGap | None = None
    if (
        is_stockout
        and unavailable_from_hour is not None
        and float(unavailable_from_hour) < markdown_hour
    ):
        cutoff_hour = float(unavailable_from_hour)
        avail_weights: list[float] = []
        unavail_weights: list[float] = []
        unavailable_labels: list[str] = []

        for label, (slot_start, slot_end) in zip(
            day_starts, pairwise(boundaries), strict=True
        ):
            avail_end = min(slot_end, cutoff_hour)
            avail_w = (
                max(0.0, _cdf_at(avail_end, knots) - _cdf_at(slot_start, knots))
                if avail_end > slot_start
                else 0.0
            )
            unavail_start = max(slot_start, cutoff_hour)
            unavail_w = (
                max(0.0, _cdf_at(slot_end, knots) - _cdf_at(unavail_start, knots))
                if slot_end > unavail_start
                else 0.0
            )
            avail_weights.append(avail_w)
            unavail_weights.append(unavail_w)
            if slot_end > cutoff_hour:
                unavailable_labels.append(label)

        observed_share = max(MIN_OBSERVED_CDF_SHARE, _cdf_at(cutoff_hour, knots))
        if qty_full_price > 0 and observed_share < 1.0:
            est_unobserved = max(
                1,
                round(qty_full_price * (1.0 - observed_share) / observed_share),
            )
        else:
            est_unobserved = 0

        if sum(avail_weights) > 0.0:
            avail_alloc = allocate_integer_demand(qty_full_price, avail_weights)
        else:
            avail_alloc = [0] * len(day_starts)
            avail_alloc[0] = qty_full_price

        unavail_alloc = allocate_integer_demand(est_unobserved, unavail_weights)
        day_series = [a + u for a, u in zip(avail_alloc, unavail_alloc, strict=True)]

        gap = AvailabilityGap(
            sale_date=sale_date,
            sku_code=sku_code,
            unavailable_from_hour=unavailable_from_hour,
            unavailable_intervals=tuple(unavailable_labels),
            observed_daytime_units=qty_full_price,
            estimated_unobserved_units=est_unobserved,
        )
    else:
        day_series = allocate_integer_demand(qty_full_price, weights)

    evening_boundaries = [_hhmm_to_minutes(at) for at in (*evening_starts, closes_at)]
    evening_weights = [end - start for start, end in pairwise(evening_boundaries)]
    return day_series + allocate_integer_demand(qty_markdown, evening_weights), gap


def _select_20_comparable_dates(
    eligible_dates: Sequence[date],
    delivery_date: date,
) -> list[date]:
    """Pick 20 closed dates prioritizing same weekday/weekend class (most recent)."""
    unique_desc = sorted(set(eligible_dates), reverse=True)
    if not unique_desc:
        return []

    target_is_weekend = delivery_date.weekday() >= 5
    same_type = [d for d in unique_desc if (d.weekday() >= 5) == target_is_weekend]
    other_type = [d for d in unique_desc if (d.weekday() >= 5) != target_is_weekend]

    picked = (same_type + other_type)[:SCENARIO_COUNT]
    picked_asc = sorted(picked)
    if len(picked_asc) < SCENARIO_COUNT:
        base = list(picked_asc)
        while len(picked_asc) < SCENARIO_COUNT:
            picked_asc.append(base[len(picked_asc) % len(base)])
    return picked_asc


def build_demand_scenarios(
    branch: Branch,
    *,
    as_of: datetime,
    dishes: Sequence[Dish],
    workshop_by_sku: Mapping[str, str],
    interval_starts: Sequence[str] = DEFAULT_INTERVAL_STARTS,
    closes_at: str = DEFAULT_CLOSES_AT,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    min_history_days: int = DEFAULT_MIN_HISTORY_DAYS,
) -> ScenarioBuildResult:
    """Build 20 deterministic interval demand scenarios strictly from closed days."""
    order_date, delivery_date = resolve_order_and_delivery_dates(as_of, branch.timezone)
    ordered_dishes = sorted(dishes, key=lambda d: d.sku_code)
    dish_ids = [d.pk for d in ordered_dishes]
    intervals = list(interval_starts)
    window_start = order_date - timedelta(days=lookback_days)

    # Strictly leakage-free and bounded by SQL lookback window.
    closed_facts = list(
        DailySalesFact.objects.select_related("dish")
        .filter(
            branch=branch,
            dish_id__in=dish_ids,
            sale_date__gte=window_start,
            sale_date__lt=order_date,
            closed_at__lte=as_of,
            is_store_closed=False,
        )
        .order_by("sale_date", "dish__sku_code")
    )

    # Per-SKU eligible regular facts: exclude promo days and full zero-sale stockouts.
    facts_by_sku: dict[str, dict[date, DailySalesFact]] = defaultdict(dict)
    all_regular_dates: set[date] = set()
    for fact in closed_facts:
        if fact.qty_promo > 0 or fact.promo_type != "none":
            continue
        if fact.is_stockout and fact.qty_full_price == 0:
            # Fully censored day (zero receipt / zero sales) must never act as 0 demand.
            continue
        sku = fact.dish.sku_code
        facts_by_sku[sku][fact.sale_date] = fact
        all_regular_dates.add(fact.sale_date)

    # Global reference dates (used for reporting) + per-SKU dates (prevents zero-bias).
    global_dates = _select_20_comparable_dates(list(all_regular_dates), delivery_date)
    source_dates_by_sku: dict[str, list[date]] = {}
    unknown_risk_skus: list[str] = []
    warnings: list[str] = []
    if len(all_regular_dates) < SCENARIO_COUNT:
        warnings.append(
            f"limited_history_days:{len(all_regular_dates)}/{SCENARIO_COUNT}"
        )

    per_sku_series: dict[str, list[list[int]]] = {}
    gaps: list[AvailabilityGap] = []
    zero_series = [0] * len(intervals)

    for dish in ordered_dishes:
        sku = dish.sku_code
        sku_fact_map = facts_by_sku.get(sku, {})
        sku_dates = _select_20_comparable_dates(
            list(sku_fact_map.keys()), delivery_date
        )
        source_dates_by_sku[sku] = sku_dates

        unique_sku_days = len(sku_fact_map)
        selected_has_unknown_avail = any(
            not sku_fact_map[d].availability_known for d in sku_dates
        )
        if unique_sku_days < min_history_days or selected_has_unknown_avail:
            unknown_risk_skus.append(sku)
            if unique_sku_days < min_history_days:
                warnings.append(
                    f"insufficient_sku_history:{sku}:{unique_sku_days}/{min_history_days}"
                )

        if not sku_dates:
            per_sku_series[sku] = [list(zero_series) for _ in range(SCENARIO_COUNT)]
            continue

        profile = profile_name_for_dish(dish.subcat, workshop_by_sku.get(sku, "TO_GO"))
        sku_scenarios: list[list[int]] = []
        recorded_gap_dates: set[date] = set()
        for src_date in sku_dates:
            fact = sku_fact_map[src_date]
            series, gap = reconstruct_day_intervals(
                sale_date=src_date,
                sku_code=sku,
                qty_full_price=fact.qty_full_price,
                qty_markdown=fact.qty_markdown,
                is_stockout=fact.is_stockout,
                unavailable_from_hour=fact.unavailable_from_hour,
                profile_name=profile,
                interval_starts=intervals,
                closes_at=closes_at,
            )
            sku_scenarios.append(series)
            if gap is not None and src_date not in recorded_gap_dates:
                gaps.append(gap)
                recorded_gap_dates.add(src_date)
        per_sku_series[sku] = sku_scenarios

    scenarios: list[Scenario] = [
        {
            "id": f"s{idx + 1:02d}",
            "demand": {
                dish.sku_code: per_sku_series[dish.sku_code][idx]
                for dish in ordered_dishes
            },
        }
        for idx in range(SCENARIO_COUNT)
    ]

    return ScenarioBuildResult(
        branch_code=branch.code,
        order_date=order_date,
        delivery_date=delivery_date,
        as_of=as_of,
        interval_starts=intervals,
        source_dates=global_dates,
        source_dates_by_sku=source_dates_by_sku,
        scenarios=scenarios,
        availability_gaps=gaps,
        unknown_risk_skus=sorted(set(unknown_risk_skus)),
        warnings=warnings,
    )
