import logging
from pathlib import Path
from time import sleep

from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections

from backend.adapters.onec import OneCSimulator
from backend.jobs.queue import process_next

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send confirmed orders from PostgreSQL to the sandbox 1C simulator."

    def add_arguments(self, parser):
        parser.add_argument("--database-file", type=Path, required=True)
        parser.add_argument(
            "--once", action="store_true", help="Drain the current queue and exit."
        )

    def handle(self, *args, **options):
        simulator = OneCSimulator(options["database_file"])
        while True:
            close_old_connections()
            try:
                processed = process_next(simulator, resend_if_missing=True)
            except OperationalError:
                if options["once"]:
                    raise
                logger.warning("Transfer queue database unavailable")
                sleep(2)
                continue
            if not processed:
                if options["once"]:
                    return
                sleep(1)
