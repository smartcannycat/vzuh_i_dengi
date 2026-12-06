"""Reconcile confirmed orders and compare local trading periods."""

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from itertools import chain

from django.db import transaction
from django.db.models import Prefetch, Q

from backend.catalog.models import Branch
from backend.reporting.facts import Measures, Trading, combine, delivery_lines
from backend.reporting.imports import SALE_KINDS, WRITEOFF_KINDS
from backend.storage.models import Order, ReconciliationDay, TradingFact, TransferJob

DELIVERY_METRICS = (
    "ordered_units",
    "shipped_units",
    "received_units",
    "shortfall_units",
)
COMMERCE_METRICS = (
    "sold_units",
    "revenue_kopecks",
    "writeoff_units",
    "writeoff_cost_kopecks",
    *(f"sold_{kind}_units" for kind in SALE_KINDS),
    *(
        f"writeoff_{kind}_{attribute}"
        for kind in WRITEOFF_KINDS
        for attribute in ("units", "cost_kopecks")
    ),
)
AVAILABILITY_METRIC = "popular_unavailable_seconds"
METRICS = (*DELIVERY_METRICS, *COMMERCE_METRICS, AVAILABILITY_METRIC)


def trading_days_with_facts():
    return ReconciliationDay.objects.prefetch_related(
        Prefetch("facts", queryset=TradingFact.objects.select_related("dish"))
    )


def confirmed_orders_with_movements():
    return Order.objects.filter(confirmed_at__isnull=False).prefetch_related(
        Prefetch(
            "submissions",
            queryset=TransferJob.objects.select_related(
                "movement_close"
            ).prefetch_related("movement_facts"),
        )
    )


def order_report(order: Order) -> dict:
    # Publishers take the same lock. Fetch the complete snapshot before
    # calculating the report so we do not hold it during aggregation.
    with transaction.atomic():
        branch = (
            Branch.objects.select_for_update(no_key=True)
            .filter(code=order.branch_id)
            .first()
        )
        order = confirmed_orders_with_movements().get(pk=order.pk)
        day = (
            trading_days_with_facts()
            .filter(branch=branch, date=order.delivery_date)
            .first()
            if branch is not None
            else None
        )
    trading = Trading(day)
    items = []
    for line in delivery_lines(order):
        unavailable, intervals = trading.availability(line.sku)
        measures = {**line.measures, **trading.commerce(line.sku)}
        if line.sku in order.popular_risk_cases:
            measures[AVAILABILITY_METRIC] = unavailable
        items.append(
            {
                "sku": line.sku,
                "workshop_id": line.submission.workshop_id if line.submission else None,
                "submission_id": str(line.submission.pk) if line.submission else None,
                "metrics": measures,
                "unavailability": intervals,
            }
        )
    return {
        "order_id": order.pk,
        "version": order.version,
        "branch_id": order.branch_id,
        "delivery_date": order.delivery_date,
        "timezone": order.timezone,
        "day_status": _day_status(day),
        "items": items,
        "workshops": [
            {
                "submission_id": str(job.pk),
                "workshop_id": job.workshop_id,
                "document_ref": job.document_ref,
                "shipment_closed_at": getattr(
                    getattr(job, "movement_close", None), "shipment_closed_at", None
                ),
                "receipt_closed_at": getattr(
                    getattr(job, "movement_close", None), "receipt_closed_at", None
                ),
            }
            for job in sorted(order.submissions.all(), key=lambda job: job.workshop_id)
            if job.version == order.version
        ],
    }


def _day_status(day: ReconciliationDay | None) -> str:
    if day is None:
        return "missing"
    if not day.is_open:
        return "closed"
    return "final" if day.is_final else "pending"


def _incomplete_reason(metric: str, trading: Trading) -> str:
    if trading.day is None:
        return "calendar_missing"
    if not trading.day.is_final:
        return "trading_day_pending"
    if metric in DELIVERY_METRICS:
        return "delivery_incomplete"
    if metric == AVAILABILITY_METRIC:
        return "availability_incomplete"
    return (
        "writeoffs_incomplete" if metric.startswith("writeoff_") else "sales_incomplete"
    )


def _day_report(
    local_date: date, day: ReconciliationDay | None, order: Order | None
) -> dict:
    trading = Trading(day)
    measures: Measures = {}
    reasons = {}
    status = _day_status(day)
    if status != "closed":
        measures.update(trading.commerce())
        lines = delivery_lines(order) if order else []
        measures.update(
            {
                key: combine(
                    (line.measures[key] for line in lines),
                    empty_known=trading.final and order is None,
                )
                for key in DELIVERY_METRICS
            }
        )
        measures[AVAILABILITY_METRIC] = trading.popular_availability(
            set(order.popular_risk_cases) if order else set()
        )
        reasons = {
            key: _incomplete_reason(key, trading)
            for key, measure in measures.items()
            if not measure.complete
        }
    return {
        "date": local_date,
        "status": status,
        "order_id": order.pk if order else None,
        "metrics": measures,
        "incomplete_reasons": reasons,
    }


def _format(number: Fraction | None) -> str | None:
    if number is None:
        return None
    rounded = (Decimal(number.numerator) / Decimal(number.denominator)).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )
    return format(rounded if rounded else abs(rounded), "f")


def _period(
    first: date, last: date, daily: Iterable[dict]
) -> tuple[dict, dict[str, Fraction | None]]:
    days = list(daily)
    working_days = sum(day["status"] in ("pending", "final") for day in days)
    unknown_days = sum(day["status"] == "missing" for day in days)
    averages = {}
    metrics = {}
    for key in METRICS:
        known = [
            day["metrics"][key].value
            for day in days
            if key in day["metrics"] and day["metrics"][key].value is not None
        ]
        full = [
            day["metrics"][key].value
            for day in days
            if day["status"] == "final" and day["metrics"][key].complete
        ]
        mean = Fraction(sum(full), len(full)) if full else None
        averages[key] = mean
        all_closed = not working_days and not unknown_days
        metrics[key] = {
            "total": sum(known) if known or all_closed else None,
            "complete": not unknown_days and len(full) == working_days,
            "complete_days": len(full),
            "mean_per_working_day": _format(mean),
        }
    return {
        "date_from": first,
        "date_to": last,
        "working_days": working_days,
        "unknown_days": unknown_days,
        "metrics": metrics,
        "days": days,
    }, averages


def _dates(bounds: tuple[date, date]) -> Iterable[date]:
    first, last = bounds
    return (first + timedelta(days=i) for i in range((last - first).days + 1))


def branch_report(
    branch_id: str, period: tuple[date, date], comparison: tuple[date, date] | None
) -> dict | None:
    with transaction.atomic():
        branch = (
            Branch.objects.select_for_update(no_key=True).filter(code=branch_id).first()
        )
        if branch is None:
            return None
        dates = Q(date__range=period)
        deliveries = Q(delivery_date__range=period)
        if comparison:
            dates |= Q(date__range=comparison)
            deliveries |= Q(delivery_date__range=comparison)
        days = {
            day.date: day
            for day in trading_days_with_facts().filter(dates, branch=branch)
        }
        orders = {
            order.delivery_date: order
            for order in confirmed_orders_with_movements().filter(
                deliveries, branch_id=branch.code
            )
        }
    daily = {
        local_date: _day_report(
            local_date, days.get(local_date), orders.get(local_date)
        )
        for local_date in dict.fromkeys(
            chain(_dates(period), _dates(comparison) if comparison else ())
        )
    }
    current, means = _period(*period, (daily[day] for day in _dates(period)))
    previous = None
    changes = None
    if comparison:
        previous, baseline = _period(
            *comparison, (daily[day] for day in _dates(comparison))
        )
        changes = {}
        for key in METRICS:
            average, base = means[key], baseline[key]
            delta = average - base if average is not None and base is not None else None
            changes[key] = {
                "mean_delta": _format(delta),
                "percent_delta": _format(
                    100 * delta / abs(base) if delta is not None and base else None
                ),
            }
    return {
        "branch_id": branch.code,
        "timezone": branch.timezone,
        "period": current,
        "comparison": previous,
        "changes": changes,
    }
