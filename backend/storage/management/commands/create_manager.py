"""Issue a manager account from the server console."""

from getpass import GetPassWarning, getpass
from warnings import catch_warnings, simplefilter

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from backend.catalog.models import Branch
from backend.storage.models import BranchManager


def _read_password() -> str:
    try:
        with catch_warnings():
            simplefilter("error", GetPassWarning)
            password = getpass("Password: ")
            confirmation = getpass("Password (again): ")
    except (EOFError, GetPassWarning, KeyboardInterrupt) as exc:
        raise CommandError("Enter the password in an interactive terminal.") from exc
    if password != confirmation:
        raise CommandError("Passwords do not match.")
    return password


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
        user_model = get_user_model()
        user = user_model(username=user_model.normalize_username(options["username"]))
        branch_codes = set(options["branch_codes"])
        if not branch_codes:
            raise CommandError("At least one branch is required.")

        try:
            user.full_clean(exclude={"password"})
            password = _read_password()
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        user.set_password(password)

        try:
            with transaction.atomic():
                active_codes = set(
                    Branch.objects.select_for_update()
                    .filter(code__in=branch_codes, is_active=True)
                    .order_by("code")
                    .values_list("code", flat=True)
                )
                missing = sorted(branch_codes - active_codes)
                if missing:
                    codes = ", ".join(missing)
                    raise CommandError(f"Unknown or inactive branches ({codes}).")

                user.save(force_insert=True)
                BranchManager.objects.bulk_create(
                    BranchManager(user=user, branch_id=code)
                    for code in sorted(branch_codes)
                )
        except IntegrityError as exc:
            if user_model.objects.filter(username=user.username).exists():
                raise CommandError("A user with that username already exists.") from exc
            raise

        codes = ", ".join(sorted(branch_codes))
        self.stdout.write(f"Created manager {user.username} with access to {codes}.")
