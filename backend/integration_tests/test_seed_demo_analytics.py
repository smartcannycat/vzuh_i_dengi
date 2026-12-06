"""Tests for idempotent demo analytics seeding and populated analytics APIs."""

import os
from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from backend.access import ADMINISTRATOR, grant_role
from backend.catalog.models import Branch
from backend.storage.demo_analytics import seed_demo_analytics
from backend.storage.models import Order, ReconciliationDay, TradingFact, TransferJob


class SeedDemoAnalyticsTests(TestCase):
    def test_seeds_analytics_idempotently_and_serves_populated_endpoints(self):
        with patch.dict(os.environ, DEMO_PASSWORD="demo-analytics-test"):
            out = StringIO()
            call_command(
                "seed_manager_demo",
                "--with-analytics",
                "--history-days",
                "14",
                stdout=out,
            )
            self.assertIn("seeded 14 analytics days", out.getvalue())

            first_days = ReconciliationDay.objects.filter(branch__code="demo").count()
            first_facts = TradingFact.objects.count()
            first_orders = Order.objects.filter(branch_id="demo").count()
            self.assertEqual(first_days, 14)
            self.assertGreater(first_facts, 500)
            # 14 confirmed historical days + 1 tomorrow draft
            self.assertEqual(first_orders, 15)
            self.assertGreater(
                TransferJob.objects.filter(
                    status=TransferJob.Status.REGISTERED
                ).count(),
                0,
            )

            repeat_out = StringIO()
            call_command(
                "seed_manager_demo",
                "--with-analytics",
                "--history-days",
                "14",
                stdout=repeat_out,
            )
            self.assertIn("seeded 0 analytics days", repeat_out.getvalue())
            self.assertEqual(
                ReconciliationDay.objects.filter(branch__code="demo").count(),
                first_days,
            )
            self.assertEqual(TradingFact.objects.count(), first_facts)
            self.assertEqual(
                Order.objects.filter(branch_id="demo").count(), first_orders
            )

        actor = get_user_model().objects.create_user(username="demo-analytics-admin")
        grant_role(actor, ADMINISTRATOR)
        self.client.force_login(actor)

        overview = self.client.get("/api/v1/branches/demo/analytics/overview")
        self.assertEqual(overview.status_code, 200)
        overview_data = overview.json()
        self.assertIsNotNone(overview_data["financials"])
        self.assertGreater(overview_data["actual"]["total_units"], 0)
        self.assertGreater(overview_data["forecast"]["total_units"], 0)
        self.assertGreater(len(overview_data["leaders"]["revenue"]), 0)
        self.assertGreater(len(overview_data["writeoffs"]["causes"]), 0)

        date_from = overview_data["period"]["from"]
        date_to = overview_data["period"]["to"]

        products = self.client.get(
            f"/api/v1/branches/demo/analytics/products?from={date_from}&to={date_to}"
        )
        self.assertEqual(products.status_code, 200)
        self.assertEqual(products.json()["mode"], "financial")
        self.assertEqual(len(products.json()["items"]), 77)

        recommendations = self.client.get(
            f"/api/v1/branches/demo/analytics/recommendations?from={date_from}&to={date_to}&scope=manual"
        )
        self.assertEqual(recommendations.status_code, 200)
        rec_data = recommendations.json()
        self.assertGreater(rec_data["confirmed_orders"], 0)
        self.assertGreater(rec_data["changed_orders"], 0)
        self.assertGreater(len(rec_data["items"]), 0)

        end = (
            Order.objects.filter(branch_id="demo", confirmed_at__isnull=False)
            .latest("delivery_date")
            .delivery_date
        )
        start = end - timedelta(days=6)
        cmp_end = start - timedelta(days=1)
        cmp_start = cmp_end - timedelta(days=6)
        recon = self.client.get(
            f"/api/v1/branches/demo/reconciliation?date_from={start}&date_to={end}"
            f"&compare_from={cmp_start}&compare_to={cmp_end}"
        )
        self.assertEqual(recon.status_code, 200)
        recon_data = recon.json()
        self.assertEqual(recon_data["period"]["working_days"], 7)
        self.assertEqual(recon_data["comparison"]["working_days"], 7)
        self.assertGreater(recon_data["period"]["metrics"]["sold_units"]["total"], 0)

    def test_refuses_non_demo_branch(self):
        live = Branch.objects.create(
            code="live-point", name="Live", timezone="Asia/Vladivostok"
        )
        user = get_user_model().objects.create_user(username="live-mgr")
        with self.assertRaises(ValueError):
            seed_demo_analytics(
                live,
                user,
                end_date=date(2026, 12, 6),
                days=7,
                build_input=lambda *_args: ({}, {}),
                build_routing=lambda *_args: None,
            )
