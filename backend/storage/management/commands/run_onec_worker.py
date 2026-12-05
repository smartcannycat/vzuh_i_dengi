import logging
import signal
import threading
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import DatabaseError, InterfaceError, close_old_connections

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
        stop_event = threading.Event()
        if (
            not options["once"]
            and threading.current_thread() is threading.main_thread()
        ):

            def _request_stop(signum, _frame):
                logger.info("Received signal %s; stopping 1C transfer worker", signum)
                stop_event.set()

            signal.signal(signal.SIGTERM, _request_stop)
            signal.signal(signal.SIGINT, _request_stop)

        while not stop_event.is_set():
            close_old_connections()
            try:
                processed = process_next(simulator, resend_if_missing=True)
            except (DatabaseError, InterfaceError):
                if options["once"]:
                    raise
                logger.warning("Transfer queue database unavailable")
                stop_event.wait(2)
                continue
            if not processed:
                if options["once"]:
                    return
                stop_event.wait(1)
