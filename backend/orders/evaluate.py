"""Compare fixed orders. All ranking uses integer totals over the same scenarios."""

from __future__ import annotations

from dataclasses import dataclass

from .models import (
    BPS_SCALE,
    DEFAULT_MARKDOWN_DISCOUNT_BPS,
    MARKDOWN_AT,
    MAX_SHORTAGES,
    RULES_VERSION,
    SCENARIO_COUNT,
    Dish,
    DishResult,
    Evaluation,
    Metrics,
    OptionResult,
    Request,
    Scenario,
    Shortage,
)
from .validation import validate


def apply_discount_kopecks(price_kopecks: int, discount_bps: int) -> int:
    """Apply discount in basis points (0..10000) with half-up kopeck rounding."""
    if price_kopecks < 0:
        raise ValueError("price_kopecks must be nonnegative")
    if not 0 <= discount_bps <= BPS_SCALE:
        raise ValueError(f"discount_bps must be between 0 and {BPS_SCALE}")
    return (price_kopecks * (BPS_SCALE - discount_bps) + BPS_SCALE // 2) // BPS_SCALE


def _mean(total: int, *, money: bool = False) -> str:
    # Twentieths of one unit need 2 decimal places, of one kopeck in RUB need 4.
    digits = 4 if money else 2
    scaled = abs(total) * (100 // SCENARIO_COUNT)
    whole, fraction = divmod(scaled, 10**digits)
    return f"{'-' if total < 0 else ''}{whole}.{fraction:0{digits}d}"


def _rub(total: int | None) -> str | None:
    return None if total is None else _mean(total, money=True)


def _cost(units: int, rate: int | None) -> int | None:
    if units == 0:
        return 0
    return None if rate is None else units * rate


def _sum(a: int | None, b: int | None) -> int | None:
    return None if a is None or b is None else a + b


@dataclass
class _Totals:
    """Quantity per batch. All remaining fields sum over the 20 scenarios."""

    quantity: int = 0
    full: int = 0
    discounted: int = 0
    waste: int = 0
    revenue: int | None = 0
    cost: int | None = 0
    waste_cost: int | None = 0

    @property
    def margin(self) -> int | None:
        if self.revenue is None or self.cost is None:
            return None
        return self.revenue - self.cost

    def add(self, other: _Totals) -> None:
        self.quantity += other.quantity
        self.full += other.full
        self.discounted += other.discounted
        self.waste += other.waste
        self.revenue = _sum(self.revenue, other.revenue)
        self.cost = _sum(self.cost, other.cost)
        self.waste_cost = _sum(self.waste_cost, other.waste_cost)

    def metrics(self) -> Metrics:
        return {
            "quantity": self.quantity,
            "mean_full_price_sales": _mean(self.full),
            "mean_discount_sales": _mean(self.discounted),
            "mean_waste_units": _mean(self.waste),
            "mean_revenue_rub": _rub(self.revenue),
            "batch_cost_rub": _rub(self.cost),
            "mean_waste_cost_rub": _rub(self.waste_cost),
            "mean_margin_rub": _rub(self.margin),
        }


def _evaluate_dish(
    dish: Dish, quantity: int, times: list[str], scenarios: list[Scenario]
) -> tuple[_Totals, DishResult]:
    totals = _Totals(quantity=quantity)
    shortages: list[Shortage] = []
    discount_bps = (
        dish.get("markdown_discount_bps", DEFAULT_MARKDOWN_DISCOUNT_BPS)
        if dish["discountable"]
        else 0
    )
    has_markdown = discount_bps > 0
    available_from = dish.get("available_from", times[0])
    for scenario in scenarios:
        remaining = quantity
        opening_stock = dish.get("opening_stock_units", 0)
        unmet = 0
        first = None
        for t, demand in zip(times, scenario["demand"][dish["sku"]], strict=True):
            sold_stock = min(demand, opening_stock) if t < dish["expires_at"] else 0
            opening_stock -= sold_stock
            sold_new = (
                min(demand - sold_stock, remaining)
                if available_from <= t < dish["expires_at"]
                else 0
            )
            remaining -= sold_new
            sold = sold_stock + sold_new
            if t < MARKDOWN_AT and demand > sold:
                if first is None:
                    first = t
                unmet += demand - sold
            if t >= MARKDOWN_AT and has_markdown:
                totals.discounted += sold
            else:
                totals.full += sold
        # Unsellable units stay in remaining, so expiry and closing
        # cannot double count them.
        totals.waste += remaining + opening_stock
        if first is not None:
            shortages.append(
                {
                    "scenario_id": scenario["id"],
                    "first_interval": first,
                    "unmet_before_markdown": unmet,
                }
            )

    price = dish["price_kopecks"]
    discounted_price = (
        None if price is None else apply_discount_kopecks(price, discount_bps)
    )
    totals.revenue = _sum(
        _cost(totals.full, price), _cost(totals.discounted, discounted_price)
    )
    totals.cost = _cost(quantity * SCENARIO_COUNT, dish["cost_kopecks"])
    totals.waste_cost = _cost(totals.waste, dish["cost_kopecks"])
    availability_known = dish.get("availability_known", True)
    return totals, {
        "workshop": dish["workshop"],
        "popular": dish["popular"],
        "metrics": totals.metrics(),
        "shortage_count": len(shortages) if availability_known else None,
        "shortage_rate": _mean(len(shortages)) if availability_known else None,
        "shortages": shortages if availability_known else [],
    }


def evaluate_orders(request: Request) -> Evaluation:
    """Evaluate three complete quantity maps without modifying the request."""
    validate(request)
    dishes = sorted(request["dishes"], key=lambda d: d["sku"])
    scenarios = sorted(request["scenarios"], key=lambda s: s["id"])
    has_hits = any(d["popular"] for d in dishes)
    warnings = [] if has_hits else ["no_popular_dishes"]
    for dish in dishes:
        if dish["price_kopecks"] is None:
            warnings.append(f"missing_price:{dish['sku']}")
        if dish["cost_kopecks"] is None:
            warnings.append(f"missing_cost:{dish['sku']}")
        if not dish.get("availability_known", True):
            warnings.append(f"unknown_availability:{dish['sku']}")

    workshop_names = sorted({dish["workshop"] for dish in dishes})
    options: dict[str, OptionResult] = {}
    scores: dict[str, tuple[int, int]] = {}
    for option in sorted(request["options"], key=lambda o: o["id"]):
        items = {}
        workshops = {name: _Totals() for name in workshop_names}
        violations = {}
        unknown_risk_skus: list[str] = []
        for dish in dishes:
            sku = dish["sku"]
            totals, item = _evaluate_dish(
                dish, option["quantities"][sku], request["interval_starts"], scenarios
            )
            items[sku] = item
            workshops[dish["workshop"]].add(totals)
            if dish["popular"]:
                if item["shortage_count"] is None:
                    unknown_risk_skus.append(sku)
                elif item["shortage_count"] > MAX_SHORTAGES:
                    violations[sku] = item["shortage_count"]

        total = _Totals()
        for shop in workshops.values():
            total.add(shop)
        eligible = has_hits and not violations and not unknown_risk_skus
        margin, waste_cost = total.margin, total.waste_cost
        options[option["id"]] = {
            "dishes": items,
            "workshops": {name: shop.metrics() for name, shop in workshops.items()},
            "total": total.metrics(),
            "violations": violations,
            "unknown_risk_skus": unknown_risk_skus,
            "eligible": eligible,
            "requires_reason": bool(violations or unknown_risk_skus),
            "financials_available": margin is not None and waste_cost is not None,
        }
        if eligible and margin is not None and waste_cost is not None:
            scores[option["id"]] = (margin, -waste_cost)

    eligible_count = sum(o["eligible"] for o in options.values())
    blocked_only_by_unknown_risk = any(
        not o["violations"] and bool(o["unknown_risk_skus"]) for o in options.values()
    )
    winners: list[str] = []
    if not has_hits:
        reason = "no_popular_dishes"
    elif not eligible_count:
        reason = (
            "unknown_popular_risk"
            if blocked_only_by_unknown_risk
            else "no_eligible_option"
        )
    elif len(scores) < eligible_count:
        reason = "missing_financial_data"
    else:
        best = max(scores.values())
        winners = sorted(code for code, score in scores.items() if score == best)
        if len(winners) > 1:
            reason = "equivalent_options"
        elif sum(score[0] == best[0] for score in scores.values()) > 1:
            reason = "lower_waste_cost"
        else:
            reason = "highest_margin"

    return {
        "branch_id": request["branch_id"],
        "delivery_date": request["delivery_date"],
        "timezone": request["timezone"],
        "data_version": request["data_version"],
        "rules_version": RULES_VERSION,
        "scenario_count": SCENARIO_COUNT,
        "max_shortages": MAX_SHORTAGES,
        "options": options,
        "recommended_id": winners[0] if winners else None,
        "equivalent_ids": winners if len(winners) > 1 else [],
        "reason_code": reason,
        "warnings": warnings,
    }
