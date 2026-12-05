import json
import unittest
from copy import deepcopy
from decimal import Decimal

from backend.orders import apply_discount_kopecks, evaluate_orders
from backend.tests.example import example_request


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.request = example_request()

    def evaluate(self):
        return evaluate_orders(self.request)

    def test_reference_orders(self):
        result = self.evaluate()
        self.assertEqual(result["recommended_id"], "balance")
        self.assertEqual(result["reason_code"], "highest_margin")
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["rules_version"], "single-batch-v1")
        self.assertEqual((result["scenario_count"], result["max_shortages"]), (20, 2))
        for key in ("branch_id", "delivery_date", "timezone", "data_version"):
            self.assertEqual(result[key], self.request[key])
        for code, revenue, cost, margin, waste, risk, discounted in (
            ("lean", "3200", "1760", "1440", "0", "0.15", "0.00"),
            ("balance", "3372.50", "1940", "1432.50", "0", "0.10", "0.85"),
            ("stock", "3410", "2120", "1290", "153", "0.00", "0.90"),
        ):
            with self.subTest(code=code):
                option = result["options"][code]
                for key, expected in (
                    ("mean_revenue_rub", revenue),
                    ("batch_cost_rub", cost),
                    ("mean_margin_rub", margin),
                    ("mean_waste_cost_rub", waste),
                ):
                    self.assertEqual(Decimal(option["total"][key]), Decimal(expected))
                roll = option["dishes"]["roll"]
                self.assertEqual(roll["shortage_rate"], risk)
                self.assertEqual(roll["metrics"]["mean_discount_sales"], discounted)
                self.assertEqual(option["workshops"]["TO_GO"], roll["metrics"])
                factory = option["workshops"]["FACTORY"]
                self.assertEqual(factory["mean_full_price_sales"], "4.00")
                self.assertEqual(factory["mean_discount_sales"], "0.00")
                self.assertEqual(factory["mean_margin_rub"], "480.0000")
                self.assertTrue(option["financials_available"])
                self.assertEqual(option["eligible"], code != "lean")
                self.assertEqual(option["requires_reason"], code == "lean")
        lean = result["options"]["lean"]
        self.assertEqual(lean["violations"], {"roll": 3})
        self.assertEqual(
            lean["dishes"]["roll"]["shortages"],
            [
                {
                    "scenario_id": sid,
                    "first_interval": "20:00",
                    "unmet_before_markdown": n,
                }
                for sid, n in [("s18", 1), ("s19", 2), ("s20", 2)]
            ],
        )

    def test_pure_repeatable_and_json_compatible(self):
        before = deepcopy(self.request)
        result = self.evaluate()
        self.assertEqual(self.request, before)
        self.assertEqual(result, self.evaluate())
        self.assertEqual(result, json.loads(json.dumps(result)))
        for key in ("scenarios", "dishes", "options"):
            self.request[key].reverse()
        self.assertEqual(json.dumps(result), json.dumps(self.evaluate()))

    def test_edit_does_not_change_previous_result(self):
        old = self.evaluate()
        snapshot = deepcopy(old)
        updated = deepcopy(self.request)
        updated["options"][1]["quantities"]["roll"] = 8
        new = evaluate_orders(updated)
        self.assertTrue(new["options"]["balance"]["requires_reason"])
        self.assertEqual(new["recommended_id"], "stock")
        self.assertEqual(old, snapshot)
        self.assertEqual(old, self.evaluate())

    def test_second_popular_dish_can_exclude_all_options(self):
        self.request["dishes"][1]["popular"] = True
        for s in self.request["scenarios"][:3]:
            s["demand"]["sandwich"][0] = 2
        result = self.evaluate()
        self.assertIsNone(result["recommended_id"])
        self.assertEqual(result["reason_code"], "no_eligible_option")
        self.assertEqual(result["options"]["stock"]["violations"], {"sandwich": 3})
        self.assertEqual(
            result["options"]["lean"]["violations"], {"roll": 3, "sandwich": 3}
        )

    def test_regular_dish_shortages_are_reported_without_exclusion(self):
        self.request["options"][1]["quantities"]["sandwich"] = 0
        option = self.evaluate()["options"]["balance"]
        self.assertEqual(option["dishes"]["sandwich"]["shortage_count"], 20)
        self.assertTrue(option["eligible"])
        self.assertFalse(option["requires_reason"])

    def test_expiry_at_markdown(self):
        self.request["dishes"][0]["expires_at"] = "21:00"
        roll = self.evaluate()["options"]["stock"]["dishes"]["roll"]
        self.assertEqual(roll["shortage_count"], 0)
        self.assertEqual(roll["metrics"]["mean_discount_sales"], "0.00")
        self.assertEqual(roll["metrics"]["mean_waste_units"], "1.75")
        self.assertEqual(roll["metrics"]["mean_waste_cost_rub"], "315.0000")

    def test_minute_boundary_expiry_and_multiple_unmet_requests(self):
        self.request["dishes"][0]["expires_at"] = "20:30"
        self.request["interval_starts"][-1:-1] = ["20:30", "20:59"]
        for s in self.request["scenarios"]:
            s["demand"]["roll"] = [0] * 10 + [1, 2, 3, 4]
            s["demand"]["sandwich"][-1:-1] = [0, 0]
        roll = self.evaluate()["options"]["lean"]["dishes"]["roll"]
        self.assertEqual(roll["metrics"]["mean_full_price_sales"], "1.00")
        self.assertEqual(roll["metrics"]["mean_waste_units"], "7.00")
        self.assertEqual(roll["shortage_count"], 20)
        self.assertEqual(
            roll["shortages"][0],
            {
                "scenario_id": "s01",
                "first_interval": "20:30",
                "unmet_before_markdown": 5,
            },
        )

    def test_selling_last_portion_is_not_a_shortage(self):
        for s in self.request["scenarios"]:
            s["demand"]["roll"] = [8] + [0] * 10 + [99]
        option = self.evaluate()["options"]["lean"]
        self.assertEqual(option["dishes"]["roll"]["shortage_count"], 0)
        self.assertTrue(option["eligible"])

    def test_missing_financials_preserve_known_values(self):
        for field, missing, known, warning in (
            (
                "price_kopecks",
                "mean_revenue_rub",
                "batch_cost_rub",
                "missing_price:roll",
            ),
            ("cost_kopecks", "batch_cost_rub", "mean_revenue_rub", "missing_cost:roll"),
        ):
            with self.subTest(field=field):
                request = deepcopy(self.request)
                request["dishes"][0][field] = None
                result = evaluate_orders(request)
                self.assertIsNone(result["recommended_id"])
                self.assertEqual(result["reason_code"], "missing_financial_data")
                self.assertIn(warning, result["warnings"])
                option = result["options"]["balance"]
                self.assertTrue(option["eligible"])
                self.assertFalse(option["financials_available"])
                self.assertEqual(option["dishes"]["roll"]["shortage_count"], 2)
                self.assertIsNone(option["total"][missing])
                self.assertIsNone(option["total"]["mean_margin_rub"])
                self.assertIsNotNone(option["total"][known])
                self.assertIsNotNone(option["workshops"]["FACTORY"][missing])

    def test_missing_cost_matters_only_if_ordered_in_eligible_option(self):
        self.request["dishes"][1]["cost_kopecks"] = None
        self.request["options"][1]["quantities"]["sandwich"] = 0
        self.assertIsNone(self.evaluate()["recommended_id"])
        self.request["options"][2]["quantities"]["sandwich"] = 0
        result = self.evaluate()
        self.assertEqual(result["recommended_id"], "balance")
        self.assertFalse(result["options"]["lean"]["financials_available"])

    def test_no_popular_dishes(self):
        self.request["dishes"][0]["popular"] = False
        result = self.evaluate()
        self.assertIsNone(result["recommended_id"])
        self.assertEqual(result["reason_code"], "no_popular_dishes")
        self.assertIn("no_popular_dishes", result["warnings"])
        self.assertFalse(result["options"]["lean"]["requires_reason"])

    def test_equivalent_orders_sorted_by_id(self):
        for o in self.request["options"]:
            o["quantities"]["roll"] = 10
        result = self.evaluate()
        self.assertEqual(result["reason_code"], "equivalent_options")
        self.assertEqual(result["equivalent_ids"], ["balance", "lean", "stock"])
        self.assertEqual(result["recommended_id"], "balance")

    def test_rank_before_rounding_and_prefer_less_waste_only_on_tie(self):
        # A single sandwich sale in 20 scenarios. The extra portion costs 1 kopeck.
        for i, s in enumerate(self.request["scenarios"]):
            s["demand"]["sandwich"] = [int(i == 0)] + [0] * 11
        for i, o in enumerate(self.request["options"]):
            o["quantities"] = {"sandwich": i, "roll": 9}
        dish = self.request["dishes"][1]
        dish.update(price_kopecks=21, cost_kopecks=1)
        result = self.evaluate()
        self.assertEqual(result["recommended_id"], "balance")
        self.assertEqual(
            result["options"]["balance"]["workshops"]["FACTORY"]["mean_margin_rub"],
            "0.0005",
        )
        dish["price_kopecks"] = 20
        result = self.evaluate()
        self.assertEqual(result["recommended_id"], "lean")
        self.assertEqual(result["reason_code"], "lower_waste_cost")
        self.assertEqual(
            result["options"]["stock"]["workshops"]["FACTORY"]["mean_margin_rub"],
            "-0.0100",
        )

    def test_conservation_monotonicity_and_workshop_sums(self):
        # Put two dishes in the same workshop to exercise aggregation within a shop.
        self.request["dishes"][1]["workshop"] = "TO_GO"
        previous = 20
        sandwich = self.evaluate()["options"]["lean"]["dishes"]["sandwich"]
        for q in range(21):
            self.request["options"][0]["quantities"]["roll"] = q
            option = self.evaluate()["options"]["lean"]
            roll = option["dishes"]["roll"]
            self.assertLessEqual(roll["shortage_count"], previous)
            if q == 0:
                self.assertEqual(roll["shortage_count"], 20)
            previous = roll["shortage_count"]
            self.assertEqual(option["dishes"]["sandwich"], sandwich)
            m = roll["metrics"]
            self.assertEqual(
                q,
                sum(
                    Decimal(m[k])
                    for k in (
                        "mean_full_price_sales",
                        "mean_discount_sales",
                        "mean_waste_units",
                    )
                ),
            )
            self.assertEqual(option["workshops"]["TO_GO"], option["total"])
            for key, value in option["total"].items():
                self.assertEqual(
                    Decimal(value), Decimal(m[key]) + Decimal(sandwich["metrics"][key])
                )

    def test_half_up_discount_rounding_for_odd_kopeck_prices(self):
        # 514.29 RUB (51429 kopecks): 1 discounted unit = 257.15, 2 units = 514.30.
        self.request["dishes"][0]["price_kopecks"] = 51429
        self.request["dishes"][0]["discountable"] = True
        # Non-discountable dish with odd price keeps full price after 21:00.
        self.request["dishes"][1]["price_kopecks"] = 60583
        self.request["dishes"][1]["discountable"] = False
        for s in self.request["scenarios"]:
            s["demand"]["roll"] = [0] * 11 + [2]
            s["demand"]["sandwich"] = [0] * 11 + [1]
        for o, qty in zip(self.request["options"], (0, 1, 2), strict=True):
            o["quantities"] = {"roll": qty, "sandwich": 1}

        result = self.evaluate()
        one_unit = result["options"]["balance"]["dishes"]["roll"]["metrics"]
        two_units = result["options"]["stock"]["dishes"]["roll"]["metrics"]
        sandwich = result["options"]["balance"]["dishes"]["sandwich"]["metrics"]

        self.assertEqual(one_unit["mean_discount_sales"], "1.00")
        self.assertEqual(one_unit["mean_revenue_rub"], "257.1500")
        self.assertEqual(two_units["mean_discount_sales"], "2.00")
        self.assertEqual(two_units["mean_revenue_rub"], "514.3000")
        self.assertEqual(sandwich["mean_discount_sales"], "0.00")
        self.assertEqual(sandwich["mean_full_price_sales"], "1.00")
        self.assertEqual(sandwich["mean_revenue_rub"], "605.8300")

    def test_dynamic_third_workshop_grouping_and_totals(self):
        self.request["dishes"].append(
            {
                "sku": "mochi",
                "workshop": "PASTRY",
                "price_kopecks": 25001,
                "cost_kopecks": 9000,
                "popular": False,
                "discountable": True,
                "expires_at": "22:00",
            }
        )
        for o in self.request["options"]:
            o["quantities"]["mochi"] = 2
        for s in self.request["scenarios"]:
            s["demand"]["mochi"] = [0] * 10 + [1, 1]

        result = self.evaluate()
        option = result["options"]["balance"]
        self.assertEqual(
            list(option["workshops"].keys()), ["FACTORY", "PASTRY", "TO_GO"]
        )
        pastry = option["workshops"]["PASTRY"]
        self.assertEqual(pastry["quantity"], 2)
        self.assertEqual(pastry["mean_full_price_sales"], "1.00")
        self.assertEqual(pastry["mean_discount_sales"], "1.00")
        # 250.01 full + 125.01 half-up discounted = 375.02 RUB
        self.assertEqual(pastry["mean_revenue_rub"], "375.0200")
        for key in ("mean_revenue_rub", "batch_cost_rub", "mean_margin_rub"):
            self.assertEqual(
                Decimal(option["total"][key]),
                sum(Decimal(w[key]) for w in option["workshops"].values()),
            )

    def test_apply_discount_kopecks_supports_arbitrary_percentages_in_bps(self):
        # 50% (5000 bps) matches half-up kopeck rounding (price + 1) // 2
        self.assertEqual(apply_discount_kopecks(51429, 5000), 25715)
        self.assertEqual(apply_discount_kopecks(30000, 5000), 15000)
        # 30% (3000 bps, e.g. dish of the day / TO GO step markdown)
        self.assertEqual(apply_discount_kopecks(51429, 3000), 36000)
        # 17.6% (1760 bps, e.g. Udon promo)
        self.assertEqual(apply_discount_kopecks(34000, 1760), 28016)
        # Boundary values: 0% and 100%
        self.assertEqual(apply_discount_kopecks(51429, 0), 51429)
        self.assertEqual(apply_discount_kopecks(51429, 10000), 0)
        with self.assertRaises(ValueError):
            apply_discount_kopecks(-1, 5000)
        with self.assertRaises(ValueError):
            apply_discount_kopecks(1000, 10001)

    def test_custom_markdown_discount_bps_is_applied_in_evaluation(self):
        # 30% evening markdown (3000 bps) on 300.00 RUB -> 210.00 RUB
        self.request["dishes"][0]["markdown_discount_bps"] = 3000
        for s in self.request["scenarios"]:
            s["demand"]["roll"] = [0] * 11 + [2]
        for o in self.request["options"]:
            o["quantities"]["roll"] = 2

        result = self.evaluate()
        metrics = result["options"]["balance"]["dishes"]["roll"]["metrics"]
        self.assertEqual(metrics["mean_discount_sales"], "2.00")
        self.assertEqual(metrics["mean_revenue_rub"], "420.0000")

    def test_unknown_availability_on_popular_dish_blocks_auto_recommendation(self):
        self.request["dishes"][0]["availability_known"] = False
        result = self.evaluate()

        self.assertIsNone(result["recommended_id"])
        self.assertEqual(result["reason_code"], "unknown_popular_risk")
        self.assertIn("unknown_availability:roll", result["warnings"])
        for option in result["options"].values():
            self.assertFalse(option["eligible"])
            self.assertTrue(option["requires_reason"])
            self.assertEqual(option["unknown_risk_skus"], ["roll"])
            self.assertIsNone(option["dishes"]["roll"]["shortage_count"])
            self.assertIsNone(option["dishes"]["roll"]["shortage_rate"])
            self.assertEqual(option["dishes"]["roll"]["shortages"], [])

    def test_unknown_availability_on_non_popular_dish_keeps_recommendation(self):
        self.request["dishes"][1]["availability_known"] = False
        result = self.evaluate()

        self.assertEqual(result["recommended_id"], "balance")
        self.assertIn("unknown_availability:sandwich", result["warnings"])
        balance = result["options"]["balance"]
        self.assertTrue(balance["eligible"])
        self.assertEqual(balance["unknown_risk_skus"], [])
        self.assertIsNone(balance["dishes"]["sandwich"]["shortage_count"])
        self.assertIsNone(balance["dishes"]["sandwich"]["shortage_rate"])

    def test_unknown_popular_risk_not_masked_by_another_options_violation(self):
        # roll has threshold violation only in lean; sandwich is popular with unknown
        # availability across all options -> balance/stock blocked only by unknown risk.
        self.request["dishes"][1]["popular"] = True
        self.request["dishes"][1]["availability_known"] = False
        result = self.evaluate()

        self.assertIsNone(result["recommended_id"])
        self.assertEqual(result["reason_code"], "unknown_popular_risk")
        self.assertEqual(result["options"]["lean"]["violations"], {"roll": 3})
        self.assertEqual(result["options"]["balance"]["violations"], {})
        self.assertEqual(
            result["options"]["balance"]["unknown_risk_skus"], ["sandwich"]
        )
