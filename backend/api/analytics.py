"""Public contract for the branch overview."""

from datetime import date, datetime
from typing import Annotated, Literal

from django.http import HttpRequest
from ninja import Query, Router, Schema
from ninja.security import django_auth
from pydantic import Field

from backend.access import can_manage_branch
from backend.api.orders import ERRORS, rejection
from backend.reporting.overview import MAX_DATE, MIN_DATE, branch_overview
from backend.service.confirmation import OrderRejection

router = Router(auth=django_auth, tags=["Analytics"])

CoverageKind = Literal["none", "partial", "complete"]
WriteoffCategory = Literal[
    "surplus", "damage", "marketing", "staff_meals", "other", "unclassified"
]
LocalDate = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class AnalyticsPeriod(Schema):
    start: date = Field(alias="from")
    to: date


class DayCoverage(Schema):
    covered_days: int
    complete_days: int


class ObservedUnits(Schema):
    units: int | None
    coverage: CoverageKind


class SalesBucket(AnalyticsPeriod, DayCoverage):
    sold_units: float | None


class SalesSeries(DayCoverage):
    total_units: float | None
    buckets: list[SalesBucket]


class DailySale(Schema):
    date: date
    sold_units: int
    coverage: Literal["partial", "complete"]


class SalesMix(Schema):
    full_price_units: int | None
    promo_units: int | None
    markdown_units: int | None
    returned_units: int | None
    net_sold_units: int | None
    coverage: dict[str, DayCoverage]


class Availability(Schema):
    coverage: CoverageKind
    stockout_days: int | None
    unavailable_minutes: int | None
    observed_minutes: int | None
    expected_minutes: int | None


class Fulfillment(Schema):
    ordered: ObservedUnits
    shipped: ObservedUnits
    received: ObservedUnits
    reconciliation_status: Literal["unknown", "open", "closed", "not_applicable"]
    shortfall_units: int | None


class WriteoffTotals(Schema):
    units: int | None
    cost_rub: str | None
    coverage: dict[str, DayCoverage]


class WriteoffCause(WriteoffTotals):
    cause_code: str
    name: str
    category: WriteoffCategory
    is_spoilage: bool | None


class SpoilageSignal(Schema):
    cause_code: str
    title: str
    units: int
    cost_rub: str
    share_percent: float
    total_units: int
    total_cost_rub: str


class WriteoffSummary(Schema):
    written_units: int | None
    writeoff_cost_rub: str | None
    causes: list[WriteoffCause]
    spoilage_signal: SpoilageSignal | None
    writeoffs_by_category: dict[WriteoffCategory, WriteoffTotals]


class OverviewWriteoffs(WriteoffSummary):
    coverage: dict[str, DayCoverage]


class OverviewFinancials(WriteoffSummary):
    covered_days: int
    coverage: dict[str, DayCoverage]
    revenue_rub: str | None
    discount_rub: str | None
    discount_percent: float | None
    receipts: int | None
    average_check_rub: str | None
    profit_rub: str | None
    profit_estimated: bool
    profit_covered_products: int
    profit_total_products: int
    sold_units: int | None
    sold_above_99_units: int | None


class ForecastSource(Schema):
    date: date
    calculation_id: str
    issued_at: datetime
    as_of: datetime
    sold_units: float


class ForecastComparison(Schema):
    comparable_days: int
    actual_units: int | None
    forecast_units: float | None


class ProductRef(Schema):
    sku: str
    name: str


class SoldLeader(ProductRef):
    sold_units: int


class RevenueLeader(ProductRef):
    revenue_rub: str


class ProfitLeader(ProductRef):
    profit_rub: str
    profit_estimated: bool


class OverviewLeaders(Schema):
    sold: list[SoldLeader]
    revenue: list[RevenueLeader]
    profit: list[ProfitLeader]


class AnalyticsOverview(Schema):
    branch_id: str
    branch_name: str
    timezone: str
    data_mode: Literal["live", "demo"]
    period: AnalyticsPeriod
    financials: OverviewFinancials | None
    writeoffs: OverviewWriteoffs
    sales_mix: SalesMix
    popular_availability: Availability
    fulfillment: Fulfillment
    actual: SalesSeries
    forecast: SalesSeries
    daily_actual: list[DailySale]
    forecast_sources: list[ForecastSource]
    forecast_comparison: ForecastComparison
    leaders: OverviewLeaders


class PeriodQuery(Schema):
    start: LocalDate | None = Field(default=None, alias="from")
    to: LocalDate | None = None


def _bounds(query: PeriodQuery) -> tuple[date, date] | None:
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


@router.get(
    "/{branch_id}/analytics/overview",
    response={200: AnalyticsOverview, **ERRORS},
    by_alias=True,
)
def get_analytics_overview(
    request: HttpRequest, branch_id: str, selection: Query[PeriodQuery]
):
    try:
        if not can_manage_branch(request.auth, branch_id):
            raise OrderRejection("forbidden", "branch_access_denied")
        report = branch_overview(branch_id, _bounds(selection))
        if report is None:
            raise OrderRejection("not_found", "branch_not_found")
    except OrderRejection as exc:
        return rejection(exc)
    return 200, report
