from getpass import GetPassWarning, getpass
from warnings import catch_warnings, simplefilter

from django.core.management.base import CommandError


def read_password() -> str:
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
