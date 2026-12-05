"""Proposed manager payloads. No HTTP operations are registered here."""

from typing import Annotated, Literal

from ninja import Schema
from pydantic import AwareDatetime, ConfigDict, Field

from backend.api.orders import OrderResponse
from backend.orders.models import MAX_SHORTAGES, SCENARIO_COUNT, OptionResult

OptionId = Literal["lean", "balance", "stock"]
Portions = Annotated[int, Field(ge=0, strict=True)]
ShortageCount = Annotated[int, Field(ge=0, le=SCENARIO_COUNT, strict=True)]
Rubles = Annotated[str, Field(pattern=r"^-?[0-9]+\.[0-9]{4}$")]


class PatchRequest(Schema):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(ge=1, strict=True)]
    option_id: OptionId
    quantities: dict[str, Portions]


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
