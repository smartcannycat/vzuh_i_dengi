"""Confirm a reviewed draft and persist its transfer jobs atomically."""

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from backend.access import can_manage_branch
from backend.orders.models import MAX_SHORTAGES, SCENARIO_COUNT
from backend.planning.models import DailyPlan
from backend.service.catalog_routing import selected_catalog_routes
from backend.service.submissions import InvalidSelection, prepare_submissions
from backend.storage.models import DeliveryRouting, Order, TransferJob
from backend.storage.snapshots import restore_route, route_snapshot
from backend.transfers import CatalogRoute, PlanRef


class OrderRejection(Exception):
    def __init__(
        self,
        kind: Literal["not_found", "forbidden", "conflict", "invalid"],
        code: str,
        *,
        skus: tuple[str, ...] = (),
        workshop_id: str | None = None,
    ):
        super().__init__(code)
        self.kind = kind
        self.code = code
        self.skus = skus
        self.workshop_id = workshop_id


def _manager_order(
    order_id: str, actor: AbstractBaseUser, *, lock: bool = False
) -> Order:
    # Read the revision and its calculation in the same snapshot. Writes
    # lock only the order, since legacy orders can lack a calculation.
    orders = (
        Order.objects.select_for_update()
        if lock
        else Order.objects.select_related("calculation")
    )
    order = orders.filter(pk=order_id).first()
    if order is None:
        raise OrderRejection("not_found", "order_not_found")
    if not can_manage_branch(actor, order.branch_id):
        raise OrderRejection("forbidden", "branch_access_denied")
    return order


def read_order(order_id: str, actor: AbstractBaseUser, *, lock: bool = False) -> Order:
    return _manager_order(order_id, actor, lock=lock)


def _require_version(order: Order, version: int) -> None:
    if type(version) is not int or order.version != version:
        raise OrderRejection("conflict", "stale_version")


def _routing(branch_id: str, delivery_date: date) -> DeliveryRouting:
    routing = (
        DeliveryRouting.objects.select_for_update()
        .filter(branch_id=branch_id, delivery_date=delivery_date)
        .first()
    )
    if routing is None:
        raise OrderRejection("conflict", "routing_unavailable")
    return routing


def _linked_draft_plan(order: Order) -> DailyPlan | None:
    if order.daily_plan_id is None:
        return None
    plan = DailyPlan.objects.select_for_update().get(pk=order.daily_plan_id)
    if plan.status != DailyPlan.Status.DRAFT or plan.version != order.version:
        raise OrderRejection("conflict", "stale_plan")
    return plan


def _selection_error(exc: InvalidSelection) -> OrderRejection:
    kind = "conflict" if exc.code == "route_changed" else "invalid"
    return OrderRejection(kind, exc.code, skus=(exc.sku,) if exc.sku else ())


@transaction.atomic
def create_plan_draft(
    plan_id: UUID,
    actor: AbstractBaseUser,
    *,
    version: int,
    calculation_id: str,
    quantities: Mapping[str, int],
    popular_risk_cases: Mapping[str, int | None],
) -> Order:
    """Save an evaluated order for a plan using its live catalog assignments."""
    plan = (
        DailyPlan.objects.select_related("branch")
        .select_for_update(of=("self",))
        .filter(pk=plan_id)
        .first()
    )
    if plan is None:
        raise OrderRejection("not_found", "plan_not_found")
    branch = plan.branch
    if not can_manage_branch(actor, branch.code):
        raise OrderRejection("forbidden", "branch_access_denied")
    if plan.version != version:
        raise OrderRejection("conflict", "stale_plan")
    return store_locked_draft(
        plan,
        calculation_id=calculation_id,
        quantities=quantities,
        popular_risk_cases=popular_risk_cases,
    )


def store_locked_draft(
    plan: DailyPlan,
    *,
    calculation_id: str,
    quantities: Mapping[str, int],
    popular_risk_cases: Mapping[str, int | None],
    planned_routes: Mapping[str, Mapping[str, str]] | None = None,
) -> Order:
    """Store the initial quantities while the caller holds the daily plan lock."""
    if plan.status != DailyPlan.Status.DRAFT:
        raise OrderRejection("conflict", "stale_plan")
    branch = plan.branch
    version = plan.version
    if Order.objects.filter(
        branch_id=branch.code, delivery_date=plan.delivery_date
    ).exists():
        raise OrderRejection("conflict", "draft_exists")
    routing = _routing(branch.code, plan.delivery_date)
    ref = PlanRef(
        str(plan.pk),
        version,
        branch.code,
        plan.order_date,
        plan.delivery_date,
        branch.timezone,
    )
    try:
        selected = [sku for sku, quantity in quantities.items() if quantity]
        routes = selected_catalog_routes(
            plan, routing, selected if planned_routes is None else planned_routes.keys()
        )
        if planned_routes is not None:
            for sku, planned in planned_routes.items():
                route = routes.get(sku)
                if route is None or (
                    route.workshop_id != planned["workshop"]
                    or route.item_ref != planned["onec_nomenclature_code"]
                    or route.header.sender_warehouse_ref != planned["warehouse_1c"]
                ):
                    raise InvalidSelection("route_changed", sku)
        if selected or planned_routes is None:
            prepare_submissions(
                ref, quantities, reviewed=routes, current=routes.values()
            )
    except InvalidSelection as exc:
        raise _selection_error(exc) from exc
    return Order.objects.create(
        id=ref.order_id,
        daily_plan=plan,
        branch_id=ref.branch_id,
        order_date=ref.order_date,
        delivery_date=ref.delivery_date,
        timezone=ref.timezone,
        version=version,
        calculation_id=calculation_id,
        assessment_version=version,
        quantities=dict(quantities),
        popular_risk_cases=dict(popular_risk_cases),
        reviewed_routes={sku: route_snapshot(route) for sku, route in routes.items()},
    )


@transaction.atomic
def replace_draft(
    order_id: str,
    actor: AbstractBaseUser,
    *,
    version: int,
    calculation_id: str,
    quantities: Mapping[str, int],
    reviewed_routes: Mapping[str, CatalogRoute],
    popular_risk_cases: Mapping[str, int | None],
) -> Order:
    """Store an already evaluated revision supplied by the server's drafting flow."""
    order = _manager_order(order_id, actor, lock=True)
    if order.confirmed_at is not None:
        raise OrderRejection("conflict", "order_confirmed")
    _require_version(order, version)
    plan = _linked_draft_plan(order)
    order.version += 1
    order.calculation_id = calculation_id
    order.assessment_version = order.version
    order.quantities = dict(quantities)
    order.reviewed_routes = {
        sku: route_snapshot(route) for sku, route in reviewed_routes.items()
    }
    order.popular_risk_cases = dict(popular_risk_cases)
    order.save(
        update_fields=[
            "version",
            "calculation_id",
            "assessment_version",
            "quantities",
            "reviewed_routes",
            "popular_risk_cases",
        ]
    )
    if plan is not None:
        plan.version = order.version
        plan.save(update_fields=["version", "updated_at"])
    return order


def _require_reasons(order: Order, reason: str, unknown_risk_reason: str) -> None:
    cases = order.popular_risk_cases
    if (
        order.assessment_version != order.version
        or not order.calculation_id
        or not isinstance(cases, dict)
        or any(
            count is not None
            and (type(count) is not int or not 0 <= count <= SCENARIO_COUNT)
            for count in cases.values()
        )
    ):
        raise OrderRejection("conflict", "stale_assessment")
    elevated = tuple(
        sorted(
            sku
            for sku, count in cases.items()
            if count is not None and count > MAX_SHORTAGES
        )
    )
    unknown = tuple(sorted(sku for sku, count in cases.items() if count is None))
    if elevated and not reason:
        raise OrderRejection("invalid", "risk_reason_required", skus=elevated)
    if unknown and not unknown_risk_reason:
        raise OrderRejection("invalid", "unknown_risk_reason_required", skus=unknown)


def _parse_aware_datetime(value: object) -> datetime | None:
    try:
        timestamp = parse_datetime(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return timestamp if timestamp is not None and timezone.is_aware(timestamp) else None


def _check_windows(
    routing: DeliveryRouting, workshops: Iterable[str], now: datetime
) -> None:
    windows = routing.submission_windows
    for workshop_id in workshops:
        window = windows.get(workshop_id) if isinstance(windows, dict) else None
        opened = (
            _parse_aware_datetime(window.get("opens_at"))
            if isinstance(window, dict)
            else None
        )
        closed = (
            _parse_aware_datetime(window.get("closes_at"))
            if isinstance(window, dict)
            else None
        )
        if opened is None or closed is None or opened >= closed:
            raise OrderRejection(
                "conflict", "window_unconfigured", workshop_id=workshop_id
            )
        if not opened <= now < closed:
            raise OrderRejection("conflict", "window_closed", workshop_id=workshop_id)


@transaction.atomic
def confirm_order(
    order_id: str,
    actor: AbstractBaseUser,
    *,
    version: int,
    reason: str = "",
    unknown_risk_reason: str = "",
) -> tuple[Order, bool]:
    """Return the order and whether this call confirmed it for the first time."""
    order = _manager_order(order_id, actor, lock=True)
    _require_version(order, version)
    if order.confirmed_at is not None:
        return order, False
    if not any(order.quantities.values()):
        raise OrderRejection("invalid", "empty_order")

    reason = reason.strip()
    unknown_risk_reason = unknown_risk_reason.strip()
    _require_reasons(order, reason, unknown_risk_reason)
    daily_plan = _linked_draft_plan(order)
    routing = _routing(order.branch_id, order.delivery_date)
    plan = PlanRef(
        order.pk,
        order.version,
        order.branch_id,
        order.order_date,
        order.delivery_date,
        order.timezone,
    )
    try:
        reviewed = {
            sku: restore_route(data) for sku, data in order.reviewed_routes.items()
        }
        current = (
            [restore_route(data) for data in routing.routes]
            if daily_plan is None
            else []
        )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise OrderRejection("conflict", "routing_unavailable") from exc
    try:
        if daily_plan is not None:
            current = selected_catalog_routes(
                daily_plan,
                routing,
                [sku for sku, qty in order.quantities.items() if qty],
            ).values()
        submissions = prepare_submissions(
            plan, order.quantities, reviewed=reviewed, current=current
        )
    except InvalidSelection as exc:
        if exc.code == "missing_route" and exc.sku in reviewed:
            raise OrderRejection("conflict", "route_changed", skus=(exc.sku,)) from exc
        raise _selection_error(exc) from exc

    now = timezone.now()
    _check_windows(routing, (sub.workshop_id for sub in submissions), now)
    order.confirmed_at = now
    order.confirmed_by = actor
    order.reason = reason
    order.unknown_risk_reason = unknown_risk_reason
    order.save(
        update_fields=["confirmed_at", "confirmed_by", "reason", "unknown_risk_reason"]
    )
    TransferJob.objects.bulk_create(
        [
            TransferJob(
                id=sub.submission_id,
                order=order,
                version=version,
                workshop_id=sub.workshop_id,
                payload=sub.payload(),
                next_attempt_at=now,
            )
            for sub in submissions
        ]
    )
    if daily_plan is not None:
        daily_plan.status = DailyPlan.Status.CONFIRMED
        daily_plan.save(update_fields=["status", "updated_at"])
    return order, True
