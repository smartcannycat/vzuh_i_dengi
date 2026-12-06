"""Branch analytics over imported trading facts and a published recommendation."""

import os
from datetime import datetime, time, timedelta
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase

from backend.access import ADMINISTRATOR, grant_role
from backend.catalog.models import Branch
from backend.reporting.imports import FactBatch, import_facts
from backend.storage.models import ForecastPublication, Order

URL = "/api/v1/branches/demo/analytics/overview"


class AnalyticsOverviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch.dict(os.environ, DEMO_PASSWORD="analytics-overview-test"):
            call_command("seed_manager_demo", stdout=StringIO())
            call_command(
                "seed_manager_demo",
                branch="demo-no-recommendation",
                unknown_risk=True,
                stdout=StringIO(),
            )
        cls.manager = get_user_model().objects.get(username="demo-manager")
        cls.administrator = get_user_model().objects.create_user(
            username="administrator"
        )
        grant_role(cls.administrator, ADMINISTRATOR)
        cls.outside = get_user_model().objects.create_user(username="other")

    def setUp(self):
        self.client.force_login(self.manager)
        self.reporting = Client()
        self.reporting.force_login(self.administrator)
        self.order = Order.objects.get(branch_id="demo")
        self.day = self.order.delivery_date
        self.zone = ZoneInfo(self.order.timezone)
        self.sku = next(iter(self.order.popular_risk_cases))

    def local(self, day, hour):
        return datetime.combine(day, time(hour), self.zone)

    def sales(self, day, *, qty=(), full=True, writeoffs=False):
        stamp = self.local(day, 22)
        trade = {
            "source": "pos",
            "stream": "sales",
            "category": "regular",
            "occurred_at": stamp,
            "sku": self.sku,
        }
        feeds = {"sales": {"source": "pos", "basis": "detail", "complete": full}}
        facts = [
            {
                **trade,
                "external_id": f"{day}-{i}",
                "quantity": units,
                "amount_kopecks": units * 12000,
            }
            for i, units in enumerate(qty)
        ]
        if writeoffs:
            feeds["writeoffs"] = {
                "source": "stock",
                "basis": "detail",
                "complete": True,
            }
            feeds["availability"] = {
                "source": "shelf",
                "tracked_skus": [self.sku],
                "complete": True,
            }
            facts += [
                {
                    "source": "shelf",
                    "external_id": "empty-shelf",
                    "occurred_at": stamp - timedelta(seconds=45),
                    "ended_at": stamp,
                    "sku": self.sku,
                    "stream": "availability",
                },
                {
                    "source": "stock",
                    "external_id": "waste",
                    "occurred_at": stamp,
                    "sku": self.sku,
                    "stream": "writeoffs",
                    "category": "surplus",
                    "quantity": 2,
                    "amount_kopecks": 15000,
                },
                {
                    **trade,
                    "external_id": "ignored-summary",
                    "basis": "summary",
                    "quantity": 99,
                    "amount_kopecks": 990000,
                },
            ]
        return {
            "date": day,
            "recorded_at": stamp,
            "is_open": True,
            "is_final": full,
            "feeds": feeds,
            "facts": facts,
        }

    def overview(self, start=None, end=None, *, url=URL):
        query = {} if start is None else {"from": start, "to": end}
        response = self.reporting.get(url, query)
        self.assertEqual(response.status_code, 200, response.content[:900])
        return response.json()

    def test_signed_actuals_zero_and_missing_keep_independent_coverage(self):
        prior = self.day - timedelta(days=2)
        import_facts(
            FactBatch.model_validate(
                {
                    "branch_id": "demo",
                    "days": [
                        self.sales(prior),
                        self.sales(self.day, qty=(2, -3), writeoffs=True),
                    ],
                }
            )
        )
        overview = self.overview(prior, self.day)
        self.assertEqual(overview["data_mode"], "demo")
        self.assertEqual(
            overview["period"], {"from": prior.isoformat(), "to": self.day.isoformat()}
        )
        actual = overview["actual"]
        self.assertEqual(actual["total_units"], -1)
        self.assertEqual(actual["covered_days"], 2)
        self.assertEqual(actual["complete_days"], 2)
        self.assertEqual([b["sold_units"] for b in actual["buckets"]], [0, None, -1])
        self.assertEqual([d["sold_units"] for d in overview["daily_actual"]], [0, -1])
        self.assertEqual(overview["forecast"]["covered_days"], 1)
        comparison = overview["forecast_comparison"]
        self.assertEqual(comparison["comparable_days"], 1)
        self.assertEqual(comparison["actual_units"], -1)
        self.assertEqual(
            comparison["forecast_units"], overview["forecast"]["total_units"]
        )
        sources = overview["forecast_sources"]
        self.assertEqual(sources[0]["calculation_id"], self.order.calculation_id)
        self.assertEqual(sources[0]["date"], self.day.isoformat())
        self.assertEqual(overview["financials"]["revenue_rub"], "-120.0000")
        self.assertIsNone(overview["financials"]["receipts"])
        self.assertIsNone(overview["financials"]["profit_rub"])
        self.assertEqual(overview["financials"]["profit_total_products"], 1)
        self.assertEqual(overview["sales_mix"]["full_price_units"], 2)
        self.assertEqual(overview["sales_mix"]["returned_units"], 3)
        self.assertEqual(overview["sales_mix"]["net_sold_units"], -1)
        self.assertEqual(
            overview["popular_availability"],
            {
                "coverage": "partial",
                "stockout_days": 1,
                "unavailable_minutes": 1,
                "observed_minutes": 1,
                "expected_minutes": None,
            },
        )
        self.assertEqual(overview["writeoffs"]["written_units"], 2)
        self.assertEqual(
            overview["writeoffs"]["writeoffs_by_category"]["surplus"]["cost_rub"],
            "150.0000",
        )
        self.assertEqual(overview["leaders"]["sold"][0]["sold_units"], -1)

        totals = self.reporting.get(
            "/api/v1/branches/demo/reconciliation",
            {"date_from": prior, "date_to": self.day},
        ).json()["period"]["metrics"]
        self.assertEqual(totals["sold_units"]["total"], actual["total_units"])
        self.assertEqual(
            totals["writeoff_units"]["total"], overview["writeoffs"]["written_units"]
        )

    def test_prior_publication_survives_patch_and_confirmation(self):
        reference = self.overview(self.day, self.day)
        self.assertEqual(reference["actual"]["total_units"], None)
        self.assertEqual(reference["forecast"]["covered_days"], 1)
        original = self.order.calculation.original
        expected = original["options"][original["recommended_id"]]["total"]
        self.assertAlmostEqual(
            reference["forecast"]["total_units"],
            float(expected["mean_full_price_sales"])
            + float(expected["mean_discount_sales"]),
        )
        url = f"/api/v1/orders/{self.order.pk}"
        changed = self.reporting.patch(
            url,
            {
                "version": self.order.version,
                "option_id": "balance",
                "quantities": {self.sku: 8},
            },
            content_type="application/json",
        )
        self.assertEqual(changed.status_code, 200, changed.content[:600])
        confirmed = self.reporting.post(
            url + "/confirm",
            {"version": changed.json()["order"]["version"], "reason": "Тест"},
            content_type="application/json",
        )
        self.assertEqual(confirmed.status_code, 202, confirmed.content[:600])
        self.order.refresh_from_db()
        self.assertEqual(self.order.confirmed_by, self.administrator)
        after = self.overview(self.day, self.day)
        self.assertEqual(after["forecast_sources"], reference["forecast_sources"])
        self.assertEqual(after["forecast"], reference["forecast"])
        self.assertEqual(after["fulfillment"]["ordered"]["coverage"], "complete")
        self.assertIsNone(after["fulfillment"]["received"]["units"])

    def test_default_period_no_recommendation_and_partial_bucket(self):
        observed = self.day - timedelta(days=4)
        # Newer pending days without observations must not move the default window.
        import_facts(
            FactBatch.model_validate(
                {
                    "branch_id": "demo",
                    "days": [
                        self.sales(observed, qty=(3,), full=False),
                        self.sales(self.day, full=False),
                    ],
                }
            )
        )
        overview = self.overview()
        self.assertEqual(overview["period"]["to"], observed.isoformat())
        self.assertEqual(
            overview["period"]["from"], (observed - timedelta(days=6)).isoformat()
        )
        self.assertEqual(overview["actual"]["total_units"], 3)
        self.assertEqual(overview["actual"]["complete_days"], 0)
        long = self.overview(self.day - timedelta(days=8), self.day)
        self.assertEqual(len(long["actual"]["buckets"]), 5)
        self.assertEqual(long["forecast_comparison"]["comparable_days"], 0)
        missing = self.overview(
            self.day,
            self.day,
            url="/api/v1/branches/demo-no-recommendation/analytics/overview",
        )
        self.assertIsNone(missing["forecast"]["total_units"])
        self.assertEqual(missing["forecast_sources"], [])
        self.assertIsNone(
            ForecastPublication.objects.get(
                order__branch_id="demo-no-recommendation"
            ).sold_units
        )

    def test_access_and_period_input(self):
        self.client.logout()
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.client.force_login(self.outside)
        self.assertEqual(self.client.get(URL).status_code, 403)
        for query in (
            {"from": "2026-01-01"},
            {"to": "2026-01-01"},
            {"from": "2026-12-01", "to": "2026-11-30"},
            {"from": "2019-12-31", "to": "2020-01-01"},
            {"from": "2026-02-29", "to": "2026-03-01"},
            {"from": "2026-1-01", "to": "2026-01-02"},
        ):
            with self.subTest(query=query):
                self.assertEqual(self.reporting.get(URL, query).status_code, 422)

    def test_administrator_can_read_analytics_of_active_branches(self):
        branch_url = "/api/v1/branches/demo"
        product_url = f"{branch_url}/analytics/products/{self.sku}"
        for path in (
            URL,
            f"{branch_url}/analytics/products",
            product_url,
            f"{product_url}/deliveries",
            f"{branch_url}/analytics/recommendations",
            URL.replace("/demo/", "/demo-no-recommendation/"),
        ):
            with self.subTest(path=path):
                response = self.reporting.get(path)
                self.assertEqual(response.status_code, 200, response.content[:900])

        self.assertEqual(
            self.reporting.get(
                f"{branch_url}/reconciliation",
                {"date_from": self.day, "date_to": self.day},
            ).status_code,
            200,
        )
        self.assertEqual(self.reporting.get(f"{branch_url}/plan").status_code, 200)
        Branch.objects.filter(code="demo").update(is_active=False)
        self.assertEqual(self.reporting.get(URL).status_code, 403)
        self.assertEqual(self.reporting.get(f"{branch_url}/plan").status_code, 403)

    def test_manager_can_read_assigned_orders_only(self):
        branch_url = "/api/v1/branches/demo"
        product_url = f"{branch_url}/analytics/products/{self.sku}"
        for path in (
            URL,
            f"{branch_url}/analytics/products",
            product_url,
            f"{product_url}/deliveries",
            f"{branch_url}/analytics/recommendations",
            URL.replace("/demo/", "/demo-no-recommendation/"),
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json()["code"], "branch_access_denied")
        session = self.client.get("/api/v1/session").json()
        self.assertIn("demo", [branch["branch_id"] for branch in session["branches"]])
        self.assertEqual(session["analytics_branches"], [])
        self.assertEqual(self.client.get(f"{branch_url}/plan").status_code, 200)
