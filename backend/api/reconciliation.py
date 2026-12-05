"""Read-only response schemas for post-sales reconciliation."""

from datetime import date, datetime
from typing import Literal

from ninja import Schema


class ReconciliationMeasure(Schema):
    value: int | None
    complete: bool


class UnavailableInterval(Schema):
    start: datetime
    end: datetime


class ReconciliationItem(Schema):
    sku: str
    workshop_id: str | None
    submission_id: str | None
    metrics: dict[str, ReconciliationMeasure]
    unavailability: list[UnavailableInterval]


class ReconciliationWorkshop(Schema):
    submission_id: str
    workshop_id: str
    document_ref: str | None
    shipment_closed_at: datetime | None
    receipt_closed_at: datetime | None


DayStatus = Literal["missing", "closed", "pending", "final"]


class OrderReconciliationResponse(Schema):
    order_id: str
    version: int
    branch_id: str
    delivery_date: date
    timezone: str
    day_status: DayStatus
    items: list[ReconciliationItem]
    workshops: list[ReconciliationWorkshop]


class ReconciliationDayResponse(Schema):
    date: date
    order_id: str | None
    status: DayStatus
    metrics: dict[str, ReconciliationMeasure]
    incomplete_reasons: dict[str, str]


class ReconciliationPeriodMetric(Schema):
    total: int | None
    complete: bool
    complete_days: int
    mean_per_working_day: str | None


class ReconciliationPeriod(Schema):
    date_from: date
    date_to: date
    working_days: int
    unknown_days: int
    metrics: dict[str, ReconciliationPeriodMetric]
    days: list[ReconciliationDayResponse]


class ReconciliationChange(Schema):
    mean_delta: str | None
    percent_delta: str | None


class BranchReconciliationResponse(Schema):
    branch_id: str
    timezone: str
    period: ReconciliationPeriod
    comparison: ReconciliationPeriod | None
    changes: dict[str, ReconciliationChange] | None
