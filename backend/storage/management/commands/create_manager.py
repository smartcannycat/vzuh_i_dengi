"""Issue a manager account from the server console."""

from django.core.management.base import BaseCommand, CommandError

from backend.service.accounts import AccountError, create_manager
from backend.storage.management.password import read_password


class Command(BaseCommand):
    help = "Create a manager account and grant access to existing active branches."

    def add_arguments(self, parser) -> None:
        parser.add_argument("username")
        parser.add_argument(
            "--branch",
            dest="branch_codes",
            action="append",
            required=True,
            help="Active branch code. Repeat for each assigned branch.",
        )

    def handle(self, *args, **options) -> None:
        branch_codes = options["branch_codes"]
        try:
            user = create_manager(options["username"], read_password(), branch_codes)
        except AccountError as exc:
            raise CommandError(str(exc)) from exc

        codes = ", ".join(sorted(set(branch_codes)))
        self.stdout.write(f"Created manager {user.username} with access to {codes}.")
