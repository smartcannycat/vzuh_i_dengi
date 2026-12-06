"""Public contract for the branch overview."""

from datetime import date, datetime
from typing import Literal

from django.http import HttpRequest
from ninja import Query, Router, Schema
from ninja.security import django_auth

from backend.access import can_view_branch_analytics
from backend.api.orders import ERRORS, rejection
from backend.api.pagination import page
from backend.api.periods import AnalyticsPeriod, PageQuery, PeriodQuery, parse_period
from backend.reporting.branch_analytics import BranchAnalytics
from backend.reporting.overview import branch_overview
from backend.service.confirmation import OrderRejection

router = Router(auth=django_auth, tags=["Analytics"])

CoverageKind = Literal["none", "partial", "complete"]
WriteoffCategory = Literal[
    "surplus", "damage", "marketing", "staff_meals", "other", "unclassified"
]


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


class AnalyticsContext(Schema):
    branch_id: str
    branch_name: str
    timezone: str
    data_mode: Literal["live", "demo"]
    period: AnalyticsPeriod


class AnalyticsProduct(ProductRef):
    sold_units: int | None
    revenue_rub: str | None
    change_percent: float | None
    profit_rub: str | None
    profit_estimated: bool
    written_units: int | None
    spoiled_units: int | None
    coverage: dict[str, DayCoverage]
    fulfillment: Fulfillment
    availability: Availability


class AnalyticsProducts(AnalyticsContext):
    mode: Literal["financial", "history"]
    items: list[AnalyticsProduct]


class ProductFinancials(Schema):
    covered_days: int
    coverage: dict[str, DayCoverage]
    revenue_rub: str | None
    discount_rub: str | None
    profit_rub: str | None
    profit_estimated: bool
    written_units: int | None
    spoiled_units: int | None


class LatestDelivery(Schema):
    date: date
    ordered_units: int
    written_units: int | None
    sold_out: bool | None


class AnalyticsProductDetail(AnalyticsContext, ProductRef):
    financials: ProductFinancials | None
    history: SalesSeries
    daily_sales: list[DailySale]
    sales_mix: SalesMix
    written_units: int | None
    spoiled_units: int | None
    writeoff_cost_rub: str | None
    writeoff_coverage: dict[str, DayCoverage]
    fulfillment: Fulfillment
    availability: Availability
    delivery: LatestDelivery | None


class BatchResult(Schema):
    window_from: datetime | None
    window_to: datetime | None
    expected_days: int | None
    covered_days: int
    sold: ObservedUnits
    written: ObservedUnits
    sold_out: bool | None
    availability: Availability
    outcome: Literal["sold_through", "stockout_or_writeoff"] | None


class Receipt(Schema):
    receipt_id: str
    received_at: datetime
    units: int | None


class OrderSkuDelivery(Schema):
    order_id: str
    order_version: int
    delivery_date: date
    workshop_id: str | None
    fulfillment: Fulfillment
    receipts: list[Receipt] | None
    delivery_result: BatchResult | None


class AnalyticsProductDeliveries(AnalyticsContext):
    sku: str
    items: list[OrderSkuDelivery]
    next_cursor: str | None


RecommendationScope = Literal["manual", "model", "all"]


class RecommendationResult(Schema):
    sold_units: int | None
    written_units: int | None
    sold_out: bool | None
    stockout_days: int | None
    covered_days: int
    expected_days: int


class RecommendationRow(ProductRef):
    order_id: str
    order_version: int
    calculation_id: str | None
    delivery_date: date
    selected_option_units: int | None
    model_recommended_units: int | None
    recommended_units: int | None
    ordered_units: int
    fulfillment: Fulfillment
    delivery_result: BatchResult | None
    result: RecommendationResult | None


class AnalyticsRecommendations(AnalyticsContext):
    scope: RecommendationScope
    confirmed_orders: int
    confirmed_positions: int
    manual_comparable_positions: int
    changed_orders: int
    changed_positions: int
    model_comparable_positions: int
    model_changed_orders: int
    model_changed_positions: int
    items: list[RecommendationRow]
    next_cursor: str | None


@router.get(
    "/{branch_id}/analytics/overview",
    response={200: AnalyticsOverview, **ERRORS},
    by_alias=True,
)
def get_analytics_overview(
    request: HttpRequest, branch_id: str, selection: Query[PeriodQuery]
):
    try:
        if not can_view_branch_analytics(request.auth, branch_id):
            raise OrderRejection("forbidden", "branch_access_denied")
        report = branch_overview(branch_id, parse_period(selection))
        if report is None:
            raise OrderRejection("not_found", "branch_not_found")
    except OrderRejection as exc:
        return rejection(exc)
    return 200, report


class RecommendationQuery(PageQuery):
    scope: RecommendationScope = "manual"


def _dataset(request, branch_id, selection, *, compare=False):
    if not can_view_branch_analytics(request.auth, branch_id):
        raise OrderRejection("forbidden", "branch_access_denied")
    bounds = parse_period(selection)
    if getattr(selection, "cursor", None) is not None and bounds is None:
        raise OrderRejection("conflict", "cursor_expired")
    return BranchAnalytics(branch_id, bounds, compare=compare)


@router.get(
    "/{branch_id}/analytics/products",
    response={200: AnalyticsProducts, **ERRORS},
    by_alias=True,
)
def get_analytics_products(
    request: HttpRequest, branch_id: str, selection: Query[PeriodQuery]
):
    try:
        return 200, _dataset(request, branch_id, selection, compare=True).products()
    except OrderRejection as exc:
        return rejection(exc)


@router.get(
    "/{branch_id}/analytics/products/{sku}",
    response={200: AnalyticsProductDetail, **ERRORS},
    by_alias=True,
)
def get_analytics_product(
    request: HttpRequest, branch_id: str, sku: str, selection: Query[PeriodQuery]
):
    try:
        return 200, _dataset(request, branch_id, selection).product_facts(sku).detail()
    except OrderRejection as exc:
        return rejection(exc)


@router.get(
    "/{branch_id}/analytics/products/{sku}/deliveries",
    response={200: AnalyticsProductDeliveries, **ERRORS},
    by_alias=True,
)
def get_analytics_deliveries(
    request: HttpRequest, branch_id: str, sku: str, selection: Query[PageQuery]
):
    try:
        dataset = _dataset(request, branch_id, selection)
        data = page(
            dataset.delivery_history(sku),
            selection.cursor,
            query=("deliveries", branch_id, sku, *dataset.bounds),
        )
        return 200, {**dataset.context, "sku": sku, **data}
    except OrderRejection as exc:
        return rejection(exc)


@router.get(
    "/{branch_id}/analytics/recommendations",
    response={200: AnalyticsRecommendations, **ERRORS},
    by_alias=True,
)
def get_analytics_recommendations(
    request: HttpRequest, branch_id: str, selection: Query[RecommendationQuery]
):
    try:
        dataset = _dataset(request, branch_id, selection)
        summary, rows = dataset.recommendations(selection.scope)
        data = page(
            rows,
            selection.cursor,
            query=("recommendations", branch_id, selection.scope, *dataset.bounds),
            totals=summary,
        )
        return 200, {**summary, **data}
    except OrderRejection as exc:
        return rejection(exc)
