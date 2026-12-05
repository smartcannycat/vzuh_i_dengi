"""Confirm a reviewed draft and persist its transfer jobs atomically."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Literal

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from backend.access import can_manage_branch
from backend.service.submissions import InvalidSelection, prepare_submissions
from backend.storage.models import DeliveryRouting, Order, TransferJob
from backend.storage.snapshots import restore_route, route_snapshot
from backend.transfers import CatalogRoute, PlanRef

SCENARIO_COUNT = 20
MAX_SHORTAGE_CASES = 2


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
    orders = Order.objects.select_for_update() if lock else Order.objects
    order = orders.filter(pk=order_id).first()
    if order is None:
        raise OrderRejection("not_found", "order_not_found")
    if not can_manage_branch(actor, order.branch_id):
        raise OrderRejection("forbidden", "branch_access_denied")
    return order


def read_order(order_id: str, actor: AbstractBaseUser) -> Order:
    return _manager_order(order_id, actor)


def _require_version(order: Order, version: int) -> None:
    if type(version) is not int or order.version != version:
        raise OrderRejection("conflict", "stale_version")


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
            if count is not None and count > MAX_SHORTAGE_CASES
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

    reason = reason.strip()
    unknown_risk_reason = unknown_risk_reason.strip()
    _require_reasons(order, reason, unknown_risk_reason)
    routing = (
        DeliveryRouting.objects.select_for_update()
        .filter(branch_id=order.branch_id, delivery_date=order.delivery_date)
        .first()
    )
    if routing is None:
        raise OrderRejection("conflict", "routing_unavailable")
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
        current = [restore_route(data) for data in routing.routes]
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise OrderRejection("conflict", "routing_unavailable") from exc
    try:
        submissions = prepare_submissions(
            plan, order.quantities, reviewed=reviewed, current=current
        )
    except InvalidSelection as exc:
        kind = "conflict" if exc.code == "route_changed" else "invalid"
        skus = (exc.sku,) if exc.sku else ()
        raise OrderRejection(kind, exc.code, skus=skus) from exc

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
    return order, True
