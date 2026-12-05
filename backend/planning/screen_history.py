"""Capture only historical facts that were available at the planning cutoff."""

from datetime import timedelta

from backend.planning.models import DailyPlan, DailySalesFact
from backend.storage.models import Order


def comparison_periods(
    plan: DailyPlan, skus: list[str], *, with_history: bool
) -> list[dict]:
    latest = plan.order_date - timedelta(days=1)
    sales = {}
    orders = {}
    if with_history:
        facts = list(
            DailySalesFact.objects.filter(
                branch=plan.branch,
                sale_date__range=(latest - timedelta(days=29), latest),
                closed_at__lte=plan.as_of,
                updated_at__lte=plan.as_of,
            ).values(
                "sale_date",
                "dish__sku_code",
                "qty_full_price",
                "qty_promo",
                "qty_markdown",
                "is_store_closed",
                "is_stockout",
                "availability_known",
                "qty_received",
            )
        )
        if facts:
            latest = max(fact["sale_date"] for fact in facts)
        for fact in facts:
            key = (fact["sale_date"], fact["dish__sku_code"])
            if fact["is_store_closed"]:
                sales[key] = 0
            elif (
                fact["availability_known"]
                and not fact["is_stockout"]
                and fact["qty_received"]
            ):
                sales[key] = (
                    fact["qty_full_price"] + fact["qty_promo"] + fact["qty_markdown"]
                )
        orders = dict(
            Order.objects.filter(
                branch_id=plan.branch.code,
                delivery_date__range=(latest - timedelta(days=29), latest),
                confirmed_at__lte=plan.as_of,
            ).values_list("delivery_date", "quantities")
        )
    result = []
    for span in (1, 7, 30):
        start = latest - timedelta(days=span - 1)
        days = [start + timedelta(days=index) for index in range(span)]
        demand = {}
        ordered = {}
        for sku in skus:
            demand[sku] = _mean([sales.get((day, sku)) for day in days])
            ordered[sku] = _mean([orders.get(day, {}).get(sku) for day in days])
        result.append(
            {
                "days": span,
                "start_date": start.isoformat(),
                "end_date": latest.isoformat(),
                "demand_units_per_day": demand,
                "ordered_units_per_day": ordered,
            }
        )
    return result


def _mean(values: list[int | None]) -> float | None:
    known = [value for value in values if value is not None]
    return sum(known) / len(values) if len(known) == len(values) else None
