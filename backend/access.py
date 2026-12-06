"""Account roles and branch authorization."""

from typing import Literal

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import Group

from backend.catalog.models import Branch
from backend.storage.models import BranchManager

Role = Literal["administrator", "manager"]
ADMINISTRATOR = "administrator"
MANAGER = "manager"


def account_role(user: AbstractBaseUser) -> Role | None:
    if not user.is_authenticated:
        return None
    roles = set(
        user.groups.filter(name__in=(ADMINISTRATOR, MANAGER)).values_list(
            "name", flat=True
        )
    )
    if ADMINISTRATOR in roles:
        return ADMINISTRATOR
    if MANAGER in roles:
        return MANAGER
    return None


def grant_role(user: AbstractBaseUser, role: Role) -> None:
    group, _ = Group.objects.get_or_create(name=role)
    user.groups.add(group)


def can_manage_branch(user: AbstractBaseUser, branch_id: str) -> bool:
    if not user.is_active:
        return False
    role = account_role(user)
    if role == ADMINISTRATOR:
        return Branch.objects.filter(code=branch_id, is_active=True).exists()
    # Legacy orders may still have an explicit assignment before catalog import.
    inactive_branch = Branch.objects.filter(code=branch_id, is_active=False)
    return (
        role == MANAGER
        and BranchManager.objects.filter(user=user, branch_id=branch_id)
        .exclude(branch_id__in=inactive_branch.values("code"))
        .exists()
    )


def can_view_analytics(user: AbstractBaseUser) -> bool:
    return user.is_active and account_role(user) == ADMINISTRATOR


def can_view_branch_analytics(user: AbstractBaseUser, branch_id: str) -> bool:
    return (
        can_view_analytics(user)
        and Branch.objects.filter(code=branch_id, is_active=True).exists()
    )
