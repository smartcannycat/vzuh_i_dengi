"""Provision accounts and replace manager branch assignments atomically."""

from collections.abc import Collection

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import QuerySet

from backend.access import ADMINISTRATOR, MANAGER, Role, grant_role
from backend.catalog.models import Branch
from backend.storage.models import BranchManager


class AccountError(ValueError):
    pass


class UsernameTaken(AccountError):
    pass


class ManagerNotFound(AccountError):
    pass


def manager_accounts() -> QuerySet[AbstractUser]:
    return (
        get_user_model()
        .objects.filter(groups__name=MANAGER)
        .exclude(groups__name=ADMINISTRATOR)
        .order_by("username")
    )


def _lock_active_branches(branch_ids: Collection[str]) -> list[str]:
    active = list(
        Branch.objects.select_for_update()
        .filter(code__in=branch_ids, is_active=True)
        .order_by("code")
        .values_list("code", flat=True)
    )
    missing = sorted(set(branch_ids).difference(active))
    if missing:
        raise AccountError(f"Unknown or inactive branches ({', '.join(missing)}).")
    return active


def _save_assignments(user: AbstractUser, branch_ids: Collection[str]) -> None:
    BranchManager.objects.bulk_create(
        BranchManager(user=user, branch_id=code) for code in branch_ids
    )


def _create_account(
    username: str, password: str, role: Role, branch_ids: Collection[str] = ()
) -> AbstractUser:
    users = get_user_model()
    user = users(username=users.normalize_username(username))
    try:
        user.full_clean(exclude={"password"}, validate_unique=False)
        validate_password(password, user)
    except ValidationError as exc:
        raise AccountError(" ".join(exc.messages)) from exc
    user.set_password(password)

    try:
        with transaction.atomic():
            active = _lock_active_branches(branch_ids)
            user.save(force_insert=True)
            grant_role(user, role)
            _save_assignments(user, active)
    except IntegrityError as exc:
        if users.objects.filter(username=user.username).exists():
            raise UsernameTaken("A user with that username already exists.") from exc
        raise
    return user


def create_manager(
    username: str, password: str, branch_ids: Collection[str]
) -> AbstractUser:
    if not branch_ids:
        raise AccountError("At least one branch is required.")
    return _create_account(username, password, MANAGER, branch_ids)


def create_administrator(username: str, password: str) -> AbstractUser:
    return _create_account(username, password, ADMINISTRATOR)


@transaction.atomic
def assign_manager_branches(
    manager_id: int, branch_ids: Collection[str]
) -> AbstractUser:
    manager = (
        manager_accounts().select_for_update(of=("self",)).filter(pk=manager_id).first()
    )
    if manager is None:
        raise ManagerNotFound("Manager not found.")
    active = _lock_active_branches(branch_ids)
    manager.branchmanager_set.exclude(branch_id__in=active).delete()
    current = set(manager.branchmanager_set.values_list("branch_id", flat=True))
    _save_assignments(manager, [code for code in active if code not in current])
    return manager
