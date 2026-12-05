"""Bootstrap an application administrator from the server console."""

from django.core.management.base import BaseCommand, CommandError

from backend.service.accounts import AccountError, create_administrator
from backend.storage.management.password import read_password


class Command(BaseCommand):
    help = "Create an application administrator with permission to manage accounts."

    def add_arguments(self, parser) -> None:
        parser.add_argument("username")

    def handle(self, *args, **options) -> None:
        try:
            user = create_administrator(options["username"], read_password())
        except AccountError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Created administrator {user.username}.")
