"""Compose manager-facing lines from the saved calculation, never today's catalog."""

from typing import Annotated, Literal

from ninja import Schema
from pydantic import Field

from backend.orders.evaluate import apply_discount_kopecks
from backend.orders.models import (
    BPS_SCALE,
    DEFAULT_MARKDOWN_DISCOUNT_BPS,
    MAX_SHORTAGES,
    SCENARIO_COUNT,
    DishResult,
)
from backend.storage.models import DraftCalculation, Order

Portions = Annotated[int, Field(ge=0, strict=True)]
ShortageCount = Annotated[int, Field(ge=0, le=SCENARIO_COUNT, strict=True)]
Rubles = Annotated[str, Field(pattern=r"^-?[0-9]+\.[0-9]{4}$")]
MeanUnits = Annotated[str, Field(pattern=r"^[0-9]+\.[0-9]{2}$")]
Kopecks = Annotated[int, Field(ge=0, strict=True)]


class ItemAssessment(Schema):
    mean_full_price_sales: MeanUnits
    mean_discount_sales: MeanUnits
    mean_waste_units: MeanUnits
    mean_revenue_rub: Rubles | None
    batch_cost_rub: Rubles | None
    mean_waste_cost_rub: Rubles | None
    mean_margin_rub: Rubles | None
    shortage_count: ShortageCount | None
    shortage_rate: Annotated[str, Field(pattern=r"^(0\.[0-9]{2}|1\.00)$")] | None
    risk_status: Literal["within_limit", "above_limit", "unknown", "not_popular"]

    @classmethod
    def from_result(cls, dish: DishResult) -> "ItemAssessment":
        count = dish["shortage_count"]
        if not dish["popular"]:
            status = "not_popular"
        elif count is None:
            status = "unknown"
        elif count > MAX_SHORTAGES:
            status = "above_limit"
        else:
            status = "within_limit"
        return cls(
            **dish["metrics"],
            shortage_count=count,
            shortage_rate=dish["shortage_rate"],
            risk_status=status,
        )


class PreviousItem(Schema):
    quantity: Portions
    assessment: ItemAssessment


class OrderItem(Schema):
    sku: str
    name: str | None
    category: str | None
    workshop_id: str | None
    workshop_name: str | None
    popular: bool
    quantity: Portions
    option_quantity: Portions | None
    recommended_quantity: Portions | None
    price_kopecks: Kopecks | None
    cost_kopecks: Kopecks | None
    cost_is_estimated: bool | None
    markdown_discount_bps: Annotated[int, Field(ge=0, le=BPS_SCALE)] | None
    markdown_at: str | None
    markdown_price_kopecks: Kopecks | None
    expires_at: str | None
    assessment: ItemAssessment | None


def order_items(order: Order, calc: DraftCalculation | None) -> list[OrderItem]:
    if calc is None or (calc.pk, calc.version) != (order.calculation_id, order.version):
        # Older simulator orders have only reviewed routes and quantities.
        return [
            OrderItem(
                sku=sku,
                name=None,
                category=None,
                workshop_id=order.reviewed_routes.get(sku, {}).get("workshop_id"),
                workshop_name=None,
                popular=sku in order.popular_risk_cases,
                quantity=quantity,
                option_quantity=None,
                recommended_quantity=None,
                price_kopecks=None,
                cost_kopecks=None,
                cost_is_estimated=None,
                markdown_discount_bps=None,
                markdown_at=None,
                markdown_price_kopecks=None,
                expires_at=None,
                assessment=None,
            )
            for sku, quantity in sorted(order.quantities.items())
        ]

    catalog = {dish["sku"]: dish for dish in calc.catalog["dishes"]}
    inputs = {dish["sku"]: dish for dish in calc.inputs["dishes"]}
    options = {opt["id"]: opt["quantities"] for opt in calc.inputs["options"]}
    recommended = options.get(calc.original["recommended_id"], {})
    items = []
    for sku, quantity in sorted(order.quantities.items()):
        meta = catalog[sku]
        dish = inputs[sku]
        discount = (
            dish.get("markdown_discount_bps", DEFAULT_MARKDOWN_DISCOUNT_BPS)
            if dish["discountable"]
            else 0
        )
        price = dish["price_kopecks"]
        items.append(
            OrderItem(
                sku=sku,
                name=meta["name"],
                category=meta.get("category"),
                workshop_id=meta["workshop_id"],
                workshop_name=calc.catalog["workshops"][meta["workshop_id"]],
                popular=dish["popular"],
                quantity=quantity,
                option_quantity=options[calc.option_id][sku],
                recommended_quantity=recommended.get(sku),
                price_kopecks=price,
                cost_kopecks=dish["cost_kopecks"],
                cost_is_estimated=meta["cost_is_estimated"],
                markdown_discount_bps=discount,
                markdown_at=calc.inputs["markdown_at"] if discount else None,
                markdown_price_kopecks=(
                    apply_discount_kopecks(price, discount)
                    if discount and price is not None
                    else None
                ),
                expires_at=dish["expires_at"],
                assessment=ItemAssessment.from_result(calc.current["dishes"][sku]),
            )
        )
    return items
