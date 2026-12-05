"""Load normalized test transactions and acceptance facts from JSON."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from pydantic import ValidationError

from backend.reporting.imports import FactBatch, InvalidFacts, import_facts


class Command(BaseCommand):
    help = "Import a versioned batch of normalized reconciliation facts"

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)

    def handle(self, *args, **options):
        try:
            batch = FactBatch.model_validate_json(options["file"].read_bytes())
            import_facts(batch)
        except ValidationError as exc:
            raise CommandError(str(exc.errors(include_input=False))) from exc
        except (InvalidFacts, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Loaded reconciliation facts for {batch.branch_id}")
