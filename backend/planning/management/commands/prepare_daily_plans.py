"""Management command to trigger idempotent daily plan preparation."""

from __future__ import annotations

from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from backend.planning.services import prepare_daily_plans


class Command(BaseCommand):
    help = "Create T+1 daily plans for all active branches (idempotent)."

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
            results = prepare_daily_plans(as_of=as_of, branch_code=options["branch"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        created = sum(1 for item in results if item.created)
        self.stdout.write(
            f"Prepared {len(results)} branch plan(s): {created} created, "
            f"{len(results) - created} existing."
        )
