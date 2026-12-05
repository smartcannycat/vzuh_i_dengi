"""Integration tests for Celery tasks and management commands."""

from __future__ import annotations

from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from backend.catalog.models import Branch
from backend.planning.tasks import prepare_daily_plans_for_all_branches


class DailyPlanTaskAndCommandTests(TestCase):
    def setUp(self) -> None:
        self.branch = Branch.objects.create(
            code="tukhachevskogo-31",
            name="Тухачевского, 31",
            timezone="Asia/Vladivostok",
        )

    def test_celery_task_is_idempotent(self) -> None:
        as_of_iso = "2026-01-31T10:00:00+10:00"
        first_summary = prepare_daily_plans_for_all_branches(as_of_iso=as_of_iso)
        second_summary = prepare_daily_plans_for_all_branches(as_of_iso=as_of_iso)

        base = {
            "processed": 1,
            "calculated": 0,
            "drafts_ready": 0,
            "unpublished": {},
            "unavailable": {self.branch.code: "missing_order_profile"},
        }
        self.assertEqual(first_summary, {**base, "created": 1, "existing": 0})
        self.assertEqual(second_summary, {**base, "created": 0, "existing": 1})

    def test_celery_task_rejects_naive_timestamp(self) -> None:
        with self.assertRaises(ValueError):
            prepare_daily_plans_for_all_branches(as_of_iso="2026-01-31T10:00:00")

    def test_management_command_creates_and_skips_existing_plans(self) -> None:
        as_of_iso = "2026-01-31T10:00:00+10:00"

        first_out = StringIO()
        call_command(
            "prepare_daily_plans",
            as_of=as_of_iso,
            branch=self.branch.code,
            stdout=first_out,
            stderr=StringIO(),
        )
        self.assertIn("1 created, 0 existing", first_out.getvalue())

        second_out = StringIO()
        call_command(
            "prepare_daily_plans",
            as_of=as_of_iso,
            branch=self.branch.code,
            stdout=second_out,
            stderr=StringIO(),
        )
        self.assertIn("0 created, 1 existing", second_out.getvalue())

    def test_management_command_rejects_invalid_and_naive_as_of(self) -> None:
        with self.assertRaises(CommandError):
            call_command("prepare_daily_plans", as_of="not-a-timestamp")
        with self.assertRaises(CommandError):
            call_command("prepare_daily_plans", as_of="2026-01-31T10:00:00")
