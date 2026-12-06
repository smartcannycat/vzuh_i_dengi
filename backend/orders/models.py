"""JSON-compatible contract for evaluating one local trading day."""

from __future__ import annotations

from typing import TypedDict

RULES_VERSION = "single-batch-v1"
SCENARIO_COUNT = 20
MAX_SHORTAGES = 2
MARKDOWN_AT = "21:00"
BPS_SCALE = 10_000
DEFAULT_MARKDOWN_DISCOUNT_BPS = 5_000


class _DishOptional(TypedDict, total=False):
    markdown_discount_bps: int
    availability_known: bool
    available_from: str
    opening_stock_units: int


class Dish(_DishOptional):
    sku: str
    workshop: str
    price_kopecks: int | None
    cost_kopecks: int | None
    popular: bool
    discountable: bool
    expires_at: str


class Option(TypedDict):
    id: str
    quantities: dict[str, int]


class Scenario(TypedDict):
    id: str
    demand: dict[str, list[int]]


class Request(TypedDict):
    branch_id: str
    delivery_date: str
    timezone: str
    data_version: str
    opens_at: str
    markdown_at: str
    closes_at: str
    interval_starts: list[str]
    dishes: list[Dish]
    options: list[Option]
    scenarios: list[Scenario]


class Metrics(TypedDict):
    quantity: int
    mean_full_price_sales: str
    mean_discount_sales: str
    mean_waste_units: str
    mean_revenue_rub: str | None
    batch_cost_rub: str | None
    mean_waste_cost_rub: str | None
    mean_margin_rub: str | None


class Shortage(TypedDict):
    scenario_id: str
    first_interval: str
    unmet_before_markdown: int


class DishResult(TypedDict):
    workshop: str
    popular: bool
    metrics: Metrics
    shortage_count: int | None
    shortage_rate: str | None
    shortages: list[Shortage]


class OptionResult(TypedDict):
    dishes: dict[str, DishResult]
    workshops: dict[str, Metrics]
    total: Metrics
    violations: dict[str, int]
    unknown_risk_skus: list[str]
    eligible: bool
    requires_reason: bool
    financials_available: bool


class Evaluation(TypedDict):
    branch_id: str
    delivery_date: str
    timezone: str
    data_version: str
    rules_version: str
    scenario_count: int
    max_shortages: int
    options: dict[str, OptionResult]
    recommended_id: str | None
    equivalent_ids: list[str]
    reason_code: str
    warnings: list[str]


class InvalidRequest(ValueError):
    """The request violates the input contract. No partial evaluation is returned."""
