import unittest

from backend.orders import InvalidRequest, evaluate_orders
from backend.tests.example import example_request


class ValidationTests(unittest.TestCase):
    def reject(self, edit, message):
        request = example_request()
        edit(request)
        with self.assertRaisesRegex(InvalidRequest, message):
            evaluate_orders(request)

    def test_duplicate_ids(self):
        for field, key in [("dishes", "sku"), ("options", "id"), ("scenarios", "id")]:
            with self.subTest(field=field):
                request = example_request()
                request[field][1][key] = request[field][0][key]
                with self.assertRaisesRegex(InvalidRequest, "duplicate"):
                    evaluate_orders(request)

    def test_wrong_cardinality_and_incomplete_rows(self):
        self.reject(lambda r: r["dishes"].clear(), "dishes")
        self.reject(lambda r: r["options"].pop(), "expected 3")
        self.reject(lambda r: r["scenarios"].pop(), "expected 20")
        self.reject(
            lambda r: r["dishes"][0].pop("price_kopecks"), "missing.*price_kopecks"
        )
        self.reject(
            lambda r: r["options"][0]["quantities"].pop("roll"), "missing.*roll"
        )
        self.reject(
            lambda r: r["options"][0]["quantities"].update(extra=1), "unexpected.*extra"
        )
        self.reject(lambda r: r["scenarios"][0]["demand"].pop("roll"), "missing.*roll")
        self.reject(
            lambda r: r["scenarios"][0]["demand"]["roll"].pop(), "interval values"
        )
        self.reject(
            lambda r: r["options"][0].update(reason="override"), "unexpected.*reason"
        )

    def test_invalid_quantities_demand_and_money(self):
        for value in (-1, True, 1.5, "9", None):
            with self.subTest(value=value):
                request = example_request()
                request["options"][0]["quantities"]["roll"] = value
                with self.assertRaisesRegex(InvalidRequest, "quantities.*roll"):
                    evaluate_orders(request)
                request = example_request()
                request["scenarios"][0]["demand"]["roll"][0] = value
                with self.assertRaisesRegex(InvalidRequest, "s01.*roll.*10:00"):
                    evaluate_orders(request)
        self.reject(lambda r: r["dishes"][0].update(cost_kopecks=False), "cost_kopecks")
        self.reject(lambda r: r["dishes"][0].update(price_kopecks=-2), "price_kopecks")
        self.reject(
            lambda r: r["dishes"][0].update(markdown_discount_bps=-1),
            "markdown_discount_bps",
        )
        self.reject(
            lambda r: r["dishes"][0].update(markdown_discount_bps=10001),
            "markdown_discount_bps",
        )
        self.reject(
            lambda r: r["dishes"][0].update(markdown_discount_bps=True),
            "markdown_discount_bps",
        )
        self.reject(
            lambda r: r["dishes"][0].update(discountable=True, markdown_discount_bps=0),
            "must be > 0",
        )
        self.reject(
            lambda r: r["dishes"][0].update(
                discountable=False, markdown_discount_bps=3000
            ),
            "must be 0",
        )

    def test_schedule_and_expiry(self):
        self.reject(lambda r: r.update(opens_at="21:00"), "opens_at")
        self.reject(lambda r: r.update(closes_at="21:00"), "closes_at")
        self.reject(lambda r: r.update(markdown_at="20:00"), "markdown_at")
        self.reject(lambda r: r.update(opens_at="9:00"), "HH:MM")
        self.reject(lambda r: r["interval_starts"].remove("21:00"), "missing 21:00")
        self.reject(lambda r: r["interval_starts"].remove("15:00"), "missing 15:00")
        self.reject(lambda r: r["interval_starts"].reverse(), "increasing")
        self.reject(lambda r: r["interval_starts"].append("21:00"), "increasing")
        self.reject(lambda r: r["interval_starts"].append("22:00"), "boundaries")
        self.reject(
            lambda r: r["dishes"][0].update(expires_at="20:30"), "split interval"
        )
        self.reject(lambda r: r["dishes"][0].update(expires_at="22:30"), "outside")
        self.reject(lambda r: r["dishes"][0].update(expires_at="10:00"), "outside")

    def test_invalid_metadata_and_types(self):
        self.reject(lambda r: r.update(branch_id=" "), "branch_id")
        self.reject(lambda r: r.update(delivery_date="2026-02-30"), "delivery_date")
        self.reject(lambda r: r.update(delivery_date="20261206"), "delivery_date")
        self.reject(lambda r: r.update(timezone=None), "timezone")
        self.reject(lambda r: r["dishes"][0].update(workshop=""), "workshop")
        self.reject(lambda r: r["dishes"][0].update(workshop=" TO_GO"), "workshop")
        self.reject(lambda r: r["dishes"][0].update(workshop=123), "workshop")
        self.reject(lambda r: r["dishes"][0].update(popular=1), "popular")
        self.reject(
            lambda r: r["dishes"][0].update(discountable="false"), "discountable"
        )
        self.reject(
            lambda r: r["dishes"][0].update(availability_known="yes"),
            "availability_known",
        )
        self.reject(
            lambda r: r["options"][0].update(quantities=[]), "expected an object"
        )
        self.reject(lambda r: r.update(scenarios={}), "list")
