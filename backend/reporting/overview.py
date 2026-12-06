"""Read the branch overview from the reconciliation facts and forecast publications."""

from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from backend.catalog.models import Branch
from backend.reporting.facts import (
    DeliveryLine,
    Measure,
    Trading,
    combine,
    delivery_lines,
    measured,
)
from backend.reporting.imports import SALE_KINDS
from backend.reporting.reconciliation import (
    confirmed_orders_with_movements,
    trading_days_with_facts,
)
from backend.storage.models import ForecastPublication, MovementClose, MovementFact

MIN_DATE = date(2020, 1, 1)
MAX_DATE = date(2099, 12, 31)
ONE_DAY = timedelta(days=1)
WRITE_OFF_GROUPS = {
    "surplus": ("Излишки", "surplus", None),
    "damage": ("Брак", "damage", None),
    "shortage": ("Недостача", "other", False),
    "marketing": ("Маркетинг", "marketing", False),
    "staff": ("Питание сотрудников", "staff_meals", False),
    "other": ("Прочие", "unclassified", None),
}
WRITE_OFF_CATEGORIES = (
    "surplus",
    "damage",
    "marketing",
    "staff_meals",
    "other",
    "unclassified",
)


def rubles(kopecks: int | None) -> str | None:
    return f"{Decimal(kopecks).scaleb(-2):.4f}" if kopecks is not None else None


def day_coverage(values: Iterable[Measure]) -> dict[str, int]:
    values = tuple(values)
    return {
        "covered_days": sum(m.value is not None for m in values),
        "complete_days": sum(m.complete for m in values),
    }


def _coverage_status(value: Measure, *, complete: bool) -> str:
    if value.value is None:
        return "none"
    return "complete" if complete else "partial"


def _observed(value: Measure) -> dict:
    return {
        "units": value.value,
        "coverage": _coverage_status(value, complete=value.complete),
    }


def _span(start: date, end: date) -> Iterable[date]:
    return (start + timedelta(days=n) for n in range((end - start).days + 1))


def default_period(branch: Branch) -> tuple[date, date]:
    zone = ZoneInfo(branch.timezone)
    from_time = datetime.combine(MIN_DATE, time.min, zone)
    to_time = datetime.combine(MAX_DATE + ONE_DAY, time.min, zone)
    movement = MovementFact.objects.filter(
        submission__order__branch_id=branch.code,
        occurred_at__gte=from_time,
        occurred_at__lt=to_time,
        quantity__isnull=False,
        voided=False,
    ).aggregate(last=Max("occurred_at"))["last"]
    ends = [movement.astimezone(zone).date()] if movement is not None else []
    closures = MovementClose.objects.filter(submission__order__branch_id=branch.code)
    for field in ("shipment_closed_at", "receipt_closed_at"):
        recent = closures.filter(
            **{f"{field}__gte": from_time, f"{field}__lt": to_time}
        ).aggregate(last=Max(field))["last"]
        if recent is not None:
            ends.append(recent.astimezone(zone).date())
    default = min(max(timezone.localdate(timezone=zone), MIN_DATE), MAX_DATE)
    recorded = trading_days_with_facts().filter(
        branch=branch, is_open=True, date__range=(MIN_DATE, MAX_DATE)
    )
    if ends:
        recorded = recorded.filter(date__gt=max(ends))
    for day in recorded.order_by("-date").iterator(chunk_size=14):
        trading = Trading(day)
        if any(m.value is not None for m in trading.commerce().values()) or (
            trading.ready("availability") or trading.by_stream.get("availability")
        ):
            ends.append(day.date)
            break
    last = max(ends, default=default)
    return max(MIN_DATE, last - timedelta(days=6)), last


def sales_series(
    first: date, last: date, data: dict[date, int | Decimal], complete: set[date]
) -> dict:
    days = (last - first).days + 1
    width = (days + 6) // 7
    buckets = []
    for offset in range(0, days, width):
        start = first + timedelta(days=offset)
        end = first + timedelta(days=min(offset + width, days) - 1)
        dates = [day for day in _span(start, end) if day in data]
        buckets.append(
            {
                "from": start,
                "to": end,
                "sold_units": sum(data[day] for day in dates) if dates else None,
                "covered_days": len(dates),
                "complete_days": len(complete.intersection(dates)),
            }
        )
    return {
        "total_units": sum(data.values()) if data else None,
        "covered_days": len(data),
        "complete_days": len(complete),
        "buckets": buckets,
    }


def _leaders(trading_days: list[Trading]) -> tuple[dict, int]:
    products: dict[str, str] = {}
    seen_trades = set()
    for trading in trading_days:
        for fact in trading.by_stream.get("sales", []):
            sku = fact.dish.sku_code
            products[sku] = fact.dish.name
            if fact.quantity or fact.amount_kopecks:
                seen_trades.add(sku)
    results = []
    for metric, response_key in (
        ("sold_units", "sold_units"),
        ("revenue_kopecks", "revenue_rub"),
    ):
        values = [
            (
                sku,
                combine(
                    trading.commerce(sku)[metric] for trading in trading_days
                ).value,
            )
            for sku in products
        ]
        rows = sorted(
            ((sku, value) for sku, value in values if value is not None),
            key=lambda row: (-row[1], row[0]),
        )
        results.append(
            [
                {
                    "sku": sku,
                    "name": products[sku],
                    response_key: rubles(value)
                    if metric == "revenue_kopecks"
                    else value,
                }
                for sku, value in rows[:6]
            ]
        )
    return {"sold": results[0], "revenue": results[1], "profit": []}, len(seen_trades)


def _writeoffs(
    commerce: dict[date, dict[str, Measure]], trading_days: list[Trading]
) -> dict:
    def totals(kinds: Iterable[str]) -> dict:
        kinds = tuple(kinds)
        units = [
            combine(row[f"writeoff_{kind}_units"] for kind in kinds)
            for row in commerce.values()
        ]
        costs = [
            combine(row[f"writeoff_{kind}_cost_kopecks"] for kind in kinds)
            for row in commerce.values()
        ]
        return {
            "units": combine(units).value,
            "cost_rub": rubles(combine(costs).value),
            "coverage": {"units": day_coverage(units), "cost_rub": day_coverage(costs)},
        }

    units = [m["writeoff_units"] for m in commerce.values()]
    costs = [m["writeoff_cost_kopecks"] for m in commerce.values()]
    present = {
        fact.category
        for trading in trading_days
        for fact in trading.by_stream.get("writeoffs", [])
    }
    causes = [
        {
            **totals((kind,)),
            "cause_code": kind,
            "name": label,
            "category": category,
            "is_spoilage": spoilage,
        }
        for kind, (label, category, spoilage) in WRITE_OFF_GROUPS.items()
        if kind in present
    ]
    causes.sort(
        key=lambda row: (row["units"] is None, -(row["units"] or 0), row["cause_code"])
    )
    return {
        "written_units": combine(units).value,
        "writeoff_cost_rub": rubles(combine(costs).value),
        "coverage": {
            "written_units": day_coverage(units),
            "writeoff_cost_rub": day_coverage(costs),
        },
        "causes": causes,
        "spoilage_signal": None,
        "writeoffs_by_category": {
            category: totals(
                kind
                for kind, config in WRITE_OFF_GROUPS.items()
                if config[1] == category
            )
            for category in WRITE_OFF_CATEGORIES
        },
    }


def _sales_mix(trading_days: list[Trading], net: list[Measure]) -> dict:
    def sales(
        extract: Callable[[int], int], category: str | None = None
    ) -> list[Measure]:
        return [
            measured(
                (
                    extract(fact.quantity) if fact.quantity is not None else None
                    for fact in day.by_stream.get("sales", [])
                    if category is None or fact.category == category
                ),
                ready=day.ready("sales"),
            )
            if day.feeds.get("sales", {}).get("basis") == "detail"
            else Measure()
            for day in trading_days
        ]

    metrics = {
        **{
            ("full_price_units" if kind == "regular" else f"{kind}_units"): sales(
                lambda value: max(0, value), kind
            )
            for kind in SALE_KINDS
        },
        "returned_units": sales(lambda value: max(0, -value)),
        "net_sold_units": net,
    }
    return {
        **{key: combine(values).value for key, values in metrics.items()},
        "coverage": {key: day_coverage(values) for key, values in metrics.items()},
    }


def fulfillment_summary(lines: list[DeliveryLine], *, empty_known: bool) -> dict:
    measures = {
        key: combine(
            (line.measures[f"{key}_units"] for line in lines), empty_known=empty_known
        )
        for key in ("ordered", "shipped", "received", "shortfall")
    }
    if not lines:
        status = "not_applicable" if empty_known else "unknown"
    elif measures["shortfall"].complete:
        status = "closed"
    elif any(
        line.measures["received_units"].value is not None
        or line.measures["shipped_units"].value is not None
        or getattr(
            getattr(line.submission, "movement_close", None), "receipt_closed_at", None
        )
        is not None
        for line in lines
        if not line.measures["shortfall_units"].complete
    ):
        status = "open"
    else:
        status = "unknown"
    return {
        key: _observed(measure)
        for key, measure in measures.items()
        if key != "shortfall"
    } | {
        "shortfall_units": measures["shortfall"].value
        if measures["shortfall"].complete
        else None,
        "reconciliation_status": status,
    }


def _availability(days: dict[date, Trading], orders: dict) -> dict:
    measures = [
        trading.popular_availability(
            set(orders[day].popular_risk_cases) if day in orders else set()
        )
        for day, trading in days.items()
    ]
    unavailable = combine(measures)
    stockout_days = sum(m.value is not None and m.value > 0 for m in measures)
    known_minutes = (unavailable.value + 30) // 60 if stockout_days else None
    return {
        # The feed certifies observed gaps without a timed trading schedule.
        "coverage": "none" if unavailable.value is None else "partial",
        "stockout_days": stockout_days or None,
        "unavailable_minutes": known_minutes,
        "observed_minutes": known_minutes,
        "expected_minutes": None,
    }


def _financials(
    sold: list[Measure], revenue: list[Measure], writeoffs: dict, traded_products: int
) -> dict | None:
    net_revenue = combine(revenue)
    if net_revenue.value is None:
        return None
    metric_coverage = dict.fromkeys(
        ("discount_rub", "receipts", "profit_rub", "sold_above_99_units"),
        day_coverage(()),
    )
    metric_coverage.update(
        revenue_rub=day_coverage(revenue), sold_units=day_coverage(sold)
    )
    return {
        **{key: value for key, value in writeoffs.items() if key != "coverage"},
        "covered_days": sum(
            net.value is not None or units.value is not None
            for net, units in zip(revenue, sold, strict=True)
        ),
        "coverage": metric_coverage,
        "revenue_rub": rubles(net_revenue.value),
        "discount_rub": None,
        "discount_percent": None,
        "receipts": None,
        "average_check_rub": None,
        "profit_rub": None,
        "profit_estimated": False,
        "profit_covered_products": 0,
        "profit_total_products": traded_products,
        "sold_units": combine(sold).value,
        "sold_above_99_units": None,
    }


def branch_overview(branch_id: str, bounds: tuple[date, date] | None) -> dict | None:
    with transaction.atomic():
        branch = (
            Branch.objects.select_for_update(no_key=True).filter(code=branch_id).first()
        )
        if branch is None:
            return None
        first, last = bounds or default_period(branch)
        days = list(
            trading_days_with_facts()
            .filter(branch=branch, date__range=(first, last))
            .order_by("date")
        )
        orders = {
            order.delivery_date: order
            for order in confirmed_orders_with_movements().filter(
                branch_id=branch_id, delivery_date__range=(first, last)
            )
        }
        published = list(
            ForecastPublication.objects.filter(
                order__branch_id=branch_id,
                order__delivery_date__range=(first, last),
                sold_units__isnull=False,
            )
            .select_related("order")
            .order_by("order__delivery_date")
        )

    trading = {day.date: Trading(day) for day in days if day.is_open}
    commerce = {day: facts.commerce() for day, facts in trading.items()}
    daily_sold = {day: row["sold_units"] for day, row in commerce.items()}
    net = list(daily_sold.values())
    data = {day: m.value for day, m in daily_sold.items() if m.value is not None}
    complete = {day for day in data if daily_sold[day].complete}
    forecast = {record.order.delivery_date: record.sold_units for record in published}
    comparable = complete.intersection(forecast)
    period_known = len(days) == (last - first).days + 1
    leaders, traded_products = _leaders(list(trading.values()))
    writeoffs = _writeoffs(commerce, list(trading.values()))
    return {
        "branch_id": branch.code,
        "branch_name": branch.name,
        "timezone": branch.timezone,
        "data_mode": "demo"
        if branch.code == "demo" or branch.code.startswith("demo-")
        else "live",
        "period": {"from": first, "to": last},
        "financials": _financials(
            net,
            [row["revenue_kopecks"] for row in commerce.values()],
            writeoffs,
            traded_products,
        ),
        "writeoffs": writeoffs,
        "sales_mix": _sales_mix(list(trading.values()), net),
        "popular_availability": _availability(trading, orders),
        "fulfillment": fulfillment_summary(
            [line for order in orders.values() for line in delivery_lines(order)],
            empty_known=period_known,
        ),
        "actual": sales_series(first, last, data, complete),
        "forecast": sales_series(first, last, forecast, set(forecast)),
        "daily_actual": [
            {
                "date": day,
                "sold_units": units,
                "coverage": "complete" if day in complete else "partial",
            }
            for day, units in data.items()
        ],
        "forecast_sources": [
            {
                "date": record.order.delivery_date,
                "calculation_id": record.calculation_id,
                "issued_at": record.issued_at,
                "as_of": record.as_of,
                "sold_units": record.sold_units,
            }
            for record in published
        ],
        "forecast_comparison": {
            "comparable_days": len(comparable),
            "actual_units": sum(data[day] for day in comparable)
            if comparable
            else None,
            "forecast_units": sum(forecast[day] for day in comparable)
            if comparable
            else None,
        },
        "leaders": leaders,
    }
