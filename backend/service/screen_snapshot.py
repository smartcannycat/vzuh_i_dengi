"""Freeze the supply plan data used by the manager API."""

import math
from datetime import date

from backend.orders.models import OptionResult, Request
from backend.planning.models import DailyPlan
from backend.planning.screen_history import comparison_periods
from backend.storage.models import Order
from backend.storage.snapshots import restore_route

EVENT_KINDS = {
    "holiday": "calendar",
    "weather": "weather",
    "payday": "payday",
    "promotion": "campaign",
    "event": "event",
    "offer": "offer",
    "social": "social",
}


def _known_factors(
    events: list[dict] | None, delivery_date: date, skus: set[str]
) -> list[dict] | None:
    if events is None:
        return None
    factors = []
    day = delivery_date.isoformat()
    for event in events:
        kind = EVENT_KINDS.get(event["kind"])
        details = event["details"]
        if kind is None or not isinstance(details, dict):
            continue
        sku = details.get("sku")
        if sku is not None and (not isinstance(sku, str) or sku not in skus):
            continue
        try:
            start = date.fromisoformat(details.get("start_date", day))
            end = date.fromisoformat(details.get("end_date", day))
        except (ValueError, TypeError):
            continue
        if not start <= delivery_date <= end:
            continue
        impact = details.get("impact_units")
        factors.append(
            {
                "factor_id": event["event_key"],
                "kind": kind,
                "name": str(details.get("name") or event["event_key"]),
                "sku": sku,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "impact_units": impact
                if type(impact) in (float, int) and math.isfinite(impact)
                else None,
            }
        )
    return factors


def screen_snapshot(
    plan: DailyPlan,
    order: Order,
    request: Request,
    events: list[dict] | None = None,
    *,
    with_history: bool = False,
) -> dict:
    skus = [dish["sku"] for dish in request["dishes"]]
    workshops = {dish["workshop"] for dish in request["dishes"]}
    by_workshop = {shop: set() for shop in workshops}
    for snapshot in order.reviewed_routes.values():
        route = restore_route(snapshot)
        if route.workshop_id in by_workshop:
            by_workshop[route.workshop_id].add(
                route.header.delivery_time.isoformat(timespec="minutes")
            )
    demo = order.branch_id == "demo" or order.branch_id.startswith("demo-")
    return {
        "branch_name": plan.branch.name,
        "data_mode": "demo" if demo else "live",
        "delivery_times_by_workshop": {
            shop: next(iter(times)) if len(times) == 1 else None
            for shop, times in sorted(by_workshop.items())
        },
        "comparison_periods": comparison_periods(plan, skus, with_history=with_history),
        "demand_factors": _known_factors(events, plan.delivery_date, set(skus)),
        # The synthetic fixture has only the ordered batch and no carryover.
        "opening_stock": dict.fromkeys(skus, 0) if demo else {},
    }


def screen_warnings(original: dict, result: OptionResult) -> list[str]:
    return [
        *original["warnings"],
        *(f"shortage_limit_exceeded:{sku}" for sku in sorted(result["violations"])),
    ]
