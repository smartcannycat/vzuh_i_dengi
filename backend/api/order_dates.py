"""List saved orders by the branch's local delivery date."""

from datetime import date, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from django.http import HttpRequest
from django.utils import timezone
from ninja import Query, Schema

from backend.access import can_manage_branch
from backend.api.orders import rejection
from backend.api.pagination import page
from backend.api.periods import AnalyticsPeriod, PageQuery, parse_period
from backend.catalog.models import Branch
from backend.reporting.overview import MAX_DATE, MIN_DATE
from backend.service.confirmation import OrderRejection
from backend.storage.models import Order


class OrderDateItem(Schema):
    order_id: str
    version: int
    order_date: date
    delivery_date: date
    status: Literal["draft", "confirmed"]


class OrderDateList(Schema):
    branch_id: str
    timezone: str
    period: AnalyticsPeriod
    items: list[OrderDateItem]
    next_cursor: str | None


def get_order_dates(request: HttpRequest, branch_id: str, selection: Query[PageQuery]):
    try:
        if not can_manage_branch(request.auth, branch_id):
            raise OrderRejection("forbidden", "branch_access_denied")
        branch = Branch.objects.filter(code=branch_id, is_active=True).first()
        if branch is None:
            raise OrderRejection("not_found", "branch_not_found")
        orders = Order.objects.filter(branch_id=branch_id).order_by(
            "-delivery_date", "pk"
        )
        bounds = parse_period(selection)
        if bounds is None:
            if selection.cursor is not None:
                raise OrderRejection("conflict", "cursor_expired")
            today = timezone.localdate(timezone=ZoneInfo(branch.timezone))
            latest = (
                orders.filter(delivery_date__range=(MIN_DATE, MAX_DATE))
                .values_list("delivery_date", flat=True)
                .first()
            )
            end = min(MAX_DATE, max(MIN_DATE, today, latest or today))
            bounds = max(MIN_DATE, end - timedelta(days=29)), end
        start, end = bounds
        rows = [
            {
                "order_id": pk,
                "version": version,
                "order_date": order_date,
                "delivery_date": delivery_date,
                "status": "confirmed" if confirmed_at is not None else "draft",
            }
            for pk, version, order_date, delivery_date, confirmed_at in orders.filter(
                delivery_date__range=bounds
            ).values_list(
                "pk", "version", "order_date", "delivery_date", "confirmed_at"
            )
        ]
        data = page(
            rows, selection.cursor, query=("order-dates", branch_id, start, end)
        )
    except OrderRejection as exc:
        return rejection(exc)
    return 200, {
        "branch_id": branch.code,
        "timezone": branch.timezone,
        "period": {"from": start, "to": end},
        **data,
    }
