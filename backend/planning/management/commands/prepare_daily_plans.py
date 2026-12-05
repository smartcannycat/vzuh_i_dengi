"""Management command to trigger idempotent daily plan preparation."""

from __future__ import annotations

from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from backend.jobs.daily_plans import prepare_daily_drafts


class Command(BaseCommand):
    help = "Prepare T+1 calculations and publish manager drafts for active branches."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--as-of",
            dest="as_of",
            default=None,
            help="Timezone-aware ISO-8601 timestamp (defaults to current UTC time).",
        )
        parser.add_argument(
            "--branch",
            dest="branch",
            default=None,
            help="Optional branch code to restrict plan preparation.",
        )

    def handle(self, *args, **options) -> None:
        as_of_raw = options["as_of"]
        as_of = None
        if as_of_raw is not None:
            try:
                as_of = datetime.fromisoformat(as_of_raw)
            except ValueError as exc:
                raise CommandError(f"Invalid --as-of timestamp: {as_of_raw}") from exc

        try:
            drafts = prepare_daily_drafts(as_of=as_of, branch_code=options["branch"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        results = [draft.calculation_result for draft in drafts]
        created = sum(item.daily_plan.created for item in results)
        self.stdout.write(
            f"Prepared {len(results)} branch plan(s): {created} created, "
            f"{len(results) - created} existing."
        )

        for draft in drafts:
            item = draft.calculation_result
            branch = item.daily_plan.plan.branch.code
            if item.calculation is not None:
                self.stdout.write(f"{branch} calculation_id={item.calculation.pk}")
            if draft.order is not None:
                self.stdout.write(f"{branch} order_id={draft.order.pk}")
            elif draft.issue is not None:
                self.stderr.write(f"{branch}: {draft.issue}")
