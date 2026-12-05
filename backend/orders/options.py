"""Generate three fixed orders from the same interval demand scenarios."""

from collections.abc import Sequence

from .models import MARKDOWN_AT, MAX_SHORTAGES, SCENARIO_COUNT, Dish, Option, Scenario

STRATEGY_VERSION = "scenario-quantiles-v1"
BALANCE_PERCENTILE = 75
RESERVE_PERCENTILE = 95


def _median(sorted_units: list[int]) -> int:
    middle = len(sorted_units) // 2
    if len(sorted_units) % 2:
        return sorted_units[middle]
    return (sorted_units[middle - 1] + sorted_units[middle] + 1) // 2


def _percentile(sorted_units: list[int], percentile: int) -> int:
    rank = (len(sorted_units) * percentile + 99) // 100
    return sorted_units[rank - 1]


def generate_options(
    dishes: Sequence[Dish],
    scenarios: Sequence[Scenario],
    interval_starts: Sequence[str],
) -> list[Option]:
    """Use whole portions. The evaluator remains responsible for recommendation."""
    if len(scenarios) != SCENARIO_COUNT:
        raise ValueError(f"Expected {SCENARIO_COUNT} scenarios")

    lean: dict[str, int] = {}
    balance: dict[str, int] = {}
    reserve: dict[str, int] = {}
    for dish in sorted(dishes, key=lambda item: item["sku"]):
        sku = dish["sku"]
        expiry = dish["expires_at"]
        available_from = dish.get("available_from", interval_starts[0])
        sellable_totals: list[int] = []
        sellable_daytime: list[int] = []
        avoidable_shortage_thresholds: list[int] = []
        for scenario in scenarios:
            sellable = daytime = unavailable_daytime = 0
            for at, demand in zip(
                interval_starts, scenario["demand"][sku], strict=True
            ):
                if available_from <= at < expiry:
                    sellable += demand
                    if at < MARKDOWN_AT:
                        daytime += demand
                elif at < MARKDOWN_AT:
                    unavailable_daytime += demand

            sellable_totals.append(sellable)
            sellable_daytime.append(daytime)
            if not unavailable_daytime:
                avoidable_shortage_thresholds.append(daytime)

        sellable_totals.sort()
        lean[sku] = _median(sellable_totals)
        balance[sku] = _percentile(sellable_totals, BALANCE_PERCENTILE)
        if dish["popular"] and dish.get("availability_known", True):
            required_covered = SCENARIO_COUNT - MAX_SHORTAGES
            # Extra portions cannot cover demand outside the batch availability window.
            if len(avoidable_shortage_thresholds) >= required_covered:
                avoidable_shortage_thresholds.sort()
                balance[sku] = max(
                    balance[sku], avoidable_shortage_thresholds[required_covered - 1]
                )

        reserve[sku] = balance[sku]
        if dish["popular"]:
            sellable_daytime.sort()
            reserve[sku] = max(
                balance[sku], _percentile(sellable_daytime, RESERVE_PERCENTILE)
            )

    return [
        {"id": "lean", "quantities": lean},
        {"id": "balance", "quantities": balance},
        {"id": "stock", "quantities": reserve},
    ]
