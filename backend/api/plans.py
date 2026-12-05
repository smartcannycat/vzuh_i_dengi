"""Payloads for prepared manager plans and draft edits."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from ninja import Schema
from pydantic import AwareDatetime, ConfigDict, Field, StringConstraints

from backend.api.items import Portions, PreviousItem, Rubles, ShortageCount
from backend.api.orders import OrderResponse
from backend.orders.models import MAX_SHORTAGES, SCENARIO_COUNT, OptionResult

OptionId = Literal["lean", "balance", "stock"]


class PatchRequest(Schema):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(ge=1, strict=True)]
    option_id: OptionId
    quantities: dict[str, Portions]
    stock_overrides: dict[str, Portions | None] = Field(default_factory=dict)


class DishInfo(Schema):
    sku: str
    name: str
    workshop_id: str
    popular: bool
    cost_is_estimated: bool


class SubmissionWindow(Schema):
    opens_at: AwareDatetime
    closes_at: AwareDatetime


class Assessment(Schema):
    mean_revenue_rub: Rubles | None
    mean_margin_rub: Rubles | None
    mean_waste_cost_rub: Rubles | None
    shortages: dict[str, ShortageCount | None]
    requires_reason: bool
    requires_unknown_risk_reason: bool

    @classmethod
    def from_result(cls, result: OptionResult) -> "Assessment":
        total = result["total"]
        return cls(
            mean_revenue_rub=total["mean_revenue_rub"],
            mean_margin_rub=total["mean_margin_rub"],
            mean_waste_cost_rub=total["mean_waste_cost_rub"],
            shortages={
                sku: item["shortage_count"]
                for sku, item in result["dishes"].items()
                if item["popular"]
            },
            # The calculator's requires_reason combines both independent causes.
            requires_reason=bool(result["violations"]),
            requires_unknown_risk_reason=bool(result["unknown_risk_skus"]),
        )


class OrderOption(Schema):
    quantities: dict[str, Portions]
    assessment: Assessment


class Options(Schema):
    lean: OrderOption
    balance: OrderOption
    stock: OrderOption


class PlanResponse(Schema):
    order: OrderResponse
    branch_name: str
    as_of: AwareDatetime
    data_version: str
    rules_version: str
    scenario_count: Annotated[int, Field(ge=SCENARIO_COUNT, le=SCENARIO_COUNT)]
    max_shortages: Annotated[int, Field(ge=MAX_SHORTAGES, le=MAX_SHORTAGES)]
    dishes: list[DishInfo]
    workshops: dict[str, str]
    submission_windows: dict[str, SubmissionWindow | None]
    options: Options
    recommended_id: OptionId | None
    equivalent_ids: list[OptionId]
    reason_code: Literal[
        "highest_margin",
        "lower_waste_cost",
        "equivalent_options",
        "no_popular_dishes",
        "no_eligible_option",
        "unknown_popular_risk",
        "missing_financial_data",
    ]
    option_id: OptionId
    assessment: Assessment
    warnings: list[str]
    explanation: str


class PatchResponse(PlanResponse):
    before: Assessment
    before_items: dict[str, PreviousItem]


Nonnegative = Annotated[float, Field(ge=0)]
LocalTime = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]


class ScreenDish(DishInfo):
    category: str | None
    demand_units_per_day: Nonnegative | None
    available_stock_units: Portions | None
    can_edit_stock: bool = False
    stock_override_units: Portions | None = None
    shelf_life_hours: Annotated[float, Field(gt=0)] | None


class DishEstimate(Schema):
    mean_shortage_units: Nonnegative | None
    mean_waste_units: Nonnegative | None
    explanation: str | None


class ScreenAssessment(Assessment):
    mean_potential_revenue_rub: Rubles | None
    mean_lost_revenue_rub: Rubles | None
    dish_estimates: dict[str, DishEstimate]


class ScreenOption(OrderOption):
    assessment: ScreenAssessment


class ScreenOptions(Options):
    lean: ScreenOption
    balance: ScreenOption
    stock: ScreenOption


class ComparisonPeriod(Schema):
    days: Literal[1, 7, 30]
    start_date: date
    end_date: date
    demand_units_per_day: dict[str, Nonnegative | None]
    ordered_units_per_day: dict[str, Nonnegative | None]


FactorKind = Literal[
    "calendar", "weather", "payday", "event", "campaign", "offer", "social"
]


class DemandFactor(Schema):
    factor_id: str
    kind: FactorKind
    name: str
    sku: str | None
    start_date: date
    end_date: date
    impact_units: float | None


class DemandFactorRequest(Schema):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(ge=1, strict=True)]
    request_id: UUID
    kind: FactorKind
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    sku: str | None
    start_date: date
    end_date: date


class LastEdit(Schema):
    before_version: int
    before_assessment: ScreenAssessment
    before_warnings: list[str]


class OrderScreenResponse(PlanResponse):
    can_edit: bool = False
    data_mode: Literal["demo", "live"]
    delivery_time: LocalTime | None
    delivery_times_by_workshop: dict[str, LocalTime | None]
    dishes: list[ScreenDish]
    options: ScreenOptions
    assessment: ScreenAssessment
    comparison_periods: list[ComparisonPeriod]
    demand_factors: list[DemandFactor] | None
    last_edit: LastEdit | None


class DemandFactorResponse(Schema):
    factor_id: str
    plan: OrderScreenResponse


class OrderScreenPatchResponse(OrderScreenResponse):
    before: ScreenAssessment
    before_items: dict[str, PreviousItem]
    last_edit: LastEdit
