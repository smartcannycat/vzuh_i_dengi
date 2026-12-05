"""Supply plan metrics from the same saved scenarios as the order evaluation."""

from datetime import time
from decimal import Decimal

from backend.api.plans import Assessment, DishEstimate, ScreenAssessment
from backend.orders.evaluate import apply_discount_kopecks
from backend.orders.models import (
    DEFAULT_MARKDOWN_DISCOUNT_BPS,
    Dish,
    OptionResult,
    Request,
)


class PlanEstimates:
    def __init__(self, request: Request, context: dict) -> None:
        self.request = request
        self.context = context
        self.dishes = {dish["sku"]: dish for dish in request["dishes"]}
        count = len(request["scenarios"])
        self.demand = {}
        self.potential = {}
        for sku, dish in self.dishes.items():
            series = [scenario["demand"].get(sku) for scenario in request["scenarios"]]
            if (
                not count
                or any(value is None for value in series)
                or not dish.get("availability_known", True)
            ):
                continue
            self.demand[sku] = Decimal(sum(sum(values) for values in series)) / count
            price = dish["price_kopecks"]
            if price is None:
                continue
            bps = (
                dish.get("markdown_discount_bps", DEFAULT_MARKDOWN_DISCOUNT_BPS)
                if dish["discountable"]
                else 0
            )
            costs = [
                apply_discount_kopecks(price, bps)
                if at >= request["markdown_at"]
                else price
                for at in request["interval_starts"]
            ]
            self.potential[sku] = Decimal(
                sum(
                    sum(
                        quantity * rate
                        for quantity, rate in zip(values, costs, strict=True)
                    )
                    for values in series
                )
            ) / (100 * count)

    def stocks_match_calculation(self, sku: str) -> bool:
        dish = self.dishes[sku]
        arrival = self.context["delivery_times_by_workshop"].get(dish["workshop"])
        return (
            self.context["opening_stock"].get(sku) == dish.get("opening_stock_units", 0)
            and arrival is not None
            and (
                arrival <= self.request["opens_at"]
                or arrival == dish.get("available_from")
            )
        )

    def shelf_life(self, dish: Dish) -> float | None:
        arrival = self.context["delivery_times_by_workshop"].get(dish["workshop"])
        if arrival is None or arrival >= dish["expires_at"]:
            return None
        start = time.fromisoformat(arrival)
        end = time.fromisoformat(dish["expires_at"])
        return (60 * (end.hour - start.hour) + end.minute - start.minute) / 60

    def assessment(self, result: OptionResult) -> ScreenAssessment:
        base = Assessment.from_result(result)
        estimates = {}
        for sku, item in result["dishes"].items():
            metrics = item["metrics"]
            unmet = None
            if self.stocks_match_calculation(sku) and sku in self.demand:
                unmet = self.demand[sku] - sum(
                    Decimal(metrics[key])
                    for key in ("mean_full_price_sales", "mean_discount_sales")
                )
            explanation = None
            if sku in result["unknown_risk_skus"]:
                explanation = "Риск нехватки неизвестен."
            elif sku in result["violations"]:
                explanation = (
                    f"Нехватка до уценки в {result['violations'][sku]} сценариях."
                )
            estimates[sku] = DishEstimate(
                mean_shortage_units=float(unmet) if unmet is not None else None,
                mean_waste_units=float(metrics["mean_waste_units"])
                if unmet is not None
                else None,
                explanation=explanation,
            )
        potential = lost = None
        if (
            self.potential.keys() == self.dishes.keys()
            and base.mean_revenue_rub is not None
        ):
            potential = f"{sum(self.potential.values()):.4f}"
            if all(self.stocks_match_calculation(sku) for sku in self.dishes):
                lost = f"{Decimal(potential) - Decimal(base.mean_revenue_rub):.4f}"
        return ScreenAssessment(
            **base.model_dump(),
            mean_potential_revenue_rub=potential,
            mean_lost_revenue_rub=lost,
            dish_estimates=estimates,
        )
