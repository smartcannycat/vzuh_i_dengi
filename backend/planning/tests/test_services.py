"""PostgreSQL integration tests for daily plan persistence and concurrency."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from backend.catalog.models import Branch
from backend.orders import evaluate_orders
from backend.planning.models import DailyPlan
from backend.planning.services import ensure_daily_plan, prepare_daily_plans
from backend.tests.example import example_request, shared_order_fixture


class DailyPlanServiceTests(TestCase):
    def setUp(self) -> None:
        self.branch = Branch.objects.create(
            code="tukhachevskogo-31",
            name="Тухачевского, 31",
            timezone="Asia/Vladivostok",
        )

    def test_branch_model_rejects_invalid_timezone(self) -> None:
        invalid_branch = Branch(
            code="invalid-tz",
            name="Invalid timezone branch",
            timezone="Mars/Olympus",
        )
        with self.assertRaises(ValidationError):
            invalid_branch.full_clean()

    def test_ensure_daily_plan_is_idempotent_across_repeat_runs(self) -> None:
        first_cutoff = datetime(2026, 1, 31, 1, 0, tzinfo=UTC)
        second_cutoff = datetime(2026, 1, 31, 9, 30, tzinfo=UTC)

        first = ensure_daily_plan(self.branch, as_of=first_cutoff)
        second = ensure_daily_plan(self.branch, as_of=second_cutoff)

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.plan.id, second.plan.id)
        self.assertEqual(second.plan.order_date, date(2026, 1, 31))
        self.assertEqual(second.plan.delivery_date, date(2026, 2, 1))
        self.assertEqual(second.plan.as_of, first_cutoff)
        self.assertEqual(second.plan.version, 1)
        self.assertEqual(second.plan.status, DailyPlan.Status.DRAFT)
        self.assertEqual(DailyPlan.objects.count(), 1)

    def test_ensure_daily_plan_does_not_overwrite_confirmed_or_edited_plan(
        self,
    ) -> None:
        cutoff = datetime(2026, 1, 31, 1, 0, tzinfo=UTC)
        created = ensure_daily_plan(self.branch, as_of=cutoff)
        created.plan.version = 3
        created.plan.status = DailyPlan.Status.CONFIRMED
        created.plan.save(update_fields=["version", "status"])

        later_cutoff = datetime(2026, 1, 31, 11, 0, tzinfo=UTC)
        repeat = ensure_daily_plan(self.branch, as_of=later_cutoff)

        self.assertFalse(repeat.created)
        self.assertEqual(repeat.plan.id, created.plan.id)
        self.assertEqual(repeat.plan.version, 3)
        self.assertEqual(repeat.plan.status, DailyPlan.Status.CONFIRMED)
        self.assertEqual(repeat.plan.as_of, cutoff)

    def test_concurrent_integrity_error_resolves_to_existing_plan(self) -> None:
        cutoff = datetime(2026, 1, 31, 1, 0, tzinfo=UTC)
        existing = ensure_daily_plan(self.branch, as_of=cutoff).plan

        with patch.object(
            DailyPlan.objects,
            "get_or_create",
            side_effect=IntegrityError("duplicate key value violates constraint"),
        ):
            raced = ensure_daily_plan(self.branch, as_of=cutoff)

        self.assertFalse(raced.created)
        self.assertEqual(raced.plan.id, existing.id)
        self.assertEqual(DailyPlan.objects.count(), 1)

    def test_database_constraints_reject_duplicates_and_non_future_delivery(
        self,
    ) -> None:
        cutoff = datetime(2026, 1, 31, 1, 0, tzinfo=UTC)
        ensure_daily_plan(self.branch, as_of=cutoff)

        with self.assertRaises(IntegrityError), transaction.atomic():
            DailyPlan.objects.create(
                branch=self.branch,
                order_date=date(2026, 1, 31),
                delivery_date=date(2026, 2, 1),
                as_of=cutoff,
            )

        for bad_delivery in (date(2026, 2, 2), date(2026, 2, 1)):
            with self.assertRaises(IntegrityError), transaction.atomic():
                DailyPlan.objects.create(
                    branch=self.branch,
                    order_date=date(2026, 2, 2),
                    delivery_date=bad_delivery,
                    as_of=cutoff,
                )

    def test_prepare_daily_plans_respects_timezone_active_flag_and_branch_filter(
        self,
    ) -> None:
        moscow = Branch.objects.create(
            code="moscow-demo",
            name="Москва (тест)",
            timezone="Europe/Moscow",
        )
        Branch.objects.create(
            code="closed-branch",
            name="Неактивный филиал",
            timezone="Asia/Vladivostok",
            is_active=False,
        )

        # 16:00 UTC = 02:00 next day in Vladivostok, 19:00 same day in Moscow
        cutoff = datetime(2026, 1, 31, 16, 0, tzinfo=UTC)
        results = prepare_daily_plans(as_of=cutoff)

        by_code = {item.plan.branch.code: item.plan for item in results}
        self.assertEqual(set(by_code.keys()), {"moscow-demo", "tukhachevskogo-31"})
        self.assertEqual(by_code[self.branch.code].order_date, date(2026, 2, 1))
        self.assertEqual(by_code[self.branch.code].delivery_date, date(2026, 2, 2))
        self.assertEqual(by_code[moscow.code].order_date, date(2026, 1, 31))
        self.assertEqual(by_code[moscow.code].delivery_date, date(2026, 2, 1))

        self.assertEqual(
            prepare_daily_plans(as_of=cutoff, branch_code="nonexistent-branch"), []
        )

    def test_shared_example_date_aligns_with_order_evaluation(self) -> None:
        fixture = shared_order_fixture()
        demo_branch = Branch.objects.create(
            code=str(fixture["branch_id"]),
            name=str(fixture["branch_name"]),
            timezone=str(fixture["timezone"]),
        )
        result = ensure_daily_plan(
            demo_branch,
            as_of=datetime.fromisoformat(str(fixture["as_of"])),
        )
        evaluation = evaluate_orders(example_request())

        self.assertEqual(result.plan.order_date.isoformat(), fixture["order_date"])
        self.assertEqual(
            result.plan.delivery_date.isoformat(), fixture["delivery_date"]
        )
        self.assertEqual(evaluation["branch_id"], demo_branch.code)
        self.assertEqual(
            evaluation["delivery_date"], result.plan.delivery_date.isoformat()
        )
        self.assertEqual(evaluation["timezone"], demo_branch.timezone)
        self.assertEqual(evaluation["recommended_id"], fixture["recommended_id"])
