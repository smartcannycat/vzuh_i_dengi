from copy import deepcopy
from unittest import TestCase

from backend.orders import Request, evaluate_orders
from backend.orders.options import generate_options
from backend.tests.example import example_request


def _generate(request: Request) -> dict[str, dict[str, int]]:
    request["options"] = generate_options(
        request["dishes"], request["scenarios"], request["interval_starts"]
    )
    return {option["id"]: option["quantities"] for option in request["options"]}


class PortionOptionsTests(TestCase):
    def test_strategies_handle_two_and_three_shortages(self) -> None:
        request = example_request()
        for scenario, demand in zip(
            request["scenarios"], [9] * 17 + [10, 12, 12], strict=True
        ):
            scenario["demand"].update(
                roll=[demand] + [0] * 11, sandwich=[demand] + [0] * 11
            )

        self.assertEqual(
            _generate(request),
            {
                "lean": {"roll": 9, "sandwich": 9},
                "balance": {"roll": 10, "sandwich": 9},
                "stock": {"roll": 12, "sandwich": 9},
            },
        )
        result = evaluate_orders(request)
        self.assertEqual(result["options"]["lean"]["violations"], {"roll": 3})
        self.assertFalse(result["options"]["lean"]["eligible"])
        self.assertEqual(
            result["options"]["balance"]["dishes"]["roll"]["shortage_count"], 2
        )
        self.assertTrue(result["options"]["balance"]["eligible"])
        self.assertEqual(result["recommended_id"], "balance")

    def test_expired_daytime_demand_cannot_be_covered_with_extra_stock(self) -> None:
        request = example_request()
        request["dishes"][0]["expires_at"] = "16:00"
        for index, scenario in enumerate(request["scenarios"]):
            desired = 9 if index == 17 else 1
            scenario["demand"]["roll"] = [
                desired,
                *([0] * 5),
                int(index >= 18),
                *([0] * 5),
            ]

        self.assertEqual(_generate(request)["balance"]["roll"], 9)
        result = evaluate_orders(request)
        self.assertEqual(
            result["options"]["balance"]["dishes"]["roll"]["shortage_count"], 2
        )
        self.assertTrue(result["options"]["balance"]["eligible"])

        request["scenarios"][0]["demand"]["roll"][6] = 50
        quantities = _generate(request)
        self.assertEqual(quantities["stock"]["roll"], 1)
        result = evaluate_orders(request)
        self.assertIsNone(result["recommended_id"])
        self.assertTrue(
            all(
                option["violations"]["roll"] >= 3
                for option in result["options"].values()
            )
        )

    def test_unknown_availability_stays_unknown(self) -> None:
        request = example_request()
        request["dishes"][0]["availability_known"] = False
        _generate(request)
        result = evaluate_orders(request)
        self.assertEqual(result["reason_code"], "unknown_popular_risk")
        self.assertTrue(
            all(
                option["unknown_risk_skus"] == ["roll"]
                for option in result["options"].values()
            )
        )

    def test_options_are_deterministic_and_keep_inputs_unchanged(self) -> None:
        request = example_request()
        original = deepcopy(request)
        options = generate_options(
            request["dishes"], request["scenarios"], request["interval_starts"]
        )
        self.assertEqual(request, original)
        self.assertEqual(
            options,
            generate_options(
                list(reversed(request["dishes"])),
                list(reversed(request["scenarios"])),
                request["interval_starts"],
            ),
        )

    def test_median_and_balance_include_sellable_evening_demand(self) -> None:
        request = example_request()
        for i, scenario in enumerate(request["scenarios"]):
            scenario["demand"]["roll"] = [1] + [0] * 10 + [int(i >= 10)]
        quantities = _generate(request)
        self.assertEqual(quantities["lean"]["roll"], 2)
        self.assertEqual(quantities["balance"]["roll"], 2)
        self.assertEqual(quantities["stock"]["roll"], 2)
