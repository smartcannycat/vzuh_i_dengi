"""Validate the complete selection before producing any transfer orders."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.transfers import (
    CatalogRoute,
    PlanRef,
    Submission,
    TransferHeader,
    TransferLine,
)


class InvalidSelection(ValueError):
    def __init__(self, code: str, sku: str | None = None):
        self.code = code
        self.sku = sku
        super().__init__(f"{code}: {sku}" if sku is not None else code)


def _valid_ref(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def _check_plan(plan: PlanRef) -> None:
    if (
        not all(map(_valid_ref, (plan.order_id, plan.branch_id, plan.timezone)))
        or type(plan.version) is not int
        or plan.version < 1
        or type(plan.order_date) is not date
        or type(plan.delivery_date) is not date
        or plan.delivery_date < plan.order_date
    ):
        raise InvalidSelection("invalid_plan")
    try:
        ZoneInfo(plan.timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidSelection("invalid_timezone") from exc


def _check_route(route: CatalogRoute) -> None:
    header = route.header
    if not isinstance(header, TransferHeader):
        raise InvalidSelection("incomplete_route", route.sku)
    refs = (
        route.workshop_id,
        route.item_ref,
        route.unit_ref,
        route.route_version,
        header.organization_ref,
        header.sender_warehouse_ref,
        header.recipient_warehouse_ref,
        header.menu_ref,
        header.purpose_ref,
    )
    at = header.delivery_time
    if (
        not all(map(_valid_ref, refs))
        or not isinstance(at, time)
        or at.tzinfo is not None
        or at.second
        or at.microsecond
        or header.sender_warehouse_ref == header.recipient_warehouse_ref
    ):
        raise InvalidSelection("incomplete_route", route.sku)


def prepare_submissions(
    plan: PlanRef,
    quantities: Mapping[str, int],
    *,
    reviewed: Mapping[str, CatalogRoute],
    current: Iterable[CatalogRoute],
) -> tuple[Submission, ...]:
    """Compare reviewed routes to the live catalog without mutating the draft."""
    _check_plan(plan)
    selected = {}
    for sku, quantity in quantities.items():
        if not _valid_ref(sku):
            raise InvalidSelection("invalid_sku")
        if type(quantity) is not int or quantity < 0:
            raise InvalidSelection("invalid_quantity", sku)
        if quantity:
            selected[sku] = quantity
    if not selected:
        raise InvalidSelection("empty_order")

    routes = {}
    for route in current:
        if (
            route.sku not in selected
            or route.branch_id != plan.branch_id
            or route.delivery_date != plan.delivery_date
        ):
            continue
        if route.sku in routes:
            raise InvalidSelection("ambiguous_route", route.sku)
        routes[route.sku] = route

    headers: dict[str, TransferHeader] = {}
    lines: dict[str, list[TransferLine]] = defaultdict(list)
    items = set()
    for sku in sorted(selected):
        if sku not in routes:
            raise InvalidSelection("missing_route", sku)
        route = routes[sku]
        _check_route(route)
        if reviewed.get(sku) != route:
            raise InvalidSelection("route_changed", sku)
        workshop = route.workshop_id
        if headers.setdefault(workshop, route.header) != route.header:
            raise InvalidSelection("incompatible_header", sku)
        key = (workshop, route.item_ref)
        if key in items:
            raise InvalidSelection("duplicate_item", sku)
        items.add(key)
        lines[workshop].append(
            TransferLine(
                sku, route.item_ref, route.unit_ref, route.route_version, selected[sku]
            )
        )

    return tuple(
        Submission(plan, workshop, headers[workshop], tuple(lines[workshop]))
        for workshop in sorted(lines)
    )
