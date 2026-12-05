"""Management command for idempotent import of the 77-SKU pilot catalog."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from backend.catalog.importer import (
    DEFAULT_EFFECTIVE_FROM,
    DEFAULT_PILOT_CATALOG_PATH,
    import_pilot_catalog,
)
from backend.planning.models import Branch


class Command(BaseCommand):
    help = "Idempotently import the 77 pilot dishes, workshops, and dated 1C routes."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--csv",
            dest="csv_path",
            default=str(DEFAULT_PILOT_CATALOG_PATH),
            help="Path to sku_catalog_v1.csv.",
        )
        parser.add_argument(
            "--branch",
            dest="branch_code",
            default="tukhachevskogo-31",
            help="Target branch code (created if missing).",
        )
        parser.add_argument(
            "--branch-name",
            dest="branch_name",
            default="Тухачевского, 31",
            help="Branch display name used if the branch is created.",
        )
        parser.add_argument(
            "--effective-from",
            dest="effective_from",
            default=DEFAULT_EFFECTIVE_FROM.isoformat(),
            help="Route start date in YYYY-MM-DD format.",
        )

    def handle(self, *args, **options) -> None:
        csv_path = Path(options["csv_path"])
        if not csv_path.is_file():
            raise CommandError(f"Catalog CSV not found: {csv_path}")

        try:
            effective_from = date.fromisoformat(options["effective_from"])
        except ValueError as exc:
            raise CommandError(
                f"Invalid --effective-from date: {options['effective_from']}"
            ) from exc

        branch, _ = Branch.objects.get_or_create(
            code=options["branch_code"],
            defaults={
                "name": options["branch_name"],
                "timezone": "Asia/Vladivostok",
            },
        )
        result = import_pilot_catalog(
            branch,
            csv_path=csv_path,
            effective_from=effective_from,
        )
        self.stdout.write(
            f"Imported {result.total_dishes} dishes "
            f"({result.created_dishes} created, {result.updated_dishes} updated, "
            f"{result.estimated_cost_count} estimated cost, "
            f"{result.non_discountable_count} non-discountable); "
            f"routes: {result.routes_created} created, {result.routes_updated} updated."
        )
