import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, connection, connections
from django.test import Client, TransactionTestCase

from backend.access import MANAGER, grant_role
from backend.adapters.onec import OneCSimulator
from backend.jobs.queue import LEASE, RETRY_DELAY, process_next
from backend.service.confirmation import OrderRejection, confirm_order, replace_draft
from backend.storage.models import (
    BranchManager,
    DeliveryAttempt,
    DeliveryRouting,
    Order,
    TransferJob,
)
from backend.storage.snapshots import route_snapshot
from backend.tests.onec_example import example_order


class ConfirmationTests(TransactionTestCase):
    def setUp(self):
        plan, self.quantities, self.routes = example_order()
        self.now = datetime.fromisoformat("2027-01-31T12:00:00+10:00")
        self.clock = self.enterContext(
            patch("django.utils.timezone.now", return_value=self.now)
        )
        self.manager = get_user_model().objects.create_user(username="branch-manager")
        grant_role(self.manager, MANAGER)
        BranchManager.objects.create(user=self.manager, branch_id=plan.branch_id)
        self.routing = DeliveryRouting.objects.create(
            branch_id=plan.branch_id,
            delivery_date=plan.delivery_date,
            routes=[route_snapshot(route) for route in self.routes.values()],
            submission_windows={
                workshop: {
                    "opens_at": "2027-01-31T09:00:00+10:00",
                    "closes_at": f"2027-01-31T{hour:02d}:00:00+10:00",
                }
                for workshop, hour in (
                    ("FACTORY", 13),
                    ("TO_GO", 14),
                    ("DEMO-THIRD", 15),
                )
            },
        )
        self.order = Order.objects.create(
            id=plan.order_id,
            branch_id=plan.branch_id,
            order_date=plan.order_date,
            delivery_date=plan.delivery_date,
            timezone=plan.timezone,
            version=plan.version,
            calculation_id="DEMO-ASSESSMENT-001",
            assessment_version=plan.version,
            quantities=self.quantities,
            reviewed_routes={
                sku: route_snapshot(route) for sku, route in self.routes.items()
            },
            popular_risk_cases={"SKU_054": 2, "SKU_057": 3, "SKU_043": None},
        )
        self.url = f"/api/v1/orders/{self.order.pk}"
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.token = self.client.cookies["csrftoken"].value
        self.addCleanup(self.client.logout)
        directory = self.enterContext(TemporaryDirectory())
        self.sqlite_file = Path(directory) / "onec.sqlite"
        self.simulator = OneCSimulator(self.sqlite_file)

    def post(self, **fields):
        return self.client.post(
            self.url + "/confirm",
            json.dumps(fields),
            content_type="application/json",
            headers={"X-CSRFToken": self.token},
        )

    def accepted(self, version=1):
        response = self.post(
            version=version,
            reason="  Запас для акции  ",
            unknown_risk_reason="  Новый период работы  ",
        )
        self.assertEqual(response.status_code, 202, response.content)
        return response.json()

    def draft_change(self, *, version=1, **quantities):
        return replace_draft(
            self.order.pk,
            self.manager,
            version=version,
            calculation_id=self.order.calculation_id,
            quantities={**self.quantities, **quantities},
            reviewed_routes=self.routes,
            popular_risk_cases={"SKU_054": 2, "SKU_057": 3, "SKU_043": None},
        )

    def assert_draft(self):
        self.order.refresh_from_db()
        self.assertIsNone(self.order.confirmed_at)
        self.assertEqual(TransferJob.objects.count(), 0)

    def test_confirm_revised_draft_and_dispatch_frozen_payload(self):
        draft = self.draft_change(SKU_057=12, SKU_001=0)
        self.assertEqual(self.post(version=1).status_code, 409)
        accepted = self.accepted(version=draft.version)
        self.assertEqual(accepted["delivery_date"], "2027-02-01")
        self.assertEqual(accepted["quantities"]["SKU_057"], 12)
        self.assertEqual(accepted["quantities"]["SKU_001"], 0)
        self.assertEqual(
            {s["workshop_id"] for s in accepted["submissions"]}, {"FACTORY", "TO_GO"}
        )
        self.assertTrue(all(s["status"] == "queued" for s in accepted["submissions"]))

        with self.assertRaisesRegex(OrderRejection, "order_confirmed"):
            self.draft_change(version=draft.version, SKU_057=14)
        self.routing.routes = []
        self.routing.save(update_fields=["routes"])
        call_command("run_onec_worker", database_file=self.sqlite_file, once=True)
        self.clock.return_value = datetime.fromisoformat("2027-01-31T18:00:00+10:00")
        repeated = self.post(version=draft.version)
        self.assertEqual(repeated.status_code, 200, repeated.content)
        self.assertEqual(repeated.json(), self.client.get(self.url).json())
        self.assertEqual(
            [sub["submission_id"] for sub in repeated.json()["submissions"]],
            [sub["submission_id"] for sub in accepted["submissions"]],
        )
        self.assertTrue(
            all(s["status"] == "registered" for s in repeated.json()["submissions"])
        )
        self.assertEqual(DeliveryAttempt.objects.count(), 2)
        for job in TransferJob.objects.all():
            document = self.simulator.find(str(job.pk))
            self.assertEqual(document.payload, job.payload)
            self.assertEqual(job.document_ref, document.document_ref)
            self.assertEqual(job.document_number, document.document_number)
        self.order.refresh_from_db()
        self.assertEqual(self.order.confirmed_by, self.manager)
        self.assertEqual(self.order.reason, "Запас для акции")
        self.assertEqual(self.order.unknown_risk_reason, "Новый период работы")
        self.assertIsNone(self.order.popular_risk_cases["SKU_043"])

    def test_permissions_and_csrf_also_apply_to_repeat(self):
        self.assertEqual(Client().get(self.url).status_code, 401)
        self.assertEqual(
            self.client.post(
                self.url + "/confirm", {"version": 1}, content_type="application/json"
            ).status_code,
            403,
        )
        other = get_user_model().objects.create_user(username="other-manager")
        grant_role(other, MANAGER)
        BranchManager.objects.create(user=other, branch_id="OTHER")
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post(version=1).status_code, 403)
        self.assert_draft()
        self.client.force_login(self.manager)
        self.accepted()
        self.client.force_login(other)
        self.assertEqual(self.post(version=1).status_code, 403)
        self.assertEqual(TransferJob.objects.count(), 3)

    def test_risk_reasons_are_separate_and_version_is_strict(self):
        for version in (True, 1.0, "1"):
            self.assertEqual(self.post(version=version).status_code, 422)
        response = self.post(
            version=1, reason=" ", unknown_risk_reason="Неизвестный риск"
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "risk_reason_required")
        self.assertEqual(response.json()["skus"], ["SKU_057"])
        response = self.post(version=1, reason="Запас", unknown_risk_reason="   ")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "unknown_risk_reason_required")
        self.assertEqual(response.json()["skus"], ["SKU_043"])
        self.assert_draft()
        self.order.popular_risk_cases = {"SKU_054": 2}
        self.order.save(update_fields=["popular_risk_cases"])
        self.assertEqual(self.post(version=1).status_code, 202)

    def test_obsolete_assessment_and_changed_routes_block_confirmation(self):
        self.order.assessment_version = 0
        self.order.save(update_fields=["assessment_version"])
        self.assertEqual(self.post(version=1).json()["code"], "stale_assessment")
        self.order.assessment_version = 1
        self.order.save(update_fields=["assessment_version"])
        changed = replace(self.routes["SKU_057"], route_version="demo-v2")
        self.routing.routes = [
            route_snapshot(changed if route.sku == changed.sku else route)
            for route in self.routes.values()
        ]
        self.routing.save(update_fields=["routes"])
        response = self.post(
            version=1, reason="Запас", unknown_risk_reason="Новый день"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "route_changed")
        self.assertEqual(response.json()["skus"], [changed.sku])
        self.assert_draft()

    def test_only_selected_workshop_cutoffs_apply(self):
        self.clock.return_value = datetime.fromisoformat("2027-01-31T08:59:59+10:00")
        response = self.post(
            version=1, reason="Запас", unknown_risk_reason="Новый день"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "window_closed")
        self.assert_draft()
        self.clock.return_value = datetime.fromisoformat("2027-01-31T13:00:00+10:00")
        response = self.post(
            version=1, reason="Запас", unknown_risk_reason="Новый день"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "window_closed")
        self.assertEqual(response.json()["workshop_id"], "FACTORY")
        self.assert_draft()
        draft = self.draft_change(SKU_043=0)
        self.accepted(version=draft.version)

    def test_database_failure_after_first_insert_rolls_back_order_and_queue(self):
        def fail_after_one(rows):
            rows[0].save(force_insert=True)
            self.assertEqual(TransferJob.objects.count(), 1)
            raise IntegrityError("injected failure")

        with (
            patch.object(
                TransferJob.objects, "bulk_create", side_effect=fail_after_one
            ),
            self.assertRaises(IntegrityError),
        ):
            self.accepted()
        self.assert_draft()
        self.accepted()

    def test_parallel_confirmations_create_only_one_batch(self):
        barrier = Barrier(2)

        def confirm_in_thread():
            try:
                barrier.wait(timeout=5)
                return confirm_order(
                    self.order.pk,
                    self.manager,
                    version=1,
                    reason="Запас",
                    unknown_risk_reason="Новый день",
                )[1]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(confirm_in_thread) for _ in range(2)]
            self.assertEqual(
                sorted(call.result(timeout=10) for call in calls), [False, True]
            )
        self.assertEqual(TransferJob.objects.count(), 3)

    def test_confirm_and_edit_cannot_both_win_the_same_version(self):
        barrier = Barrier(2)

        def run_in_thread(operation):
            try:
                barrier.wait(timeout=5)
                operation()
            except OrderRejection as exc:
                return exc.code
            finally:
                connections.close_all()
            return "ok"

        def confirm():
            return confirm_order(
                self.order.pk,
                self.manager,
                version=1,
                reason="Запас",
                unknown_risk_reason="Новый день",
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            confirmation = pool.submit(run_in_thread, confirm)
            edit = pool.submit(run_in_thread, lambda: self.draft_change(SKU_057=12))
            result = confirmation.result(timeout=10), edit.result(timeout=10)
        self.order.refresh_from_db()
        if result == ("ok", "order_confirmed"):
            self.assertEqual(self.order.version, 1)
            self.assertEqual(
                self.order.quantities["SKU_057"], self.quantities["SKU_057"]
            )
            self.assertEqual(TransferJob.objects.count(), 3)
        else:
            self.assertEqual(result, ("stale_version", "ok"))
            self.assertEqual(self.order.version, 2)
            self.assertEqual(self.order.quantities["SKU_057"], 12)
            self.assert_draft()

    def test_one_outage_does_not_block_other_workshops_and_recovers_by_lookup(self):
        self.accepted()
        key = str(TransferJob.objects.get(workshop_id="FACTORY").pk)
        adapter = Mock(wraps=self.simulator)

        def drop_reply(submission):
            self.assertFalse(connection.in_atomic_block)
            document = self.simulator.create(submission)
            if submission.external_key == key:
                raise TimeoutError
            return document

        def lookup(external_key):
            if external_key == key:
                raise ConnectionError
            return self.simulator.find(external_key)

        adapter.create.side_effect = drop_reply
        adapter.find.side_effect = lookup
        for _ in range(3):
            self.assertTrue(process_next(adapter, resend_if_missing=True))
        self.assertFalse(process_next(adapter, resend_if_missing=True))
        self.assertEqual(TransferJob.objects.filter(status="registered").count(), 2)
        self.assertEqual(TransferJob.objects.get(pk=key).status, "unknown")
        self.clock.return_value = self.now + RETRY_DELAY
        adapter.find.side_effect = None
        self.assertTrue(process_next(adapter, resend_if_missing=True))
        adapter.find.assert_called_with(key)
        self.assertEqual(adapter.create.call_count, 3)
        self.assertEqual(TransferJob.objects.get(pk=key).status, "registered")
        self.assertEqual(
            TransferJob.objects.get(pk=key).document_ref,
            self.simulator.find(key).document_ref,
        )

    def test_worker_may_recreate_only_after_successful_lookup_and_with_idempotence(
        self,
    ):
        self.accepted()
        job = TransferJob.objects.order_by("next_attempt_at", "pk").first()
        key = str(job.pk)
        unavailable = Mock(wraps=self.simulator)
        unavailable.create.side_effect = ConnectionError
        self.assertTrue(process_next(unavailable))
        self.assertIsNone(self.simulator.find(key))
        job.refresh_from_db()
        self.assertEqual(job.status, "unknown")
        # Dispatch the other jobs before making the uncertain job eligible again.
        self.assertTrue(process_next(self.simulator))
        self.assertTrue(process_next(self.simulator))
        self.clock.return_value = self.now + RETRY_DELAY
        self.assertTrue(process_next(unavailable))
        unavailable.create.assert_called_once()
        self.clock.return_value += RETRY_DELAY
        self.assertTrue(process_next(self.simulator, resend_if_missing=True))
        job.refresh_from_db()
        self.assertEqual(job.status, "registered")
        self.assertEqual(job.document_ref, self.simulator.find(key).document_ref)

    def test_worker_lease_prevents_parallel_send_and_late_result_cannot_overwrite(self):
        draft = self.draft_change(SKU_001=0, SKU_057=0, SKU_054=0)
        self.accepted(version=draft.version)
        started = Event()
        resumed = Event()
        adapter = Mock(wraps=self.simulator)

        def create_then_wait(submission):
            self.simulator.create(submission)
            started.set()
            if not resumed.wait(timeout=10):
                raise AssertionError("worker did not resume")
            raise TimeoutError

        adapter.create.side_effect = create_then_wait
        adapter.find.side_effect = ConnectionError

        def old_worker():
            try:
                return process_next(adapter, resend_if_missing=True)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            old_attempt = pool.submit(old_worker)
            try:
                self.assertTrue(started.wait(timeout=5))
                self.assertFalse(process_next(self.simulator, resend_if_missing=True))
                self.clock.return_value = self.now + LEASE
                self.assertTrue(process_next(self.simulator, resend_if_missing=True))
            finally:
                resumed.set()
            self.assertTrue(old_attempt.result(timeout=10))
        job = TransferJob.objects.get()
        self.assertEqual(job.status, "registered")
        self.assertEqual(
            list(
                job.attempts.order_by("started_at").values_list("status", "error_code")
            ),
            [("unknown", "lease_expired"), ("registered", None)],
        )
        adapter.create.assert_called_once()
