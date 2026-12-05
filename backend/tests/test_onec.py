import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import Mock

from backend.adapters.onec import OneCSimulator
from backend.jobs.onec import reconcile, send_once
from backend.service.submissions import prepare_submissions
from backend.tests.onec_example import LostReplySimulator, example_order


class OneCTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "demo.sqlite"
        self.adapter = OneCSimulator(self.path)
        plan, quantities, routes = example_order()
        self.submissions = {
            sub.workshop_id: sub
            for sub in prepare_submissions(
                plan, quantities, reviewed=routes, current=routes.values()
            )
        }
        self.factory = self.submissions["FACTORY"]

    def document_count(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT count(*) FROM demo_transfers").fetchone()[0]

    def test_three_documents_with_a_lost_reply_and_a_restart(self):
        adapter = Mock(wraps=LostReplySimulator(self.path))
        results = {
            workshop: send_once(sub, adapter)
            for workshop, sub in self.submissions.items()
        }
        adapter.find.assert_called_once_with(self.factory.external_key)
        self.assertEqual(adapter.create.call_count, 3)
        self.assertEqual({r.status for r in results.values()}, {"registered"})
        restarted = OneCSimulator(self.path)
        for workshop, sub in self.submissions.items():
            self.assertEqual(reconcile(sub, restarted), results[workshop])
        self.assertEqual(self.document_count(), 3)
        payload = restarted.find(self.factory.external_key).payload
        self.assertEqual(payload["document_type"], "Заказ на перемещение")
        self.assertEqual(payload["order_date"], "2027-01-31")
        self.assertEqual(payload["delivery_date"], "2027-02-01")
        self.assertEqual(payload["delivery_time"], "10:00")
        self.assertEqual(payload["timezone"], "Asia/Vladivostok")
        self.assertEqual(payload["sender_warehouse_ref"], "DEMO-WH-FACTORY")
        self.assertEqual(payload["recipient_warehouse_ref"], "DEMO-WH-031")
        self.assertEqual(
            payload["lines"],
            [
                {
                    "sku": "SKU_043",
                    "item_ref": "DEMO-ITEM-SKU_043",
                    "quantity": 8,
                    "unit_ref": "DEMO-UNIT-PCS",
                    "route_version": "demo-v1",
                }
            ],
        )

    def test_lookup_outage_is_isolated_and_recovery_does_not_resend(self):
        adapter = Mock(wraps=LostReplySimulator(self.path))
        adapter.find.side_effect = ConnectionError
        results = {w: send_once(sub, adapter) for w, sub in self.submissions.items()}
        self.assertEqual(results["FACTORY"].status, "unknown")
        self.assertEqual(results["FACTORY"].error_code, "lookup_unavailable")
        self.assertEqual(results["TO_GO"].status, "registered")
        self.assertEqual(results["DEMO-THIRD"].status, "registered")
        adapter.find.side_effect = None
        self.assertEqual(reconcile(self.factory, adapter).status, "registered")
        self.assertEqual(adapter.create.call_count, 3)
        self.assertEqual(self.document_count(), 3)

    def test_lookup_without_a_match_never_retries_create(self):
        adapter = Mock(wraps=self.adapter)
        adapter.create.side_effect = TimeoutError
        result = send_once(self.factory, adapter)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(reconcile(self.factory, adapter), result)
        adapter.create.assert_called_once_with(self.factory)
        self.assertEqual(self.document_count(), 0)

    def test_replay_is_idempotent_and_conflicting_content_is_rejected(self):
        sub = self.factory
        first = send_once(sub, self.adapter)
        self.assertEqual(send_once(sub, self.adapter), first)
        changed = replace(sub, lines=(replace(sub.lines[0], quantity=99),))
        self.assertEqual(sub.external_key, changed.external_key)
        for operation in (send_once, reconcile):
            result = operation(changed, self.adapter)
            self.assertEqual(
                (result.status, result.error_code), ("failed", "key_conflict")
            )
        self.assertEqual(self.adapter.find(sub.external_key).payload, sub.payload())
        self.assertEqual(self.document_count(), 1)

    def test_concurrent_creates_return_the_same_document(self):
        barrier = Barrier(2)

        def create():
            barrier.wait(timeout=5)
            return self.adapter.create(self.factory)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(create)
            second = pool.submit(create)
            self.assertEqual(first.result(), second.result())
        self.assertEqual(self.document_count(), 1)

    def test_incomplete_receipt_cannot_register_a_submission(self):
        doc = self.adapter.create(self.factory)
        adapter = Mock(wraps=self.adapter)
        adapter.find.return_value = replace(doc, document_ref="  ")
        result = reconcile(self.factory, adapter)
        self.assertEqual(
            (result.status, result.error_code), ("unknown", "incomplete_reply")
        )
        self.assertIsNone(result.document_ref)
