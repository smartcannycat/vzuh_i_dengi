"""Preserve the expected sales of the first recommendation given to a manager."""

from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import timezone

from backend.orders.models import Evaluation
from backend.storage.models import ForecastPublication, Order


def record_forecast_publication(
    order: Order, as_of: datetime, evaluation: Evaluation
) -> None:
    issued_at = timezone.now()
    cutoff = datetime.combine(order.delivery_date, time.min, ZoneInfo(order.timezone))
    if not as_of <= issued_at < cutoff:
        return
    recommended_id = evaluation["recommended_id"]
    sold_units = None
    if recommended_id is not None:
        totals = evaluation["options"][recommended_id]["total"]
        sold_units = sum(
            Decimal(totals[key])
            for key in ("mean_full_price_sales", "mean_discount_sales")
        )
    ForecastPublication.objects.get_or_create(
        order=order,
        defaults={
            "calculation_id": order.calculation_id,
            "issued_at": issued_at,
            "as_of": as_of,
            "sold_units": sold_units,
        },
    )
