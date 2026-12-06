"""Reconcile confirmed and registered orders using versioned test facts."""

import json
import os
from datetime import date, datetime, time, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase

from backend.access import ADMINISTRATOR, MANAGER, grant_role
from backend.adapters.onec import OneCSimulator
from backend.jobs.queue import process_next
from backend.reporting.imports import FactBatch, InvalidFacts, import_facts
from backend.storage.models import MovementFact, Order, TradingFact

ZONE = ZoneInfo("Asia/Vladivostok")
BRANCH_URL = "/api/v1/branches/demo/reconciliation"


def at(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour), ZONE)


def day_data(day, *, units=None, sku=None, final=True, is_open=True):
    stamp = at(day, 23).isoformat()
    facts = []
    if units is not None:
        facts.append(
            {
                "external_id": f"sales-{day}",
                "source": "pos",
                "stream": "sales",
                "quantity": units,
                "amount_kopecks": units * 12000,
                "category": "regular",
                "sku": sku,
                "occurred_at": stamp,
            }
        )
    return {
        "date": day.isoformat(),
        "recorded_at": stamp,
        "is_open": is_open,
        "is_final": final,
        "feeds": {
            "sales": {"source": "pos", "basis": "detail", "complete": final},
            "writeoffs": {"source": "stock", "basis": "detail", "complete": final},
        },
        "facts": facts,
    }


class ReconciliationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch.dict(os.environ, DEMO_PASSWORD="reconciliation-test"):
            call_command("seed_manager_demo", stdout=StringIO())
        cls.manager = get_user_model().objects.get(username="demo-manager")
        cls.administrator = get_user_model().objects.create_user(
            username="administrator"
        )
        grant_role(cls.administrator, ADMINISTRATOR)
        cls.other = get_user_model().objects.create_user(username="other")

    def setUp(self):
        self.client.force_login(self.manager)
        self.reporting = Client()
        self.reporting.force_login(self.administrator)
        self.order = Order.objects.get(branch_id="demo")
        self.base = f"/api/v1/orders/{self.order.pk}"
        self.day = self.order.delivery_date
        self.sku = next(iter(self.order.popular_risk_cases))
        self.second = next(
            sku
            for sku in self.order.quantities
            if sku not in self.order.popular_risk_cases
        )

    def load(self, **batch):
        payload = {"branch_id": "demo", **batch}
        import_facts(FactBatch.model_validate(payload))

    def confirm(self):
        quantities = dict.fromkeys(self.order.quantities, 0)
        quantities.update({self.sku: 20, self.second: 3})
        edit = self.client.patch(
            self.base,
            {
                "version": self.order.version,
                "option_id": "balance",
                "quantities": quantities,
            },
            content_type="application/json",
        )
        self.assertEqual(edit.status_code, 200, edit.content[:500])
        self.order.refresh_from_db()
        confirmed = self.client.post(
            self.base + "/confirm",
            {
                "version": self.order.version,
                "reason": "Тест",
                "unknown_risk_reason": "Тест",
            },
            content_type="application/json",
        )
        self.assertEqual(confirmed.status_code, 202, confirmed.content[:500])
        self.order.refresh_from_db()

    def register(self, path: Path):
        adapter = OneCSimulator(path / "onec.sqlite3")
        while process_next(adapter, resend_if_missing=True):
            pass

    def transfer(self, sku, *movements, close=None):
        job = next(
            job
            for job in self.order.submissions.all()
            if any(line["sku"] == sku for line in job.payload["lines"])
        )
        return {
            "submission_id": str(job.pk),
            "base_document_ref": job.document_ref,
            **{
                key: job.payload[key]
                for key in (
                    "organization_ref",
                    "sender_warehouse_ref",
                    "recipient_warehouse_ref",
                )
            },
            "movements": [self.movement(job, sku, *movement) for movement in movements],
            "close": close,
        }

    def movement(self, job, sku, external_id, kind, quantity, revision=1):
        line = next(item for item in job.payload["lines"] if item["sku"] == sku)
        return {
            "source": "warehouse",
            "external_id": external_id,
            "revision": revision,
            "occurred_at": at(self.day, 10).isoformat(),
            "item_ref": line["item_ref"],
            "unit_ref": line["unit_ref"],
            "kind": kind,
            "quantity": quantity,
        }

    def report(self):
        response = self.client.get(self.base + "/reconciliation")
        self.assertEqual(response.status_code, 200, response.content[:800])
        return response.json()

    def branch(self, first, last, compare=None):
        query = {"date_from": first, "date_to": last}
        if compare:
            query.update(compare_from=compare[0], compare_to=compare[1])
        response = self.reporting.get(BRANCH_URL, query)
        self.assertEqual(response.status_code, 200, response.content[:800])
        return response.json()

    def test_partial_delivery_and_versioned_correction_through_http(self):
        self.confirm()
        self.assertEqual(
            self.reporting.get(self.base + "/reconciliation").status_code, 200
        )
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self.register(directory)
            empty = self.report()
            self.assertEqual(empty["day_status"], "missing")
            self.assertTrue(all(w["document_ref"] for w in empty["workshops"]))
            metrics = {item["sku"]: item["metrics"] for item in empty["items"]}
            self.assertEqual(
                metrics[self.sku]["received_units"], {"value": None, "complete": False}
            )

            partial = self.transfer(
                self.sku,
                ("ship-a", "shipment", 20),
                ("accept-a1", "receipt", 7),
                ("accept-a2", "receipt", 5),
            )
            source_file = directory / "facts.json"
            source_file.write_text(
                json.dumps({"branch_id": "demo", "deliveries": [partial]})
            )
            call_command(
                "import_reconciliation_facts", str(source_file), stdout=StringIO()
            )
            call_command(
                "import_reconciliation_facts", str(source_file), stdout=StringIO()
            )
            metrics = next(
                i["metrics"] for i in self.report()["items"] if i["sku"] == self.sku
            )
            self.assertEqual(
                metrics["received_units"], {"value": 12, "complete": False}
            )
            self.assertIsNone(metrics["shortfall_units"]["value"])
            self.assertEqual(MovementFact.objects.count(), 3)

        closed = {
            "recorded_at": at(self.day, 12).isoformat(),
            "shipment_closed_at": at(self.day, 11).isoformat(),
            "receipt_closed_at": at(self.day, 11).isoformat(),
        }
        with_overage = self.transfer(
            self.second, ("accept-b", "receipt", 11), close=closed
        )
        day = day_data(self.day, units=11, sku=self.sku)
        day["facts"] += [
            {
                **day["facts"][0],
                "external_id": "return",
                "quantity": -1,
                "amount_kopecks": -12000,
            },
            {
                **day["facts"][0],
                "external_id": "markdown",
                "quantity": 2,
                "category": "markdown",
                "amount_kopecks": 12000,
            },
            {
                **day["facts"][0],
                "external_id": "promo",
                "quantity": 1,
                "category": "promo",
                "amount_kopecks": 8000,
            },
            {
                **day["facts"][0],
                "external_id": "duplicate-summary",
                "quantity": 80,
                "basis": "summary",
                "amount_kopecks": 960000,
            },
        ]
        for category, qty, amount in (("surplus", 2, 10000), ("damage", 1, 5000)):
            day["facts"].append(
                {
                    "source": "stock",
                    "external_id": category,
                    "occurred_at": day["recorded_at"],
                    "stream": "writeoffs",
                    "category": category,
                    "sku": self.sku,
                    "quantity": qty,
                    "amount_kopecks": amount,
                }
            )
        self.load(days=[day], deliveries=[{**partial, "close": closed}, with_overage])
        result = self.report()
        self.assertEqual(result["day_status"], "final")
        item = next(i for i in result["items"] if i["sku"] == self.sku)
        metrics = item["metrics"]
        self.assertEqual(metrics["shortfall_units"], {"value": 8, "complete": True})
        self.assertEqual(metrics["shipped_units"], {"value": 20, "complete": True})
        self.assertEqual(metrics["sold_regular_units"]["value"], 10)
        self.assertEqual(metrics["sold_markdown_units"]["value"], 2)
        self.assertEqual(metrics["sold_promo_units"]["value"], 1)
        self.assertEqual(metrics["sold_units"]["value"], 13)
        self.assertEqual(metrics["revenue_kopecks"]["value"], 140000)
        self.assertEqual(metrics["writeoff_surplus_cost_kopecks"]["value"], 10000)
        self.assertEqual(metrics["writeoff_damage_units"]["value"], 1)
        self.assertEqual(
            metrics["popular_unavailable_seconds"], {"value": None, "complete": False}
        )
        self.assertEqual(item["unavailability"], [])

        change = self.transfer(self.sku, ("accept-a2", "receipt", 6, 2))
        self.load(deliveries=[change])
        self.load(deliveries=[partial])
        latest = self.branch(self.day, self.day)["period"]["metrics"]
        self.assertEqual(latest["received_units"]["total"], 24)
        self.assertEqual(latest["shortfall_units"]["total"], 7)
        self.assertEqual(latest["sold_units"]["total"], 13)
        quantities = self.order.quantities
        self.order.refresh_from_db()
        self.assertEqual(self.order.quantities, quantities)
        self.assertEqual(self.order.version, result["version"])

    def test_periods_of_different_lengths_overlap_and_preserve_coverage(self):
        base = self.day - timedelta(days=22)
        days = [
            day_data(base + timedelta(days=index), units=10, sku=self.sku)
            for index in range(10)
        ]
        self.load(days=days)
        self.load(days=days)
        self.assertEqual(TradingFact.objects.count(), 10)

        current = (base, base + timedelta(days=6))
        comparison = (base, base + timedelta(days=9))
        result = self.branch(*current, comparison)
        first = result["period"]["metrics"]["sold_units"]
        second = result["comparison"]["metrics"]["sold_units"]
        self.assertEqual((first["total"], second["total"]), (70, 100))
        self.assertEqual((first["complete_days"], second["complete_days"]), (7, 10))
        self.assertEqual(first["mean_per_working_day"], "10.0000")
        self.assertEqual(
            result["changes"]["sold_units"],
            {"mean_delta": "0.0000", "percent_delta": "0.0000"},
        )

        pending = base + timedelta(days=10)
        closed = base + timedelta(days=11)
        missing = base + timedelta(days=12)
        zero = base + timedelta(days=13)
        self.load(
            days=[
                day_data(pending, units=50, sku=self.sku, final=False),
                day_data(closed, is_open=False),
                day_data(zero),
            ]
        )
        sparse = self.branch(base, missing, (zero, zero))
        self.assertEqual(sparse["period"]["working_days"], 11)
        self.assertEqual(sparse["period"]["unknown_days"], 1)
        sales = sparse["period"]["metrics"]["sold_units"]
        self.assertEqual(sales["total"], 150)
        self.assertFalse(sales["complete"])
        self.assertEqual(sales["complete_days"], 10)
        self.assertEqual(sales["mean_per_working_day"], "10.0000")
        statuses = [d["status"] for d in sparse["period"]["days"]][-3:]
        self.assertEqual(statuses, ["pending", "closed", "missing"])
        self.assertEqual(
            sparse["period"]["days"][-3]["incomplete_reasons"]["sold_units"],
            "trading_day_pending",
        )
        self.assertEqual(
            sparse["changes"]["sold_units"],
            {"mean_delta": "10.0000", "percent_delta": None},
        )
        empty = self.branch(missing, missing)["period"]["metrics"]["sold_units"]
        self.assertEqual(
            empty,
            {
                "total": None,
                "complete": False,
                "complete_days": 0,
                "mean_per_working_day": None,
            },
        )

    def test_period_uses_separate_coverage_for_units_and_money(self):
        older = self.day - timedelta(days=1)
        first = day_data(older, units=10, sku=self.sku)
        last = day_data(self.day, units=20, sku=self.sku)
        last["facts"][0]["amount_kopecks"] = None
        self.load(days=[first, last])
        result = self.branch(older, self.day, (older, older))
        metrics = result["period"]["metrics"]
        self.assertEqual(metrics["sold_units"]["complete_days"], 2)
        self.assertEqual(metrics["sold_units"]["mean_per_working_day"], "15.0000")
        self.assertEqual(metrics["revenue_kopecks"]["total"], 120000)
        self.assertEqual(metrics["revenue_kopecks"]["complete_days"], 1)
        self.assertFalse(metrics["revenue_kopecks"]["complete"])
        self.assertEqual(
            result["period"]["days"][1]["incomplete_reasons"]["revenue_kopecks"],
            "sales_incomplete",
        )
        self.assertEqual(result["changes"]["sold_units"]["percent_delta"], "50.0000")

    def test_availability_measures_real_intervals_and_unknowns(self):
        day = day_data(self.day, units=3, sku=self.sku)
        day["feeds"]["availability"] = {
            "source": "monitor",
            "complete": True,
            "tracked_skus": [self.sku],
        }
        # The first interval starts on the previous UTC date and belongs to
        # the same local trading day as the two overlapping intervals.
        for start, end in ((8, 10), (9, 11), (12, 13)):
            day["facts"].append(
                {
                    "source": "monitor",
                    "external_id": f"stock-{start}",
                    "sku": self.sku,
                    "stream": "availability",
                    "occurred_at": at(self.day, start).isoformat(),
                    "ended_at": at(self.day, end).isoformat(),
                }
            )
        self.load(days=[day])
        metrics = self.branch(self.day, self.day)["period"]["metrics"]
        self.assertEqual(metrics["popular_unavailable_seconds"]["total"], 14400)
        self.assertTrue(metrics["popular_unavailable_seconds"]["complete"])

    def test_access_validation_and_atomic_import(self):
        path = self.base + "/reconciliation"
        q = {"date_from": self.day, "date_to": self.day}
        self.assertEqual(self.reporting.get(path).status_code, 409)
        self.assertEqual(self.client.get(path).status_code, 409)
        self.assertEqual(self.client.get(BRANCH_URL, q).status_code, 403)
        self.client.force_login(self.other)
        grant_role(self.other, MANAGER)
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.get(BRANCH_URL, q).status_code, 403)
        self.assertEqual(Client().get(path).status_code, 401)
        self.assertEqual(
            self.reporting.get(BRANCH_URL, {**q, "compare_from": self.day}).status_code,
            422,
        )
        self.assertEqual(
            self.reporting.get(
                BRANCH_URL, {**q, "date_from": self.day + timedelta(days=1)}
            ).status_code,
            422,
        )
        day = day_data(self.day, units=3, sku=self.sku)
        wrong = day_data(self.day + timedelta(days=1), units=1, sku="unknown")
        with self.assertRaises(InvalidFacts):
            self.load(days=[day, wrong])
        self.assertFalse(TradingFact.objects.exists())
        self.load(days=[day])
        day["facts"][0]["quantity"] = 4
        with self.assertRaisesRegex(InvalidFacts, "same revision"):
            self.load(days=[day])
        self.assertEqual(TradingFact.objects.get().quantity, 3)

    def test_bad_transfer_link_and_explicit_unknown_acceptance(self):
        self.confirm()
        with TemporaryDirectory() as tmp:
            self.register(Path(tmp))
            closed = {
                "recorded_at": at(self.day, 12).isoformat(),
                "shipment_closed_at": None,
                "receipt_closed_at": at(self.day, 11).isoformat(),
            }
            transfer = self.transfer(
                self.sku, ("missing-quantity", "receipt", None), close=closed
            )
            with self.assertRaisesRegex(InvalidFacts, "Unknown base"):
                self.load(
                    deliveries=[{**transfer, "base_document_ref": "another-document"}]
                )
            self.load(deliveries=[transfer])
            item = next(i for i in self.report()["items"] if i["sku"] == self.sku)
            self.assertEqual(
                item["metrics"]["received_units"], {"value": None, "complete": False}
            )
            self.assertIsNone(item["metrics"]["shortfall_units"]["value"])
            zero = self.transfer(self.sku, ("missing-quantity", "receipt", 0, 2))
            self.load(deliveries=[zero])
            item = next(i for i in self.report()["items"] if i["sku"] == self.sku)
            self.assertEqual(
                item["metrics"]["received_units"], {"value": 0, "complete": True}
            )
            self.assertEqual(item["metrics"]["shortfall_units"]["value"], 20)
