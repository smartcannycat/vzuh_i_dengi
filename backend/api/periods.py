"""Inclusive local-date selections for manager reports."""

from datetime import date
from typing import Annotated

from ninja import Schema
from pydantic import Field

from backend.reporting.overview import MAX_DATE, MIN_DATE
from backend.service.confirmation import OrderRejection

LocalDate = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class AnalyticsPeriod(Schema):
    start: date = Field(alias="from")
    to: date


class PeriodQuery(Schema):
    start: LocalDate | None = Field(default=None, alias="from")
    to: LocalDate | None = None


def parse_period(query: PeriodQuery) -> tuple[date, date] | None:
    if query.start is None and query.to is None:
        return None
    if query.start is None or query.to is None:
        raise OrderRejection("invalid", "invalid_period")
    try:
        start, end = date.fromisoformat(query.start), date.fromisoformat(query.to)
    except ValueError as exc:
        raise OrderRejection("invalid", "invalid_period") from exc
    if not MIN_DATE <= start <= end <= MAX_DATE:
        raise OrderRejection("invalid", "invalid_period")
    return start, end


class PageQuery(PeriodQuery):
    cursor: str | None = None
