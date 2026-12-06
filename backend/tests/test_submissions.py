from dataclasses import replace
from datetime import time
from unittest import TestCase

from backend.service.submissions import InvalidSelection, prepare_submissions
from backend.tests.onec_example import example_order


class PrepareSubmissionsTests(TestCase):
    def setUp(self):
        self.plan, self.quantities, self.reviewed = example_order()
        self.current = self.reviewed.copy()

    def prepare(self):
        return prepare_submissions(
            self.plan,
            self.quantities,
            reviewed=self.reviewed,
            current=self.current.values(),
        )

    def assert_invalid(self, code, sku=None):
        original = self.quantities.copy()
        with self.assertRaises(InvalidSelection) as error:
            self.prepare()
        self.assertEqual((error.exception.code, error.exception.sku), (code, sku))
        self.assertEqual(self.quantities, original)

    def test_groups_preserve_quantities_and_ignore_input_order(self):
        submissions = self.prepare()
        self.assertEqual(len(submissions), 3)
        lines = [line for sub in submissions for line in sub.lines]
        self.assertEqual(len(lines), len(self.quantities))
        self.assertEqual({line.sku: line.quantity for line in lines}, self.quantities)
        self.quantities = dict(reversed(self.quantities.items()))
        self.current = dict(reversed(self.current.items()))
        self.assertEqual(self.prepare(), submissions)
        self.plan = replace(self.plan, version=2)
        self.assertTrue(
            {s.external_key for s in submissions}.isdisjoint(
                s.external_key for s in self.prepare()
            )
        )

    def test_zero_and_omitted_dishes_do_not_require_a_route(self):
        self.quantities["SKU_001"] = 0
        del self.current["SKU_001"]
        del self.quantities["SKU_043"]
        self.current["SKU_043"] = replace(self.current["SKU_043"], item_ref="")
        (submission,) = self.prepare()
        self.assertEqual(submission.workshop_id, "TO_GO")
        self.assertEqual(self.quantities["SKU_001"], 0)

    def test_rejects_empty_order_and_non_integer_portions(self):
        self.quantities = {"SKU_057": 0}
        self.assert_invalid("empty_order")
        for quantity in (-1, True, 1.5, "2", None):
            with self.subTest(quantity=quantity):
                self.quantities["SKU_057"] = quantity
                self.assert_invalid("invalid_quantity", "SKU_057")

    def test_selected_dish_must_be_in_the_reviewed_and_current_catalog(self):
        self.quantities["unknown"] = 1
        self.assert_invalid("missing_route", "unknown")
        del self.quantities["unknown"]
        del self.reviewed["SKU_057"]
        self.assert_invalid("route_changed", "SKU_057")

    def test_only_routes_for_the_same_branch_and_date_count(self):
        route = self.current.pop("SKU_043")
        self.current["other_branch"] = replace(route, branch_id="another")
        self.current["other_day"] = replace(route, delivery_date=self.plan.order_date)
        self.assert_invalid("missing_route", route.sku)
        self.current[route.sku] = route
        self.assertEqual(len(self.prepare()), 3)
        self.current["overlap"] = route
        self.assert_invalid("ambiguous_route", route.sku)

    def test_missing_references_and_invalid_headers_block_the_whole_order(self):
        route = self.current["SKU_057"]
        for invalid in (
            replace(route, item_ref=" "),
            replace(route, unit_ref=""),
            replace(route, workshop_id=""),
            replace(route, header=replace(route.header, recipient_warehouse_ref="")),
            replace(route, header=replace(route.header, delivery_time=time(10, 0, 5))),
        ):
            with self.subTest(route=invalid):
                self.current[route.sku] = invalid
                self.assert_invalid("incomplete_route", route.sku)

    def test_changed_assignment_requires_a_fresh_review(self):
        route = self.current["SKU_057"]
        for changed in (
            replace(route, workshop_id="other"),
            replace(route, route_version="v2"),
            replace(route, header=replace(route.header, sender_warehouse_ref="other")),
        ):
            with self.subTest(route=changed):
                self.current[route.sku] = changed
                self.assert_invalid("route_changed", route.sku)

    def test_group_rejects_conflicting_headers_or_duplicate_items(self):
        route = self.current["SKU_057"]
        for changed, code in (
            (
                replace(route, header=replace(route.header, menu_ref="other")),
                "incompatible_header",
            ),
            (
                replace(route, item_ref=self.current["SKU_054"].item_ref),
                "duplicate_item",
            ),
        ):
            with self.subTest(code=code):
                self.reviewed[route.sku] = self.current[route.sku] = changed
                self.assert_invalid(code, route.sku)

    def test_rejects_invalid_plan(self):
        self.plan = replace(self.plan, timezone="Missing/Zone")
        self.assert_invalid("invalid_timezone")
        self.plan = replace(self.plan, version=True)
        self.assert_invalid("invalid_plan")
