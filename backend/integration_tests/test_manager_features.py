"""Exercise the manager's remaining actions using the public HTTP contract."""

import os
from datetime import datetime, time, timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from backend.access import ADMINISTRATOR, grant_role
from backend.reporting.imports import FactBatch, import_facts
from backend.storage.models import (
    ForecastPublication,
    ManagerDemandFactor,
    MovementClose,
    MovementFact,
    Order,
)

BRANCH = "/api/v1/branches/demo"
ANALYTICS = BRANCH + "/analytics"


class ManagerFeaturesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch.dict(os.environ, DEMO_PASSWORD="manager-features-test"):
            call_command("seed_manager_demo", stdout=StringIO())
        cls.manager = get_user_model().objects.get(username="demo-manager")
        cls.outside = get_user_model().objects.create_user(username="outside")

    def setUp(self):
        self.client.force_login(self.manager)
        self.order = Order.objects.get(branch_id="demo")
        self.sku = next(iter(self.order.popular_risk_cases))
        self.base = f"/api/v1/orders/{self.order.pk}"
        self.day = self.order.delivery_date
        self.range = {"from": self.day, "to": self.day}

    def read(self, url, params=None):
        response = self.client.get(url, params or {})
        self.assertEqual(response.status_code, 200, response.content[:900])
        return response.json()

    def patch_stock(self, version, changes, *, quantities=None, status=200):
        response = self.client.patch(
            self.base,
            {
                "version": version,
                "option_id": "balance",
                "quantities": quantities or {},
                "stock_overrides": changes,
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, status, response.content[:600])
        return response.json()

    def confirm(self, version):
        response = self.client.post(
            self.base + "/confirm",
            {
                "version": version,
                "reason": "Тест",
                "unknown_risk_reason": "Тест",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 202, response.content[:600])
        self.order.refresh_from_db()

    def dish(self, plan):
        return next(dish for dish in plan["dishes"] if dish["sku"] == self.sku)

    def test_explicit_zero_then_clear_and_recalculate_without_changing_original(self):
        plan = self.read(self.base + "/plan")
        version = plan["order"]["version"]
        forecast = ForecastPublication.objects.get(order=self.order).sold_units
        self.assertTrue(plan["can_edit"])
        self.assertTrue(self.dish(plan)["can_edit_stock"])
        self.assertIsNone(self.dish(plan)["stock_override_units"])

        no_stock = self.patch_stock(version, {self.sku: 0})
        version += 1
        self.assertEqual(self.dish(no_stock)["stock_override_units"], 0)

        stocked = self.patch_stock(version, {self.sku: 20})
        version += 1
        self.assertEqual(self.dish(stocked)["available_stock_units"], 20)
        self.assertEqual(stocked["order"]["quantities"], plan["order"]["quantities"])
        self.assertEqual(stocked["options"], plan["options"])
        self.assertLess(
            stocked["assessment"]["dish_estimates"][self.sku]["mean_shortage_units"],
            stocked["before"]["dish_estimates"][self.sku]["mean_shortage_units"],
        )
        self.assertIn(self.sku, stocked["before_items"])
        self.assertEqual(
            ForecastPublication.objects.get(order=self.order).sold_units, forecast
        )
        self.assertEqual(
            self.patch_stock(version - 1, {self.sku: None}, status=409)["code"],
            "stale_version",
        )

        cleared = self.patch_stock(version, {self.sku: None})
        version += 1
        self.assertIsNone(self.dish(cleared)["stock_override_units"])
        self.assertEqual(cleared["assessment"], plan["assessment"])
        self.confirm(version)
        self.assertFalse(self.read(self.base + "/plan")["can_edit"])
        self.assertEqual(
            self.patch_stock(version, {self.sku: 0}, status=409)["code"],
            "order_confirmed",
        )

    def test_factor_replay_is_idempotent_and_preserves_the_saved_scope(self):
        path = self.base + "/demand-factors"
        payload = {
            "version": self.order.version,
            "request_id": str(uuid4()),
            "kind": "offer",
            "name": "  Дегустация  ",
            "sku": self.sku,
            "start_date": self.day.isoformat(),
            "end_date": self.day.isoformat(),
        }

        def post(data, status):
            response = self.client.post(path, data, content_type="application/json")
            self.assertEqual(response.status_code, status, response.content[:600])
            return response.json()

        created = post(payload, 201)
        self.assertEqual(created["plan"]["order"]["version"], self.order.version + 1)
        self.assertEqual(
            created["plan"]["demand_factors"],
            [
                {
                    "factor_id": created["factor_id"],
                    "kind": "offer",
                    "name": "Дегустация",
                    "sku": self.sku,
                    "start_date": self.day.isoformat(),
                    "end_date": self.day.isoformat(),
                    "impact_units": None,
                }
            ],
        )
        self.assertEqual(post(payload, 200), created)
        self.assertEqual(
            post({**payload, "name": "Другая"}, 409)["code"], "request_id_conflict"
        )
        next_version = created["plan"]["order"]["version"]
        self.assertEqual(
            post(
                {
                    **payload,
                    "version": next_version,
                    "request_id": str(uuid4()),
                    "sku": "unknown",
                },
                422,
            )["code"],
            "unknown_sku",
        )
        self.confirm(next_version)
        self.assertEqual(
            post({**payload, "version": next_version, "request_id": str(uuid4())}, 409)[
                "code"
            ],
            "order_confirmed",
        )
        self.assertEqual(post(payload, 200)["factor_id"], created["factor_id"])
        self.client.force_login(self.outside)
        post(payload, 403)
        self.assertEqual(ManagerDemandFactor.objects.count(), 1)

    def test_order_date_continuations_are_bound_to_selection_and_revision(self):
        dates = self.read(BRANCH + "/orders")
        self.assertEqual(dates["items"][0]["order_id"], self.order.pk)
        previous = [
            Order(
                id=f"past-{n}",
                branch_id="demo",
                timezone=self.order.timezone,
                order_date=self.day - timedelta(days=n + 1),
                delivery_date=self.day - timedelta(days=n),
                version=1,
                assessment_version=1,
                calculation_id="legacy",
                quantities={},
                reviewed_routes={},
                popular_risk_cases={},
            )
            for n in range(1, 101)
        ]
        Order.objects.bulk_create(previous)
        bounds = {"from": self.day - timedelta(days=100), "to": self.day}
        first = self.read(BRANCH + "/orders", bounds)
        self.assertEqual(len(first["items"]), 100)
        cursor = first["next_cursor"]
        self.assertEqual(
            len(self.read(BRANCH + "/orders", {**bounds, "cursor": cursor})["items"]), 1
        )
        self.assertEqual(
            self.client.get(
                BRANCH + "/orders", {**self.range, "cursor": cursor}
            ).json()["code"],
            "cursor_expired",
        )
        Order.objects.filter(pk=self.order.pk).update(version=2)
        self.assertEqual(
            self.client.get(
                BRANCH + "/orders", {**bounds, "cursor": cursor}
            ).status_code,
            409,
        )

    def test_product_history_receipts_and_manual_recommendations_have_independent_facts(
        self,
    ):
        patch_result = self.patch_stock(
            self.order.version, {}, quantities={self.sku: 8}
        )
        self.confirm(patch_result["order"]["version"])
        zone = ZoneInfo(self.order.timezone)
        stamp = datetime.combine(self.day, time(18), zone)
        facts = [
            {
                "source": "pos",
                "external_id": f"sales-{i}",
                "stream": "sales",
                "occurred_at": stamp,
                "sku": self.sku,
                "category": "regular",
                "quantity": units,
                "amount_kopecks": units * 12000,
            }
            for i, units in enumerate((2, -3))
        ]
        import_facts(
            FactBatch.model_validate(
                {
                    "branch_id": "demo",
                    "days": [
                        {
                            "date": self.day,
                            "recorded_at": stamp,
                            "is_open": True,
                            "is_final": True,
                            "feeds": {
                                "sales": {
                                    "source": "pos",
                                    "basis": "detail",
                                    "complete": True,
                                }
                            },
                            "facts": facts,
                        }
                    ],
                }
            )
        )
        shipment = next(
            job
            for job in self.order.submissions.all()
            if any(line["sku"] == self.sku for line in job.payload["lines"])
        )
        MovementFact.objects.create(
            submission=shipment,
            sku=self.sku,
            source="warehouse",
            external_id="received-1",
            revision=1,
            occurred_at=stamp,
            kind="receipt",
            quantity=5,
        )
        administrator = get_user_model().objects.create_user(username="report-operator")
        grant_role(administrator, ADMINISTRATOR)
        self.client.force_login(administrator)
        products = self.read(ANALYTICS + "/products", self.range)
        self.assertEqual(products["mode"], "financial")
        product = next(item for item in products["items"] if item["sku"] == self.sku)
        detail = self.read(ANALYTICS + f"/products/{self.sku}", self.range)
        self.assertEqual(product["sold_units"], 2)
        self.assertEqual(detail["history"]["total_units"], 2)
        self.assertEqual(detail["sales_mix"]["net_sold_units"], -1)
        self.assertEqual(detail["delivery"]["ordered_units"], 8)
        self.assertEqual(product["fulfillment"], detail["fulfillment"])
        deliveries = self.read(
            ANALYTICS + f"/products/{self.sku}/deliveries", self.range
        )
        delivery = deliveries["items"][0]
        self.assertEqual(delivery["receipts"][0]["units"], 5)
        self.assertIsNone(delivery["delivery_result"])
        self.assertIsNone(delivery["fulfillment"]["shortfall_units"])
        manual = self.read(
            ANALYTICS + "/recommendations", {**self.range, "scope": "manual"}
        )
        self.assertEqual(
            (manual["confirmed_positions"], manual["changed_positions"]), (77, 1)
        )
        item = manual["items"][0]
        self.assertEqual(
            (item["sku"], item["ordered_units"], item["selected_option_units"]),
            (self.sku, 8, 9),
        )
        self.assertEqual(item["fulfillment"], delivery["fulfillment"])
        MovementClose.objects.create(
            submission=shipment, revision=1, recorded_at=stamp, receipt_closed_at=stamp
        )
        closed = self.read(ANALYTICS + f"/products/{self.sku}/deliveries", self.range)[
            "items"
        ][0]
        self.assertEqual(closed["fulfillment"]["reconciliation_status"], "closed")
        self.assertEqual(closed["fulfillment"]["shortfall_units"], 3)
        self.assertIsNone(closed["delivery_result"])
        self.assertEqual(
            len(
                self.read(
                    ANALYTICS + "/recommendations", {**self.range, "scope": "all"}
                )["items"]
            ),
            77,
        )
        self.assertEqual(
            self.client.get(ANALYTICS + "/products/missing", self.range).status_code,
            404,
        )
        self.client.force_login(self.outside)
        self.assertEqual(
            self.client.get(ANALYTICS + "/products", self.range).status_code, 403
        )
